"""Out-of-sample intervals, computed only from changes completed by each origin."""

from pathlib import Path

import numpy as np
import pandas as pd


def compare_intervals(curve, test):
    by_step = {}
    t = test.t.to_numpy()
    i = (test.i - 1).to_numpy()
    for horizon in (1, 5, 10):
        h = str(horizon)
        obs = test["y" + h].to_numpy().round(8)
        changes = (curve.diff(horizon) * 100).round(8)
        hist = changes.rolling(250)
        baselines = {
            "net": (test["low" + h].to_numpy(), test["high" + h].to_numpy()),
            "rolling": (hist.quantile(0.05).to_numpy()[t, i], hist.quantile(0.95).to_numpy()[t, i]),
            "historical": tuple(
                np.quantile(changes.loc[changes.index < "2021"].dropna(), p, axis=0)[i]
                for p in [0.05, 0.95]
            ),
        }
        results = {}
        for name, (lo, hi) in baselines.items():
            width = hi - lo
            loss = width + 20 * (np.maximum(lo - obs, 0) + np.maximum(obs - hi, 0))
            results[name] = {
                "width": float(width.mean()),
                "coverage": float(np.mean((lo <= obs) & (obs <= hi))),
                "score": float(loss.mean()),
            }
        by_step[horizon] = results
    return by_step


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    print(
        compare_intervals(
            pd.read_csv(here / "curve.csv", index_col=0), pd.read_csv(here / "test.csv.gz")
        )
    )
