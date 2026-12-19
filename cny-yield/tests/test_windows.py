import unittest

import numpy as np
import pandas as pd

from pipeline.evaluation.walkforward import Fold, final_masks, training_masks
from pipeline.features.builder import build_feature_windows
from pipeline.ingestion.symbols import MATURITY_CODES


class YieldWindows(unittest.TestCase):
    def setUp(self):
        self.days = pd.bdate_range("2024-01-01", periods=60)
        self.wide = pd.DataFrame(
            np.arange(60 * 8).reshape(60, 8) / 100,
            columns=MATURITY_CODES, index=self.days,
        )
        analysis = pd.DataFrame({"trade_date": self.days, "slope": 1, "curvature": 2,
                                 "spread_10y_1y": 3, "spread_30y_3m": 4})
        # 缺失特征不改变收益率的交易日历。
        analysis.loc[8, "slope"] = np.nan
        self.data = build_feature_windows(self.wide, analysis, window_l=3, horizons=(1, 5))

    def test_label_and_forecast_origin(self):
        d = self.data
        for i, (day, code) in enumerate(zip(d["as_of_dates"], d["maturity_codes"])):
            pos = self.days.get_loc(day)
            self.assertEqual(d["target_dates"][i], self.days[pos + 5])
            self.assertAlmostEqual(d["X"][i, -1, d["mat_idx"][i]], self.wide.loc[day, code], places=5)
            np.testing.assert_allclose(d["y"][i], self.wide[code].iloc[[pos + 1, pos + 5]])
            np.testing.assert_allclose(d["dy_bp"][i], [8, 40])

    def test_fold_purges_overlapping_labels(self):
        x = pd.DatetimeIndex(self.data["as_of_dates"])
        y = pd.DatetimeIndex(self.data["target_dates"])
        f = Fold(1, *self.days[[0, 19, 20, 39, 40, 59]])
        train, val = training_masks(x, y, f)
        self.assertEqual(y[train].max(), f.train_end)
        self.assertEqual(y[val].max(), f.val_end)
        self.assertLess(y[train].max(), x[val].min())
        train, val = final_masks(x, y)
        self.assertLess(y[train].max(), x[val].min())
        self.assertTrue(all(val[x == x[val].min()]))

    def test_invalid_horizon(self):
        with self.assertRaises(ValueError):
            build_feature_windows(self.wide, None, horizons=(0,))
