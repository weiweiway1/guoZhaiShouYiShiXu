"""基线 walk-forward 实验（FR-4.1~4.5）：RW / ARIMA / Diebold-Li。

流程（概要设计 6.3 离线训练与发布的基线部分）：
1. 读曲线宽表 + 分析表（M2 预计算，state_label 供分状态切片）
2. walk-forward 分折（训练 8y → 验证 1y → 测试 1y，滚动 n_folds 折）
3. 每折：基线在训练段重估参数 → 测试段逐日 × 8 期限 × h∈{1,5,10} 生成预测
4. 指标汇总（总体/分期限/分状态/分 horizon/分折）+ 模型两两 DM 检验
5. experiment_record 落库 + 预测明细 Parquet 存 artifact + model_registry 注册（INACTIVE）

CLI：
    python -m pipeline.experiments.run_baselines [--models rw,arima,diebold_li] [--folds 4]
"""

import argparse
import json
import logging
import time
from datetime import date
from pathlib import Path

import pandas as pd

from .. import config, db
from ..analysis import compute_analysis, load_wide_curve
from ..evaluation import dm_matrix, generate_folds, summarize_predictions
from ..features import FEATURE_VERSION
from ..ingestion.symbols import MATURITY_CODES
from ..models import ARIMABaseline, DieboldLiBaseline, RWBaseline

logger = logging.getLogger("pipeline.experiments")

SEED = 42
TRAIN_YEARS, VAL_YEARS, TEST_YEARS = 8, 1, 1
HORIZONS = (1, 5, 10)

MODEL_FACTORIES = {
    "rw": lambda: RWBaseline(),
    "arima": lambda: ARIMABaseline(),
    "diebold_li": lambda: DieboldLiBaseline(),
}


