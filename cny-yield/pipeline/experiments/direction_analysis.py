"""方向预测维度的配对显著性分析（论文 6.6 素材）。

动机：水平精度（RMSE）之外，方向命中率是独立的预测维度；
RW 恒预测不变（方向命中≈0），深度模型在该维度可能具有真实优势。

方法：对同一 (日期, 期限, horizon) 样本上的方向命中（0/1）做配对 DM 检验
（损失取 0-1 损失，Newey-West HAC 修正，滞后 h−1）——
"CNN-LSTM 的方向命中率是否显著高于基线"。

CLI：python -m pipeline.experiments.direction_analysis
"""

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from ..evaluation.dm import dm_test

logger = logging.getLogger("pipeline.figures")


def _load_all_predictions() -> pd.DataFrame | None:
    d = Path(config.ARTIFACT_DIR) / "experiments"
    frames = []
    for prefix in ("baseline_predictions", "dl_predictions"):
        files = sorted(d.glob(f"{prefix}_*.parquet"))
        if files:
            frames.append(pd.read_parquet(files[-1]))
    return pd.concat(frames, ignore_index=True) if frames else None


def run() -> dict:
    pred = _load_all_predictions()
    if pred is None:
        return {"status": "FAILED", "error": "无预测明细"}

    # 方向命中：sign(ŷ − y_t) == sign(y_{t+h} − y_t)
    pred["hit"] = (
        np.sign(pred["y_pred"] - pred["y_asof"]) == np.sign(pred["y_true"] - pred["y_asof"])
    ).astype(int)
    summary = pred.groupby("model_id")["hit"].agg(["mean", "count"])
    summary.columns = ["direction_hit", "n"]
    logger.info("方向命中率：\n%s", summary.to_string())

    # 配对 DM（0-1 损失）on 关键模型对，按 horizon 分层 + 总体
    key_pairs = [
        ("cnn_lstm_v1", "arima_v1"),
        ("cnn_lstm_v1", "rw_v1"),
        ("lstm_v1", "arima_v1"),
        ("cnn_lstm_v1", "diebold_li_v1"),
    ]
    results: dict = {"direction_hit": summary.round(4).to_dict("index"), "paired_dm": {}}
    pivots = {}
    for h in (1, 5, 10):
        pivots[h] = pred[pred["horizon"] == h].pivot_table(
            index=["as_of_date", "maturity_code"], columns="model_id", values="hit"
        )
    for a, b in key_pairs:
        pair_out = {}
        for h in (1, 5, 10):
            piv = pivots[h]
            if a not in piv.columns or b not in piv.columns:
                continue
            m = piv[[a, b]].dropna()
            if len(m) < 100:
                continue
            e1 = 1 - m[a].to_numpy()  # 0-1 损失
            e2 = 1 - m[b].to_numpy()
            r = dm_test(e1, e2, h)
            # mean_loss_diff < 0 ⇒ 前者（a）0-1 损失更小 ⇒ 方向命中率更高
            pair_out[f"h={h}"] = r
        results["paired_dm"][f"{a}_vs_{b}"] = pair_out
    return results


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    import json

    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
