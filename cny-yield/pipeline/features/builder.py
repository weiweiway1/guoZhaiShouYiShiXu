"""特征窗口构建（FR-3.1，特征集 v1）。

样本定义：(as_of 日期 t, 目标期限 m)，t 取每个交易日，m 遍历 8 个期限（跨期限 pooled）。

每日特征向量（20 维，特征集 v1）：
  [0:8]   8 个期限 YTM 水平（%）
  [8:16]  8 个期限单日变动（chg_bp）
  [16]    slope（NS β1）
  [17]    curvature（NS β2）
  [18]    spread_10y_1y
  [19]    spread_30y_3m

序列输入：X[n, L, 20]；期限索引：mat_idx[n]（0..7，供 embedding）；
目标：y[n, H]（各 horizon 的 YTM 水平）与 dy_bp[n, H]（h 日累计变动，bp，建模内部可用差分形式）。

样本可用性：需要 t 前 L 个交易日 + t 后 max(horizon) 个交易日完整（首尾自动裁剪）。
"""

import numpy as np
import pandas as pd

from ..ingestion.symbols import MATURITY_CODES

DAILY_FEATURE_NAMES = (
    [f"ytm_{m}" for m in MATURITY_CODES]
    + [f"chg_{m}" for m in MATURITY_CODES]
    + ["slope", "curvature", "spread_10y_1y", "spread_30y_3m"]
)


def build_daily_features(wide: pd.DataFrame, analysis: pd.DataFrame) -> pd.DataFrame:
    """拼接每日特征矩阵（行=交易日）。wide: 曲线宽表；analysis: curve_analysis_daily 计算结果。"""
    feats = wide.copy()
    feats.columns = [f"ytm_{m}" for m in feats.columns]
    chg = (wide.diff() * 100).round(2)
    chg.columns = [f"chg_{m}" for m in chg.columns]
    feats = feats.join(chg)
    a = analysis.set_index("trade_date")[["slope", "curvature", "spread_10y_1y", "spread_30y_3m"]]
    feats = feats.join(a)
    feats = feats.dropna()  # 首日无差分值（以及任何列缺失日）不进入窗口
    return feats[DAILY_FEATURE_NAMES]


def build_feature_windows(
    wide: pd.DataFrame,
    analysis: pd.DataFrame,
    window_l: int = 60,
    horizons: tuple = (1, 5, 10),
) -> dict:
    """构建 pooled 训练样本。

    返回 dict：
      X: (n, L, 20) float32
      mat_idx: (n,) int
      y: (n, H) float32（YTM 水平，%）
      dy_bp: (n, H) float32（h 日累计变动，bp）
      as_of_dates: (n,) date
      target_dates: (n,) 最远监督目标的实际交易日
      maturity_codes: (n,) str
      horizons / window_l
    """
    if not wide.index.is_monotonic_increasing or not wide.index.is_unique:
        raise ValueError("曲线日期应严格递增")
    if window_l < 1 or not horizons or min(horizons) < 1:
        raise ValueError("窗口长度和预测步长必须为正")
    feats = build_daily_features(wide, analysis)
    dates = feats.index.to_numpy()
    n_days = len(feats)
    h_max = max(horizons)
    n_mat = len(MATURITY_CODES)

    # 特征会丢弃首日差分和缺失因子日，标签始终按原始行情交易日定位。
    positions = wide.index.get_indexer(feats.index)
    if (positions < 0).any():
        raise ValueError("特征与曲线日期无法对齐")
    start_idx = window_l - 1
    as_of_list = [i for i in range(start_idx, n_days) if positions[i] + h_max < len(wide)]
    if not as_of_list:
        raise ValueError(f"数据长度不足以构建窗口（n_days={n_days}, L={window_l}, h_max={h_max}）")

    F = feats.to_numpy(dtype=np.float64)
    ytm = wide[MATURITY_CODES].to_numpy(dtype=np.float64)  # (n_days, 8)

    target_dates = []
    n = len(as_of_list) * n_mat
    X = np.empty((n, window_l, len(DAILY_FEATURE_NAMES)), dtype=np.float32)
    mat_idx = np.empty(n, dtype=np.int64)
    y = np.empty((n, len(horizons)), dtype=np.float32)
    dy_bp = np.empty((n, len(horizons)), dtype=np.float32)
    as_of_dates: list = []
    maturity_codes: list = []

    k = 0
    for t in as_of_list:
        origin = positions[t]
        window = F[t - window_l + 1 : t + 1]
        for j, m in enumerate(MATURITY_CODES):
            X[k] = window
            mat_idx[k] = j
            y_cur = ytm[origin, j]
            for hi, h in enumerate(horizons):
                y[k, hi] = ytm[origin + h, j]
                dy_bp[k, hi] = (ytm[origin + h, j] - y_cur) * 100
            as_of_dates.append(dates[t])
            target_dates.append(wide.index[origin + h_max])
            maturity_codes.append(m)
            k += 1

    return {
        "X": X,
        "mat_idx": mat_idx,
        "y": y,
        "dy_bp": dy_bp,
        "as_of_dates": as_of_dates,
        "target_dates": target_dates,
        "maturity_codes": maturity_codes,
        "horizons": list(horizons),
        "window_l": window_l,
    }
