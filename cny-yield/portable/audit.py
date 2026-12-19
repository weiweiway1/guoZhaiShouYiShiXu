"""Use the input curve to check test dates, targets and reported metrics without a GPU."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from intervals import compare_intervals

BASE = Path(__file__).resolve().parent


def main():
    curve = pd.read_csv(BASE / "curve.csv", index_col=0)
    test = pd.read_csv(BASE / "test.csv.gz")
    stats = json.loads((BASE / "metrics.json").read_text(encoding="utf8"))
    assert curve.index.is_monotonic_increasing and curve.index.is_unique
    assert curve.shape == (5203, 8) and curve.notna().all().all()
    assert not test.duplicated(["date", "i"]).any()
    t, i = test.t.to_numpy(), test.i.to_numpy() - 1
    days = curve.index.to_numpy()
    candidates = np.arange(60, len(days) - 10)
    first, last = days[candidates], days[candidates + 10]
    split = [last < "2021", (first >= "2021") & (last < "2023"), first >= "2023"]
    assert [int(x.sum()) * 8 for x in split] == stats["counts"] == [29160, 3920, 7824]
    assert len(test) == stats["counts"][-1] and test.date.min() >= "2023"
    assert np.array_equal(days[t], test.date)
    assert np.array_equal(curve.columns.to_numpy()[i], test.tenor)
    values = curve.to_numpy()
    np.testing.assert_allclose(test.base, values[t, i], atol=1e-9)
    intervals = compare_intervals(curve, test)
    for row in stats["metrics"]:
        h = row["h"]
        assert np.array_equal(days[t + h], test[f"d{h}"])
        y = (values[t + h, i] - values[t, i]) * 100
        np.testing.assert_allclose(y, test[f"y{h}"], atol=1e-8)
        q = test[[f"low{h}", f"pred{h}", f"high{h}"]].to_numpy()
        assert (np.diff(q, axis=1) >= 0).all()
        net = float(np.abs(q[:, 1] - y).mean())
        baseline = float(np.abs(y).mean())
        np.testing.assert_allclose([net, baseline], [row["netMAE"], row["rwMAE"]], atol=1e-7)
        for method, metrics in intervals[h].items():
            for key, value in metrics.items():
                np.testing.assert_allclose(value, row["intervals"][method][key], atol=1e-7)
        gain = 1 - intervals[h]["net"]["score"] / intervals[h]["rolling"]["score"]
        print(
            f"{h}d   MAE {net:.4f} bp   persistence {baseline:.4f} bp   interval score reduction {gain:.2%}"
        )
    print(f"PASS   {len(test)} origins, {len(test)*3} targets")


if __name__ == "__main__":
    main()
