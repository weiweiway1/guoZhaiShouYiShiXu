"""Fit changes, not yield levels. Hold all tenors of one date together."""

import copy
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.nn import functional as F

BASE = Path(__file__).resolve().parent
H = np.array([1, 5, 10])


def fit(X, Y, train, val, seed):
    torch.manual_seed(seed)
    net = nn.Sequential(
        nn.Linear(X.shape[1], 48),
        nn.Tanh(),
        nn.Dropout(0.2),
        nn.Linear(48, 24),
        nn.Tanh(),
        nn.Linear(24, 12),
    ).cuda()
    opt = torch.optim.AdamW(net.parameters(), lr=0.003, weight_decay=0.025, fused=True)
    levels = torch.tensor([0.05, 0.5, 0.95], device="cuda")

    def loss(idx):
        raw = net(X[idx]).view(-1, 3, 4)
        e = Y[idx, :, None] - raw[:, :, :3]
        pin = torch.maximum(levels * e, (levels - 1) * e).mean()
        direction = F.binary_cross_entropy_with_logits(raw[:, :, 3], (Y[idx] > 0).float())
        return pin + 0.18 * direction + 0.1 * F.smooth_l1_loss(raw[:, :, 1], Y[idx])

    best, history, epoch0 = 1e9, [], 0
    for epoch in range(1, 61):
        net.train()
        for ix in train[torch.randperm(len(train), device="cuda")].split(512):
            opt.zero_grad(set_to_none=True)
            cost = loss(ix)
            cost.backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            v = loss(val).item()
            history.append(v)
            if v < best:
                best, epoch0, state = v, epoch, copy.deepcopy(net.state_dict())
            if epoch - epoch0 >= 10:
                break
    net.load_state_dict(state)
    print(seed, epoch0, best)
    layers = [{"w": m.weight.tolist(), "b": m.bias.tolist()} for m in net if isinstance(m, nn.Linear)]
    with torch.no_grad():
        return net(X).view(-1, 3, 4).cpu().numpy(), {
            "layers": layers,
            "seed": seed,
            "epoch": epoch0,
            "validation": history,
        }


def main():
    device = torch.cuda.get_device_name()
    print(device)
    curve = pd.read_csv(BASE / "curve.csv", index_col=0)
    assert curve.index.is_monotonic_increasing and curve.index.is_unique
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "samples"
        subprocess.run(["node", "export.cjs", path], check=True, cwd=BASE)
        raw = np.fromfile(path, dtype="=f8").reshape(-1, 56)
    t, i = raw[:, :2].astype(int).T
    i = i - 1
    x = raw[:, 3:]
    days = curve.index.to_numpy()
    v = curve.to_numpy()
    dy = np.stack([(v[t + h, i] - v[t, i]) * 100 for h in H], axis=1)
    norm = raw[:, 2:3] * np.sqrt(H)
    train = days[t + 10] < "2021"
    val = (days[t] >= "2021") & (days[t + 10] < "2023")
    test = days[t] >= "2023"
    assert (
        days[t[train] + 10].max() < days[t[val]].min() and days[t[val] + 10].max() < days[t[test]].min()
    )
    mu, sd = x[train].mean(0), x[train].std(0)

    def gpu(arr):
        return torch.as_tensor(arr, device="cuda")

    inputs = (
        gpu(((x - mu) / sd).clip(-5, 5).astype("f")),
        gpu((dy / norm).astype("f")),
        gpu(np.flatnonzero(train)),
        gpu(np.flatnonzero(val)),
    )
    stats = {
        "device": device,
        "torch": str(torch.__version__),
        "counts": [int(s.sum()) for s in [train, val, test]],
        "metrics": [],
    }
    model = {"mu": mu.tolist(), "sd": sd.tolist(), "metrics": stats, "nets": []}
    outputs = []
    for seed in [23, 47, 89, 137, 251]:
        pred, weights = fit(*inputs, seed)
        model["nets"].append(weights)
        outputs.append(pred)
    z = np.mean(outputs, axis=0)
    qs = np.sort(z[:, :, :3], axis=2) * norm[:, :, None]
    p = 1 / (1 + np.exp(-z[:, :, 3]))
    meta = pd.DataFrame(
        {"date": days[t], "tenor": curve.columns[i], "t": t, "i": i + 1, "base": v[t, i]}
    )[test].copy()
    for j, h in enumerate(H):
        y = dy[test, j]
        low, point, high = qs[test, j].T
        meta[f"d{h}"] = days[t[test] + h]
        meta[f"y{h}"] = y
        meta[f"low{h}"], meta[f"pred{h}"], meta[f"high{h}"] = low, point, high
        meta[f"p{h}"] = p[test, j]
        report = {
            "h": int(h),
            "coverage": float(((low <= y) & (y <= high)).mean()),
            "accuracy": float(((p[test, j] > 0.5) == (y > 0)).mean()),
            "frequency": float((y > 0).mean()),
        }
        for label, err in [("rw", y), ("net", y - point)]:
            report[label + "MAE"] = float(np.abs(err).mean())
            report[label + "RMSE"] = float(np.sqrt((err**2).mean()))
        print(report)
        stats["metrics"].append(report)
    from intervals import compare_intervals

    intervals = compare_intervals(curve, meta)
    for report in stats["metrics"]:
        report["intervals"] = intervals[report["h"]]
    stats["peakMiB"] = torch.cuda.max_memory_allocated() / 2**20
    print(stats["counts"])
    meta.to_csv(
        BASE / "test.csv.gz",
        index=False,
        float_format="%.10g",
        compression={"method": "gzip", "mtime": 0},
    )
    for name, item in [("model", model), ("metrics", stats)]:
        (BASE / (name + ".json")).write_text(
            json.dumps(item, ensure_ascii=False, allow_nan=False), encoding="utf8"
        )


if __name__ == "__main__":
    main()
