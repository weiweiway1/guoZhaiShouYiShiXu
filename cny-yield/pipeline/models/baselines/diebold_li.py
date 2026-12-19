"""Diebold-Li 基线（FR-4.1，曲线级拟合，论文方法论亮点）。

Diebold-Li(2006) 两步法：
1. 每日对曲线横截面做 Nelson-Siegel 拟合（固定 λ=0.0609）→ 因子序列 β0/β1/β2
   （因子是横截面的确定性变换，不使用任何未来信息，逐日重算无泄漏）
2. 各因子在训练段拟合 AR(1)：β(t) = c + φ·β(t-1) + ε
   h 步预测：β̂(t+h) = μ + φ^h·(β(t) − μ)，μ = c/(1−φ)
   重构：ŷ(m, t+h) = NS(β̂, τ_m)
"""

import logging
from datetime import date

import numpy as np
import pandas as pd

from ... import ns
from ...ingestion.symbols import MATURITY_CODES
from . import BaselineModel

logger = logging.getLogger(__name__)

TAU = np.array([{"3M": 3, "6M": 6, "1Y": 12, "3Y": 36, "5Y": 60, "7Y": 84, "10Y": 120, "30Y": 360}[m]
                for m in MATURITY_CODES], dtype=float)


class DieboldLiBaseline(BaselineModel):
    model_id = "diebold_li_v1"
    model_type = "DIEBOLD_LI"

    def __init__(self, lam: float = ns.LAMBDA_DEFAULT):
        self._lam = lam
        self._ar: dict[str, tuple[float, float]] = {}  # factor -> (c, phi)
        # 全历史因子（fit 时截取训练段估计 AR；predict 时取 as_of 当日因子）
        self._factors: pd.DataFrame | None = None

    def _compute_factors(self, wide: pd.DataFrame) -> pd.DataFrame:
        betas = np.array([ns.fit_ns(row.to_numpy(), TAU, self._lam) for _, row in wide.iterrows()])
        return pd.DataFrame(betas, index=wide.index, columns=["beta0", "beta1", "beta2"])

    def fit(self, wide: pd.DataFrame, train_end: date) -> "DieboldLiBaseline":
        self._factors = self._compute_factors(wide)
        train = self._factors.loc[: pd.Timestamp(train_end)]
        for col in train.columns:
            s = train[col].to_numpy()
            # AR(1)：β_t = c + φ·β_{t-1}
            X = np.column_stack([np.ones(len(s) - 1), s[:-1]])
            y = s[1:]
            (c, phi), *_ = np.linalg.lstsq(X, y, rcond=None)
            phi = float(np.clip(phi, -0.999, 0.999))  # 平稳性约束
            self._ar[col] = (float(c), phi)
        return self

    def predict(self, wide: pd.DataFrame, as_of: date, maturity: str, horizon: int) -> float:
        if self._factors is None:
            raise RuntimeError("需先 fit")
        ts = pd.Timestamp(as_of)
        beta_t = self._factors.loc[ts].to_numpy()
        beta_hat = np.empty(3)
        for i, col in enumerate(["beta0", "beta1", "beta2"]):
            c, phi = self._ar[col]
            mu = c / (1.0 - phi)
            beta_hat[i] = mu + (phi ** horizon) * (beta_t[i] - mu)
        tau_m = float(TAU[MATURITY_CODES.index(maturity)])
        return float(ns.ns_yield(beta_hat, np.array([tau_m]), self._lam)[0])