def run_baselines(
    models: list[str] | None = None,
    n_folds: int = 4,
    horizons: tuple = HORIZONS,
) -> dict:
    t0 = time.time()
    models = models or list(MODEL_FACTORIES)
    wide = load_wide_curve(config.CURVE_TYPE)
    analysis = compute_analysis(wide)
    state_map = analysis.set_index("trade_date")["state_label"].to_dict()
    folds = generate_folds(wide.index, TRAIN_YEARS, VAL_YEARS, TEST_YEARS, n_folds)
    logger.info(
        "walk-forward %d 折：%s ~ %s（测试段覆盖 %s ~ %s）",
        len(folds), folds[0].train_start.date(), folds[0].train_end.date(),
        folds[0].test_start.date(), folds[-1].test_end.date(),
    )

    h_max = max(horizons)
    n_days = len(wide.index)
    all_preds: list[dict] = []
    per_model_metrics: dict[str, dict] = {}

    for name in models:
        model = MODEL_FACTORIES[name]()
        rows: list[dict] = []
        for fold in folds:
            # 与神经网络一致的固定训练窗，保留测试日曲线供因子模型取值。
            model.fit(wide.loc[fold.train_start:], fold.train_end.date())
            # 测试段内逐日预测起点（t + h_max 仍在数据内，保证目标可观测）
            test_days = wide.loc[fold.test_start: fold.test_end].index
            usable = [d for d in test_days if wide.index.get_loc(d) + h_max < n_days]
            for t in usable:
                t_date = t.date()
                for m in MATURITY_CODES:
                    y_asof = float(wide.at[t, m])
                    for h in horizons:
                        pos = wide.index.get_loc(t) + h
                        y_true = float(wide.iat[pos, wide.columns.get_loc(m)])
                        rows.append(
                            {
                                "model_id": model.model_id,
                                "fold": fold.fold_id,
                                "as_of_date": t_date,
                                "maturity_code": m,
                                "horizon": h,
                                "y_pred": round(float(model.predict(wide, t_date, m, h)), 4),
                                "y_true": round(y_true, 4),
                                "y_asof": round(y_asof, 4),
                                "state_label": state_map.get(t, "FLAT"),
                            }
                        )
        pred_df = pd.DataFrame(rows)
        all_preds.append(pred_df)
        per_model_metrics[model.model_id] = summarize_predictions(pred_df)
        logger.info(
            "%s 完成：%d 条预测，总体 RMSE=%s bp",
            model.model_id, len(pred_df), per_model_metrics[model.model_id]["overall"]["rmse_bp"],
        )

    # ---- 持久化 ----
    run_tag = time.strftime("%Y%m%d_%H%M%S")
    exp_dir = Path(config.ARTIFACT_DIR) / "experiments"
    exp_dir.mkdir(parents=True, exist_ok=True)

    pred_all = pd.concat(all_preds, ignore_index=True)
    pred_path = exp_dir / f"baseline_predictions_{run_tag}.parquet"
    pred_all.to_parquet(pred_path, index=False)

    dm = dm_matrix(pred_all, [MODEL_FACTORIES[n]().model_id for n in models])
    dm_path = exp_dir / f"baseline_dm_{run_tag}.json"
    dm_path.write_text(json.dumps(dm, ensure_ascii=False, indent=1), encoding="utf-8")

    with db.get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(MAX(data_version), 0) FROM yield_curve_daily")
        (data_snapshot_version,) = cur.fetchone()

        fold_spec = [
            {
                "fold": f.fold_id,
                "train": [str(f.train_start.date()), str(f.train_end.date())],
                "val": [str(f.val_start.date()), str(f.val_end.date())],
                "test": [str(f.test_start.date()), str(f.test_end.date())],
            }
            for f in folds
        ]
        for name in models:
            model = MODEL_FACTORIES[name]()
            mid = model.model_id
            exp_config = {
                "protocol": f"walk-forward {TRAIN_YEARS}y+{VAL_YEARS}y+{TEST_YEARS}y x {len(folds)} folds",
                "folds": fold_spec,
                "horizons": list(horizons),
                "maturities": MATURITY_CODES,
                "seed": SEED,
            }
            cur.execute(
                """
                INSERT INTO experiment_record
                    (model_id, config_json, data_snapshot_version, feature_version,
                     metrics_json, dm_matrix_path, git_commit, seed)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    mid,
                    json.dumps(exp_config, ensure_ascii=False),
                    int(data_snapshot_version),
                    "raw-v1" if mid in ("rw_v1", "arima_v1") else "ns-v1",
                    json.dumps(per_model_metrics[mid], ensure_ascii=False),
                    str(dm_path),
                    "no-git",
                    SEED,
                ),
            )
            # 模型注册（INACTIVE，人工确认后在管理页 activate —— 概要设计 6.3）
            cur.execute(
                """
                INSERT INTO model_registry
                    (model_id, model_type, feature_version, window_l, horizons, train_window,
                     metrics_summary, artifact_path, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'INACTIVE') AS new
                ON DUPLICATE KEY UPDATE
                    metrics_summary = new.metrics_summary, artifact_path = new.artifact_path,
                    train_window = new.train_window
                """,
                (
                    mid,
                    model.model_type,
                    "raw-v1" if mid in ("rw_v1", "arima_v1") else "ns-v1",
                    0,
                    ",".join(str(h) for h in horizons),
                    f"{folds[0].train_start.date()}~{folds[-1].train_end.date()}",
                    json.dumps(per_model_metrics[mid]["overall"], ensure_ascii=False),
                    str(pred_path),
                ),
            )
        conn.commit()

    summary = {
        "status": "SUCCESS",
        "models": models,
        "folds": len(folds),
        "test_span": [str(folds[0].test_start.date()), str(folds[-1].test_end.date())],
        "n_predictions": len(pred_all),
        "metrics": per_model_metrics,
        "dm_summary": dm["summary"],
        "predictions_path": str(pred_path),
        "dm_path": str(dm_path),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    logger.info("基线实验完成，用时 %.1fs", summary["elapsed_sec"])
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="基线 walk-forward 实验")
    parser.add_argument("--models", default="rw,arima,diebold_li")
    parser.add_argument("--folds", type=int, default=4)
    parser.add_argument("--json", dest="json_out", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    summary = run_baselines(models=[m.strip() for m in args.models.split(",")], n_folds=args.folds)
    if args.json_out:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"\nwalk-forward {summary['folds']} 折，测试段 {summary['test_span'][0]} ~ {summary['test_span'][1]}，"
              f"共 {summary['n_predictions']} 条预测")
        for mid, m in summary["metrics"].items():
            o = m["overall"]
            print(f"  {mid}: RMSE={o['rmse_bp']}bp MAE={o['mae_bp']}bp 方向命中={o['direction_hit']} (n={o['n']})")
        for pair, s in summary["dm_summary"].items():
            print(f"  DM {pair}: 更准 {s['m1_sq_loss_smaller']}/{s['tests']}，显著 {s['significant_at_5pct']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
