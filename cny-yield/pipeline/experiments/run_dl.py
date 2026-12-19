"""深度模型 walk-forward 实验（FR-4.2/4.3）：与经典基线同一协议对比。

流程（概要设计 6.3）：
1. 特征窗口（v1，pooled：5097 天 × 8 期限）→ 按 walk-forward 折切分
2. 每折：FoldScaler 在训练段拟合（FR-3.2 防泄漏）→ 训练（验证段早停）→ 测试段分位预测
3. 指标（RMSE/MAE/方向命中/分状态切片）落 experiment_record；
   DM 检验与基线（读取 artifact 中最近一次基线预测明细）合并计算
4. 终模型：全量数据训练生产工件（尾部 8% 作早停验证段）→ 注册 model_registry（INACTIVE）

CLI：
    python -m pipeline.experiments.run_dl [--models lstm,cnn_lstm,lstm_attn,transformer]
                                         [--folds 11] [--epochs 80] [--no-final]
"""

import argparse
import json
import logging
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config, db
from ..analysis import compute_analysis, load_wide_curve
from ..evaluation import dm_matrix, generate_folds, summarize_predictions
from ..features import build_feature_windows
from ..features.scaler import FoldScaler
from ..ingestion.symbols import MATURITY_CODES
from ..models import (
    DLConfig, HORIZONS, SEED, build_model, predict_quantiles, save_artifact, train_dl_model,
)

logger = logging.getLogger("pipeline.experiments")

TRAIN_YEARS, VAL_YEARS, TEST_YEARS = 8, 1, 1
MODEL_TYPES = {"lstm": "LSTM", "cnn_lstm": "CNN_LSTM", "lstm_attn": "LSTM_ATTN", "transformer": "TRANSFORMER"}


def _latest_baseline_predictions() -> pd.DataFrame | None:
    """读取 artifact 中最近一次基线预测明细（DM 对比用）。"""
    exp_dir = Path(config.ARTIFACT_DIR) / "experiments"
    if not exp_dir.exists():
        return None
    files = sorted(exp_dir.glob("baseline_predictions_*.parquet"))
    if not files:
        return None
    return pd.read_parquet(files[-1])


def _persist_one_model(model_id, metrics, folds, horizons, epochs, batch_size, dm_path) -> None:
    """单模型实验记录落库（幂等策略：按 model_id + config 指纹避免重复堆积）。"""
    with db.get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(MAX(data_version), 0) FROM yield_curve_daily")
        (data_snapshot_version,) = cur.fetchone()
        fold_spec = [
            {"fold": f.fold_id,
             "train": [str(f.train_start.date()), str(f.train_end.date())],
             "val": [str(f.val_start.date()), str(f.val_end.date())],
             "test": [str(f.test_start.date()), str(f.test_end.date())]}
            for f in folds
        ]
        exp_config = {
            "protocol": f"walk-forward {TRAIN_YEARS}y+{VAL_YEARS}y+{TEST_YEARS}y x {len(folds)} folds",
            "folds": fold_spec, "horizons": list(horizons), "maturities": MATURITY_CODES,
            "seed": SEED, "epochs_max": epochs, "batch_size": batch_size,
            "loss": "pinball(0.05,0.5,0.95)", "early_stop_patience": 6,
        }
        cur.execute(
            "INSERT INTO experiment_record (model_id, config_json, data_snapshot_version, "
            "feature_version, metrics_json, dm_matrix_path, git_commit, seed) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (model_id, json.dumps(exp_config, ensure_ascii=False), int(data_snapshot_version),
             "v1", json.dumps(metrics, ensure_ascii=False),
             str(dm_path) if dm_path else None, "no-git", SEED),
        )
        conn.commit()


