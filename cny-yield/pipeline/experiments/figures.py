"""论文实验图表生成器（从库内数据与 artifact 自动出图，存 /artifact/figures）。

用法（容器内）：
    python -m pipeline.experiments.figures            # 全部图
    python -m pipeline.experiments.figures --only attention,pred_overlay

产出（PNG，300 dpi，中文标注）：
- walkforward.png      walk-forward 分段时间轴（协议示意，论文评估协议章节）
- pred_overlay.png     测试段实际 vs 各模型预测叠加（10Y, h=5）
- state_metrics.png    分利率状态 RMSE 对比（分模型柱状）
- dm_heatmap.png       DM 检验显著性矩阵（模型对 × 期限×horizon 切片）
- attention.png        LSTM-Attention 注意力权重热力图（最近 60 日，可解释性）
"""

import argparse
import json
import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .. import config
from ..analysis import load_wide_curve

logger = logging.getLogger("pipeline.figures")

# 中文字体（容器内 fonts-noto-cjk）
matplotlib.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "WenQuanYi Zen Hei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False

FIG_DIR = Path(config.ARTIFACT_DIR) / "figures"

MODEL_COLORS = {
    "rw_v1": "#909399", "arima_v1": "#409eff", "diebold_li_v1": "#67c23a",
    "lstm_v1": "#e6a23c", "cnn_lstm_v1": "#f56c6c", "lstm_attn_v1": "#9a67ea", "transformer_v1": "#16a085",
}


def _latest_parquet(prefix: str) -> Path | None:
    d = Path(config.ARTIFACT_DIR) / "experiments"
    files = sorted(d.glob(f"{prefix}_*.parquet"))
    return files[-1] if files else None


def _merged_predictions() -> pd.DataFrame | None:
    """基线 + DL 预测明细合并（最近各一份）。"""
    frames = [p for p in (_latest_parquet("baseline_predictions"), _latest_parquet("dl_predictions")) if p]
    if not frames:
        return None
    return pd.concat([pd.read_parquet(p) for p in frames], ignore_index=True)


def fig_walkforward() -> Path:
    from ..evaluation import generate_folds

    wide = load_wide_curve(config.CURVE_TYPE)
    folds = generate_folds(wide.index, 8, 1, 1, 11)
    fig, ax = plt.subplots(figsize=(10, 3))
    for f in folds:
        y = 11 - f.fold_id
        ax.barh(y, (f.train_end - f.train_start).days, left=f.train_start, height=0.6,
                color="#a3c4f3", label="训练段" if f.fold_id == 1 else None)
        ax.barh(y, (f.val_end - f.val_start).days, left=f.val_start, height=0.6,
                color="#f3d19e", label="验证段" if f.fold_id == 1 else None)
        ax.barh(y, (f.test_end - f.test_start).days, left=f.test_start, height=0.6,
                color="#f56c6c", label="测试段" if f.fold_id == 1 else None)
    ax.set_yticks(range(1, 12))
    ax.set_yticklabels([f"折 {i}" for i in range(1, 12)][::-1], fontsize=8)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_title("walk-forward 滚动验证协议：训练 8 年 → 验证 1 年 → 测试 1 年，整块前滚")
    ax.legend(loc="lower right", fontsize=9)
    fig.tight_layout()
    out = FIG_DIR / "walkforward.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def fig_pred_overlay(mat: str = "10Y", horizon: int = 5) -> Path | None:
    pred = _merged_predictions()
    if pred is None:
        return None
    df = pred[(pred["maturity_code"] == mat) & (pred["horizon"] == horizon)]
    if df.empty:
        return None
    wide = load_wide_curve(config.CURVE_TYPE)

    fig, ax = plt.subplots(figsize=(11, 4.5))
    sub = wide.loc["2019-01-01":, mat]
    ax.plot(sub.index, sub.values, color="#303133", lw=1.6, label="实际 10Y")
    for mid, g in df.groupby("model_id"):
        g = g.sort_values("as_of_date")
        ax.plot(g["as_of_date"], g["y_pred"], lw=1.1, alpha=0.85,
                color=MODEL_COLORS.get(mid, None), label=mid)
    ax.set_ylabel("YTM (%)")
    ax.set_title(f"测试段预测叠加：{mat}, h={horizon}（各模型逐日滚动起点预测）")
    ax.legend(fontsize=8, ncol=4, loc="upper right")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    out = FIG_DIR / "pred_overlay.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def fig_state_metrics() -> Path | None:
    pred = _merged_predictions()
    if pred is None:
        return None
    models = sorted(pred["model_id"].unique())
    states = ["UP", "DOWN", "FLAT"]
    rmse = {m: [] for m in models}
    for m in models:
        for s in states:
            g = pred[(pred["model_id"] == m) & (pred["state_label"] == s)]
            rmse[m].append(float(np.sqrt(np.mean((g["y_pred"] - g["y_true"]) ** 2)) * 100) if len(g) else np.nan)

    fig, ax = plt.subplots(figsize=(9, 4))
    x = np.arange(len(states))
    w = 0.8 / len(models)
    for i, m in enumerate(models):
        ax.bar(x + (i - len(models) / 2 + 0.5) * w, rmse[m], w,
               color=MODEL_COLORS.get(m, None), label=m)
    ax.set_xticks(x)
    ax.set_xticklabels(["上行 (UP)", "下行 (DOWN)", "震荡 (FLAT)"])
    ax.set_ylabel("RMSE (bp)")
    ax.set_title("分利率状态的模型精度对比（分状态切片，需求 2.7）")
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    out = FIG_DIR / "state_metrics.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def fig_dm_heatmap() -> Path | None:
    d = Path(config.ARTIFACT_DIR) / "experiments"
    files = sorted(d.glob("dl_dm_*.json"))
    if not files:
        return None
    dm = json.loads(files[-1].read_text(encoding="utf-8"))
    per_slice = dm.get("per_slice", {})
    pairs = sorted({p for v in per_slice.values() for p in v})
    keys = sorted(per_slice.keys())

    # 显著且前者更准 = 1；显著且后者更准 = -1；不显著 = 0
    grid = np.zeros((len(pairs), len(keys)))
    for j, k in enumerate(keys):
        for pair, r in per_slice[k].items():
            i = pairs.index(pair)
            if r.get("p", 1) < 0.05:
                grid[i, j] = 1 if r.get("mean_loss_diff", 0) < 0 else -1

    fig, ax = plt.subplots(figsize=(12, 2 + 0.4 * len(pairs)))
    im = ax.imshow(grid, cmap="RdYlGn", vmin=-1, vmax=1, aspect="auto")
    ax.set_yticks(range(len(pairs)))
    ax.set_yticklabels(pairs, fontsize=8)
    ax.set_xticks(range(len(keys)))
    ax.set_xticklabels(keys, rotation=90, fontsize=6)
    ax.set_title("DM 检验热力图（绿=前者显著更准，红=后者显著更准，黄=差异不显著）")
    fig.colorbar(im, ax=ax, shrink=0.6, ticks=[-1, 0, 1])
    fig.tight_layout()
    out = FIG_DIR / "dm_heatmap.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def fig_attention() -> Path | None:
    """LSTM-Attention 注意力权重（最近 60 日，10Y 与 3M 两个期限）。"""
    import torch

    from ..features import build_daily_features
    from ..analysis import compute_analysis
    from ..models import load_artifact
    from ..ingestion.symbols import MATURITY_CODES

    art_dir = Path(config.ARTIFACT_DIR) / "models" / "lstm_attn_v1"
    if not (art_dir / "model.pt").exists():
        return None
    model, cfg, mean, std = load_artifact(art_dir)
    wide = load_wide_curve(config.CURVE_TYPE)
    feats = build_daily_features(wide, compute_analysis(wide))
    tail = feats.tail(cfg.window_l)
    x = np.nan_to_num((tail.to_numpy() - mean) / std, nan=0.0)[None].astype(np.float32)
    dates = list(tail.index)

    fig, axes = plt.subplots(2, 1, figsize=(11, 4.5), sharex=True)
    for ax, mat in zip(axes, ["10Y", "3M"]):
        mat_idx = torch.tensor([MATURITY_CODES.index(mat)])
        with torch.no_grad():
            _, w = model(torch.as_tensor(x), mat_idx, return_attention=True)
        w = w.numpy().ravel()
        ax.bar(dates, w, width=1.0, color="#9a67ea")
        ax.set_title(f"注意力权重（{mat}，最近 {cfg.window_l} 个交易日）", fontsize=10)
        ax.set_ylabel("权重")
        ax.grid(axis="y", alpha=0.3)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    fig.suptitle("LSTM-Attention 可解释性：模型对各历史交易日的关注程度", y=1.02)
    fig.tight_layout()
    out = FIG_DIR / "attention.png"
    fig.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out


