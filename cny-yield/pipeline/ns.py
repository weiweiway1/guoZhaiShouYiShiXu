"""Nelson-Siegel 曲线数学（M2 分析与 Diebold-Li 基线共用）。

y(τ) = β0 + β1 · L1(τ) + β2 · L2(τ)
  L1(τ) = (1 - e^(-λτ)) / (λτ)                —— 斜率载荷，τ→0 时为 1，τ→∞ 时为 0
  L2(τ) = L1(τ) - e^(-λτ)                     —— 曲率载荷，中期最大

因子含义（Diebold-Li 2006）：β0=水平（长端），β1=斜率（短端减长端的相反数），β2=曲率（中期）。
固定 λ 的经典取值 0.0609（τ 以月计，曲率载荷在约 30 个月处最大化，概要设计遗留问题 4 的简化决策）。
"""

import numpy as np

LAMBDA_DEFAULT = 0.0609


def loadings(tau_months: np.ndarray, lam: float = LAMBDA_DEFAULT) -> np.ndarray:
    """返回 (n_maturities, 3) 载荷矩阵 [1, L1, L2]。"""
    tau = np.asarray(tau_months, dtype=float)
    lam_tau = lam * tau
    l1 = (1.0 - np.exp(-lam_tau)) / lam_tau
    l2 = l1 - np.exp(-lam_tau)
    return np.column_stack([np.ones_like(tau), l1, l2])


def fit_ns(yields: np.ndarray, tau_months: np.ndarray, lam: float = LAMBDA_DEFAULT) -> np.ndarray:
    """最小二乘拟合 NS 三因子。yields: (n,) 各期限 YTM（%）。

    NaN 安全：缺失期限点自动剔除（少于 4 个有效点时返回全 NaN）。
    """
    y = np.asarray(yields, dtype=float)
    tau = np.asarray(tau_months, dtype=float)
    mask = np.isfinite(y)
    if mask.sum() < 4:
        return np.full(3, np.nan)
    X = loadings(tau[mask], lam)
    beta, *_ = np.linalg.lstsq(X, y[mask], rcond=None)
    return beta


def ns_yield(beta: np.ndarray, tau_months: np.ndarray, lam: float = LAMBDA_DEFAULT) -> np.ndarray:
    """由因子重构各期限收益率。"""
    X = loadings(tau_months, lam)
    return X @ np.asarray(beta, dtype=float)


def r2_ns(yields: np.ndarray, tau_months: np.ndarray, lam: float = LAMBDA_DEFAULT) -> float:
    """拟合优度（分析模块报告用：NS 三因子对曲线横截面的解释度）。"""
    y = np.asarray(yields, dtype=float)
    yhat = ns_yield(fit_ns(y, tau_months, lam), tau_months, lam)
    ss_res = float(np.sum((y - yhat) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    return 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")
