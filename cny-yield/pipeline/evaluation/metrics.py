"""评估指标（FR-4.4）：RMSE/MAE（bp 主指标）、MAPE（参考）、方向命中率、分状态/分期限切片。

pred_df 各行 = 一次预测：列
  [model_id, fold, as_of_date, maturity_code, horizon, y_pred, y_true, y_asof, state_label]

方向命中率：sign(y_pred − y_asof) == sign(y_true − y_asof) 计 1；
RW 恒预测不变（差=0，sign=0）按未命中计——该指标专门用于展示"超越天真基线"的维度。
"""

import numpy as np
import pandas as pd


def rmse_bp(y_true, y_pred) -> float:
    e = np.asarray(y_pred, dtype=float) - np.asarray(y_true, dtype=float)
    return float(np.sqrt(np.mean(e**2)) * 100.0)


def mae_bp(y_true, y_pred) -> float:
    e = np.abs(np.asarray(y_pred, dtype=float) - np.asarray(y_true, dtype=float))
    return float(np.mean(e) * 100.0)


def mape_pct(y_true, y_pred) -> float:
    y = np.asarray(y_true, dtype=float)
    e = np.abs(np.asarray(y_pred, dtype=float) - y)
    return float(np.mean(e / np.abs(y)) * 100.0)


def direction_hit(y_true, y_pred, y_asof) -> float:
    pc = np.sign(np.asarray(y_pred, dtype=float) - np.asarray(y_asof, dtype=float))
    ac = np.sign(np.asarray(y_true, dtype=float) - np.asarray(y_asof, dtype=float))
    return float(np.mean(pc == ac))


def _slice_metrics(df: pd.DataFrame) -> dict:
    return {
        "n": int(len(df)),
        "rmse_bp": round(rmse_bp(df["y_true"], df["y_pred"]), 2),
        "mae_bp": round(mae_bp(df["y_true"], df["y_pred"]), 2),
        "mape_pct": round(mape_pct(df["y_true"], df["y_pred"]), 2),
        "direction_hit": round(direction_hit(df["y_true"], df["y_pred"], df["y_asof"]), 3),
    }


def summarize_predictions(pred_df: pd.DataFrame) -> dict:
    """总体 + 分 horizon / 分期限 / 分状态 / 分折指标汇总。"""
    out: dict = {"overall": _slice_metrics(pred_df)}
    out["by_horizon"] = {
        str(h): _slice_metrics(g) for h, g in pred_df.groupby("horizon")
    }
    out["by_maturity"] = {
        str(m): _slice_metrics(g) for m, g in pred_df.groupby("maturity_code")
    }
    out["by_state"] = {
        str(s): _slice_metrics(g) for s, g in pred_df.groupby("state_label")
    }
    out["by_fold"] = {
        str(f): _slice_metrics(g) for f, g in pred_df.groupby("fold")
    }
    return out
