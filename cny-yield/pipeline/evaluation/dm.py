"""Diebold-Mariano 检验（FR-4.4）：模型两两预测精度差异的显著性。

DM(1995)：对损失差 d_t = L(e1_t) − L(e2_t) 做 HAC（Newey-West，滞后 h−1）修正的 t 检验。
本实现损失取平方误差（与 RMSE 主指标一致）。h 步预测误差的 h−1 阶自相关由构造引起，
滞后修正按 Harvey 一致性小样本调整（DM 统计量 ~ N(0,1)）。
"""

import numpy as np
import pandas as pd
from scipy import stats


def dm_test(e1: np.ndarray, e2: np.ndarray, horizon: int) -> dict:
    """e1/e2：对齐的预测误差（pred − true），同一 (maturity, horizon) 时间序列。

    返回 {"t", "p", "mean_loss_diff"}；mean_loss_diff < 0 表示模型 1 更准（平方损失）。
    """
    e1 = np.asarray(e1, dtype=float)
    e2 = np.asarray(e2, dtype=float)
    if len(e1) != len(e2) or len(e1) < 5:
        return {"t": float("nan"), "p": float("nan"), "mean_loss_diff": float("nan"), "n": len(e1)}

    d = e1**2 - e2**2
    n = len(d)
    dbar = float(d.mean())

    # HAC 方差（Newey-West，lag = h-1，权重 1 − k/h）
    lag = max(horizon - 1, 0)
    dc = d - dbar
    gamma = float(np.dot(dc, dc) / n)  # k=0
    for k in range(1, lag + 1):
        if k >= n:
            break
        cov = float(np.dot(dc[k:], dc[:-k]) / n)
        gamma += 2.0 * (1.0 - k / horizon) * cov
    se = np.sqrt(max(gamma, 1e-18) / n)
    t_stat = dbar / se
    p = float(2.0 * (1.0 - stats.norm.cdf(abs(t_stat))))
    return {"t": round(t_stat, 3), "p": round(p, 4), "mean_loss_diff": round(dbar, 8), "n": int(n)}


def dm_matrix(pred_df: pd.DataFrame, model_ids: list[str]) -> dict:
    """按 (maturity, horizon) 做模型两两 DM 检验。

    返回 {"{mat}|{h}": {"m1_vs_m2": {...}}, ...} + 聚合摘要。
    约定：m1_vs_m2 的 mean_loss_diff<0 ⇒ m1（前者）更准。
    """
    results: dict = {}
    win_counts = {(a, b): 0 for i, a in enumerate(model_ids) for b in model_ids[i + 1:]}
    pair_totals = {(a, b): 0 for a, b in win_counts}
    significant = {(a, b): 0 for a, b in win_counts}

    for (mat, h), g in pred_df.groupby(["maturity_code", "horizon"]):
        key = f"{mat}|{h}"
        results[key] = {}
        piv = {m: gg.sort_values("as_of_date") for m, gg in g.groupby("model_id")}
        for i, a in enumerate(model_ids):
            for b in model_ids[i + 1:]:
                if a not in piv or b not in piv:
                    continue
                ga, gb = piv[a], piv[b]
                merged = ga[["as_of_date", "y_true", "y_pred"]].merge(
                    gb[["as_of_date", "y_pred"]], on="as_of_date", suffixes=("_a", "_b")
                )
                if len(merged) < 5:
                    continue
                e1 = merged["y_pred_a"].to_numpy() - merged["y_true"].to_numpy()
                e2 = merged["y_pred_b"].to_numpy() - merged["y_true"].to_numpy()
                r = dm_test(e1, e2, int(h))
                results[key][f"{a}_vs_{b}"] = r
                pair_totals[(a, b)] += 1
                if r["mean_loss_diff"] < 0:
                    win_counts[(a, b)] += 1
                if r["p"] < 0.05:
                    significant[(a, b)] += 1

    summary = {
        f"{a}_vs_{b}": {
            "tests": pair_totals[(a, b)],
            "m1_sq_loss_smaller": win_counts[(a, b)],
            "significant_at_5pct": significant[(a, b)],
        }
        for (a, b) in win_counts
    }
    return {"per_slice": results, "summary": summary}