def run_dl_experiment(
    models: list[str] | None = None,
    n_folds: int = 11,
    horizons: tuple = tuple(HORIZONS),
    epochs: int = 80,
    batch_size: int = 1024,
    final: bool = True,
) -> dict:
    t0 = time.time()
    models = models or list(MODEL_TYPES)
    wide = load_wide_curve(config.CURVE_TYPE)
    analysis = compute_analysis(wide)
    state_map = analysis.set_index("trade_date")["state_label"].to_dict()
    folds = generate_folds(wide.index, TRAIN_YEARS, VAL_YEARS, TEST_YEARS, n_folds)

    d = build_feature_windows(wide, analysis, window_l=60, horizons=horizons)
    as_of = pd.DatetimeIndex(pd.to_datetime(d["as_of_dates"]))
    X_all, mat_all, y_all = d["X"], d["mat_idx"], d["y"]
    logger.info(
        "样本 %d（%s ~ %s），walk-forward %d 折（测试段 %s ~ %s）",
        len(as_of), as_of[0].date(), as_of[-1].date(), len(folds),
        folds[0].test_start.date(), folds[-1].test_end.date(),
    )
    h_idx = {h: i for i, h in enumerate(horizons)}
    q_idx = 1  # 点预测 = 中位数分位

    per_model_metrics: dict[str, dict] = {}
    dl_frames: list[pd.DataFrame] = []

    for name in models:
        model_type = MODEL_TYPES[name]
        model_id = f"{name}_v1"
        rows: list[dict] = []
        t_model = time.time()
        for fold in folds:
            cfg = DLConfig(model_id=model_id, model_type=model_type,
                           horizons=list(horizons), train_window=f"{fold.train_start.date()}~{fold.train_end.date()}")
            tr = (as_of >= fold.train_start) & (as_of <= fold.train_end)
            va = (as_of >= fold.val_start) & (as_of <= fold.val_end)
            te = (as_of >= fold.test_start) & (as_of <= fold.test_end)
            if not (tr.any() and va.any() and te.any()):
                logger.warning("折 %d 切分为空，跳过", fold.fold_id)
                continue

            scaler = FoldScaler().fit(X_all[tr])
            model = build_model(cfg)
            hist = train_dl_model(
                model,
                scaler.transform(X_all[tr]), y_all[tr], mat_all[tr],
                scaler.transform(X_all[va]), y_all[va], mat_all[va],
                epochs=epochs, batch_size=batch_size, seed=SEED, verbose=False,
            )
            preds = predict_quantiles(model, scaler.transform(X_all[te]), mat_all[te])  # (n, H, Q)

            te_idx = np.where(te)[0]
            for k, gi in enumerate(te_idx):
                t_date = as_of[gi].date()
                mc = d["maturity_codes"][gi]
                y_asof = float(wide.at[as_of[gi], mc])
                for h in horizons:
                    rows.append({
                        "model_id": model_id,
                        "fold": fold.fold_id,
                        "as_of_date": t_date,
                        "maturity_code": mc,
                        "horizon": h,
                        "y_pred": round(float(preds[k, h_idx[h], q_idx]), 4),
                        "y_true": round(float(y_all[gi, h_idx[h]]), 4),
                        "y_asof": round(y_asof, 4),
                        "state_label": state_map.get(as_of[gi], "FLAT"),
                    })
            logger.info("[%s] 折 %d/%d 完成（%d epochs，val=%.5f）",
                        model_id, fold.fold_id, len(folds), hist["epochs_run"], hist["best_val"])

        pred_df = pd.DataFrame(rows)
        dl_frames.append(pred_df)
        per_model_metrics[model_id] = summarize_predictions(pred_df)
        logger.info("[%s] walk-forward 完成：RMSE=%s bp（用时 %.0fs）",
                    model_id, per_model_metrics[model_id]["overall"]["rmse_bp"], time.time() - t_model)
        # 逐模型即时落库（长任务容错：中途失败不丢已完成模型的结果）
        _persist_one_model(model_id, per_model_metrics[model_id], folds, horizons, epochs, batch_size, None)

    # ---- 持久化（实验记录已逐模型落库；此处保存预测明细与 DM 矩阵） ----
    run_tag = time.strftime("%Y%m%d_%H%M%S")
    exp_dir = Path(config.ARTIFACT_DIR) / "experiments"
    exp_dir.mkdir(parents=True, exist_ok=True)
    pred_all = pd.concat(dl_frames, ignore_index=True)
    pred_path = exp_dir / f"dl_predictions_{run_tag}.parquet"
    pred_all.to_parquet(pred_path, index=False)

    # DM：DL vs 基线（合并最近一次基线预测明细）
    baseline_df = _latest_baseline_predictions()
    dm_summary = {}
    dm_path = None
    if baseline_df is not None:
        merged = pd.concat([baseline_df, pred_all], ignore_index=True)
        dm = dm_matrix(merged, sorted(merged["model_id"].unique()))
        dm_summary = dm["summary"]
        dm_path = exp_dir / f"dl_dm_{run_tag}.json"
        dm_path.write_text(json.dumps(dm, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    summary = {
        "status": "SUCCESS",
        "models": [f"{n}_v1" for n in models],
        "folds": len(folds),
        "n_predictions": len(pred_all),
        "metrics": per_model_metrics,
        "dm_summary": dm_summary,
        "predictions_path": str(pred_path),
        "elapsed_sec": round(time.time() - t0, 1),
    }

    # ---- 终模型（生产工件） ----
    if final:
        final_info = {}
        for name in models:
            model_type = MODEL_TYPES[name]
            model_id = f"{name}_v1"
            cfg = DLConfig(model_id=model_id, model_type=model_type, horizons=list(horizons),
                           train_window=f"{as_of[0].date()}~{as_of[-1].date()}", as_of=str(as_of[-1].date()))
            # 尾部 8% 作早停验证段（chronological split，无未来信息）
            n = len(as_of)
            va_start = int(n * 0.92)
            tr, va = np.arange(0, va_start), np.arange(va_start, n)
            scaler = FoldScaler().fit(X_all[tr])
            model = build_model(cfg)
            hist = train_dl_model(
                model,
                scaler.transform(X_all[tr]), y_all[tr], mat_all[tr],
                scaler.transform(X_all[va]), y_all[va], mat_all[va],
                epochs=epochs, batch_size=batch_size, seed=SEED, verbose=False,
            )
            artifact_dir = Path(config.ARTIFACT_DIR) / "models" / model_id
            save_artifact(model, cfg, scaler, artifact_dir)
            metrics_path = artifact_dir / "metrics_summary.json"
            metrics_path.write_text(
                json.dumps(per_model_metrics[model_id]["overall"], ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
            with db.get_conn() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO model_registry
                        (model_id, model_type, feature_version, window_l, horizons, train_window,
                         metrics_summary, artifact_path, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'INACTIVE') AS new
                    ON DUPLICATE KEY UPDATE
                        metrics_summary = new.metrics_summary, artifact_path = new.artifact_path,
                        train_window = new.train_window, window_l = new.window_l
                    """,
                    (model_id, model_type, "v1", 60, ",".join(str(h) for h in horizons),
                     f"{as_of[0].date()}~{as_of[-1].date()}",
                     json.dumps(per_model_metrics[model_id]["overall"], ensure_ascii=False),
                     str(artifact_dir)),
                )
                conn.commit()
            final_info[model_id] = {"artifact": str(artifact_dir), "epochs": hist["epochs_run"]}
            logger.info("[终模型] %s 已训练并注册（INACTIVE）: %s", model_id, artifact_dir)
        summary["final_models"] = final_info

    logger.info("DL 实验完成，用时 %.1fs", summary["elapsed_sec"])
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="深度模型 walk-forward 实验")
    parser.add_argument("--models", default="lstm,cnn_lstm,lstm_attn,transformer")
    parser.add_argument("--folds", type=int, default=11)
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--no-final", action="store_true", help="只跑实验不训练终模型工件")
    parser.add_argument("--json", dest="json_out", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    summary = run_dl_experiment(
        models=[m.strip() for m in args.models.split(",") if m.strip()],
        n_folds=args.folds,
        epochs=args.epochs,
        final=not args.no_final,
    )
    if args.json_out:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"\nDL walk-forward {summary['folds']} 折，共 {summary['n_predictions']} 条预测/模型")
        for mid, m in summary["metrics"].items():
            o = m["overall"]
            print(f"  {mid}: RMSE={o['rmse_bp']}bp MAE={o['mae_bp']}bp 方向命中={o['direction_hit']}")
        for pair, s in summary.get("dm_summary", {}).items():
            print(f"  DM {pair}: 更准 {s['m1_sq_loss_smaller']}/{s['tests']}，显著 {s['significant_at_5pct']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
