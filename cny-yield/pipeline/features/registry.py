"""特征集版本管理（FR-3.3）：特征集定义与实验记录绑定，保证可复现。"""

FEATURE_SETS = {
    # v1：8 期限 YTM + 8 期限 chg_bp + slope/curvature + 两条关键利差；L=60；目标=水平+Δ(bp)
    "v1": {
        "daily_features": [
            "ytm_3M", "ytm_6M", "ytm_1Y", "ytm_3Y", "ytm_5Y", "ytm_7Y", "ytm_10Y", "ytm_30Y",
            "chg_3M", "chg_6M", "chg_1Y", "chg_3Y", "chg_5Y", "chg_7Y", "chg_10Y", "chg_30Y",
            "slope", "curvature", "spread_10y_1y", "spread_30y_3m",
        ],
        "window_l": 60,
        "horizons": [1, 5, 10],
        "target": "ytm_level_and_delta_bp",
    },
}

FEATURE_VERSION = "v1"
