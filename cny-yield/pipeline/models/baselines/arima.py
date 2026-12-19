"""ARIMA 基线（FR-4.1，逐期限拟合）。

实现为 ARIMA(p,1,0) 族（即一阶差分上的 AR(p)），p ∈ {1,2,3} 按训练段 AIC 选择：
- 估计：statsmodels ARIMA(p,1,0)（MLE），每折每期限一次
- 预测：差分 AR(p) 的 h 步预测用手动递推（对测试窗内逐日起点向量化实现，避免逐点 refit）
  d̂(t+k) = c + Σ φi · d(t+k−i)（滞后不足时用预测值递推）
  ŷ(t+h) = y(t) + Σ_{k=1..h} d̂(t+k)

说明：不含 MA 项是为了让滚动起点多步预测可显式递推（速度与正确性兼得）；
AR(p) on Δy 已覆盖"带自相关漂移的随机游走"这一利率文献常用基准形态。
"""

import logging
from datetime import date

import numpy as np
import pandas as pd

from . import BaselineModel

logger = logging.getLogger(__name__)

CANDIDATE_ORDERS = (1, 2, 3)
CANDIDATE_TRENDS = ("c", "n")  # 差分序列 AR(p)：带常数（漂移）与不带，AIC 竞争


class _ARonDiff:
    """一阶差分上的 AR(p)：参数 (c, φ1..φp)，支持任意起点 h 步递推。"""

    def __init__(self, c: float, phi: np.ndarray):
        self.c = float(c)
        self.phi = np.asarray(phi, dtype=float)

    def forecast_diff(self, d_lags: np.ndarray, h: int) -> float:
        """d_lags: 最近 p 个差分值 [d(t), d(t-1), ...]（时间正序的倒排）。返回 Σ d̂(t+k), k=1..h。"""
        p = len(self.phi)
        recent = list(np.asarray(d_lags, dtype=float))[:p]  # 按 [d(t), d(t-1), ...] 顺序
        total = 0.0
        for _ in range(h):
            d_hat = self.c + (float(np.dot(self.phi, recent)) if p else 0.0)
            total += d_hat
            recent = ([d_hat] + recent)[:p]  # 预测值进入滞后窗，保持长度 p
        return total


class ARIMABaseline(BaselineModel):
    model_id = "arima_v1"
    model_type = "ARIMA"

    def __init__(self):
        self._params: dict[str, tuple[int, _ARonDiff]] = {}  # maturity -> (p, model)
        self._selected_orders: dict[str, str] = {}

    def fit(self, wide: pd.DataFrame, train_end: date) -> "ARIMABaseline":
        from statsmodels.tsa.arima.model import ARIMA

        self._params.clear()
        self._selected_orders.clear()
        train = wide.loc[: pd.Timestamp(train_end)]
        for maturity in wide.columns:
            series = train[maturity].dropna()
            d = series.diff().dropna().to_numpy()
            best = None  # (aic, trend, p, params)
            for trend in CANDIDATE_TRENDS:
                for p in CANDIDATE_ORDERS:
                    try:
                        res = ARIMA(d, order=(p, 0, 0), trend=trend).fit()
                    except Exception as exc:  # noqa: BLE001 —— 个别配置拟合失败时跳过
                        logger.warning("AR(%d) trend=%r %s 拟合失败: %s", p, trend, maturity, exc)
                        continue
                    if best is None or float(res.aic) < best[0]:
                        params = np.asarray(res.params, dtype=float)
                        # statsmodels 参数序：trend='c' -> [const, ar(L1..Lp), sigma2]；
                        # trend='n' -> [ar(L1..Lp), sigma2]。取前 p 个 AR 系数，剔除 σ²。
                        if trend == "c":
                            c, phi = float(params[0]), params[1 : 1 + p]
                        else:
                            c, phi = 0.0, params[:p]
                        best = (float(res.aic), trend, p, (c, phi))
            if best is None:
                # 全部失败时退化为随机游走（AR(0)）
                self._params[maturity] = (0, _ARonDiff(0.0, np.array([])))
                self._selected_orders[maturity] = "rw-fallback"
                continue
            _, trend, p, (c, phi) = best
            self._params[maturity] = (p, _ARonDiff(c, phi))
            self._selected_orders[maturity] = f"AR({p})onΔ trend={trend}"
        return self

    def predict(self, wide: pd.DataFrame, as_of: date, maturity: str, horizon: int) -> float:
        s = wide.loc[: pd.Timestamp(as_of), maturity].dropna()
        if len(s) < 2:
            raise ValueError(f"{maturity} 在 as_of={as_of} 前数据不足")
        y_t = float(s.iloc[-1])
        p, model = self._params[maturity]
        if p == 0:
            return y_t  # RW 退化
        d_all = s.diff().dropna().to_numpy()
        d_lags = d_all[-p:][::-1]  # [d(t), d(t-1), ...]
        return y_t + model.forecast_diff(d_lags, horizon)