def fig_direction() -> Path | None:
    """方向命中率对比（模型 × horizon）：深度学习方向优势的论文主图。"""
    pred = _merged_predictions()
    if pred is None:
        return None
    import numpy as np

    pred = pred.copy()
    pred["hit"] = (np.sign(pred["y_pred"] - pred["y_asof"]) == np.sign(pred["y_true"] - pred["y_asof"])).astype(int)
    models = sorted(pred["model_id"].unique())
    horizons = sorted(pred["horizon"].unique())

    fig, ax = plt.subplots(figsize=(10, 4.5))
    x = np.arange(len(horizons))
    w = 0.8 / len(models)
    for i, m in enumerate(models):
        vals = [pred[(pred["model_id"] == m) & (pred["horizon"] == h)]["hit"].mean() * 100 for h in horizons]
        ax.bar(x + (i - len(models) / 2 + 0.5) * w, vals, w, color=MODEL_COLORS.get(m), label=m)
        for xi, v in zip(x + (i - len(models) / 2 + 0.5) * w, vals):
            if v > 5:
                ax.text(xi, v + 0.5, f"{v:.0f}", ha="center", fontsize=6, rotation=90)
    ax.axhline(50, color="#909399", lw=1, ls="--", label="50% 随机线")
    ax.set_xticks(x)
    ax.set_xticklabels([f"h={h}" for h in horizons])
    ax.set_ylabel("方向命中率 (%)")
    ax.set_ylim(0, 75)
    ax.set_title("方向命中率对比（RW 恒预测不变≈0%；深度模型短步长优势显著）")
    ax.legend(fontsize=8, ncol=4)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    out = FIG_DIR / "direction.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


ALL = {
    "walkforward": fig_walkforward,
    "pred_overlay": fig_pred_overlay,
    "state_metrics": fig_state_metrics,
    "dm_heatmap": fig_dm_heatmap,
    "attention": fig_attention,
    "direction": fig_direction,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="论文实验图表生成")
    parser.add_argument("--only", default=None, help="逗号分隔的图名（默认全部）")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    FIG_DIR.mkdir(parents=True, exist_ok=True)
    names = [n.strip() for n in args.only.split(",")] if args.only else list(ALL)
    for name in names:
        fn = ALL.get(name)
        if fn is None:
            logger.warning("未知图名: %s", name)
            continue
        try:
            out = fn()
            logger.info("%s -> %s", name, out or "（数据缺失，跳过）")
        except Exception as exc:  # noqa: BLE001
            logger.error("%s 生成失败: %s", name, exc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
