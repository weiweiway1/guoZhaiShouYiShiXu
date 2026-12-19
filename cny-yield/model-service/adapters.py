"""model-service：统一推理微服务（概要设计 3.2 / 5.2）。

启动时从 model_registry 加载 status=ACTIVE 的模型并全量拟合（经典基线）；
深度模型（PyTorch）后续以工件目录形式接入同一适配协议。

90% 预测区间：尾随 500 交易日窗口上按 (期限, horizon) 统计模型 h 步预测误差的
5%/95% 分位数，区间 = [pred + q5(err), pred + q95(err)]（近似，答辩可说明其局限，
DL 模型将换分位数头——概要设计遗留问题 1 的既定方案）。
"""

import logging
from datetime import date

import numpy as np

from pipeline.analysis import compute_analysis, load_wide_curve
from pipeline.db import get_conn
from pipeline.ingestion.symbols import MATURITY_CODES
from pipeline.models import ARIMABaseline, DieboldLiBaseline, RWBaseline

logger = logging.getLogger("model_service")

MODEL_CLASSES = {
    "RW": RWBaseline,
    "ARIMA": ARIMABaseline,
    "DIEBOLD_LI": DieboldLiBaseline,
    # 深度模型：加载 artifact 工件（model.pt + config.json + scaler_stats.npz）
    "LSTM": "dl",
    "CNN_LSTM": "dl",
    "LSTM_ATTN": "dl",
    "TRANSFORMER": "dl",
}

TRAILING_DAYS = 500  # 区间估计的尾随窗口（仅经典基线；DL 用原生分位头）


class _DLServingModel:
    """深度模型服务端包装：加载工件 + 最新特征窗口推理（分位数头出 90% 区间）。"""

    def __init__(self, artifact_dir: str):
        from pipeline.models import load_artifact

        self.model, self.cfg, self.mean, self.std = load_artifact(artifact_dir)
        self.artifact_dir = str(artifact_dir)

    def predict(self, feats_tail: np.ndarray, maturity_code: str, horizon: int):
        """feats_tail: (window_l, 20) 未标准化特征。返回 (点预测, 区间低, 区间高)。"""
        from pipeline.models import predict_quantiles

        if feats_tail.shape[0] != self.cfg.window_l:
            raise ValueError(f"特征窗口长度 {feats_tail.shape[0]} ≠ window_l={self.cfg.window_l}")
        x = (feats_tail - self.mean) / self.std
        x = np.nan_to_num(x, nan=0.0)
        mat_idx = np.array([MATURITY_CODES.index(maturity_code)])
        q = predict_quantiles(self.model, x[None].astype(np.float32), mat_idx)  # (1, H, Q)
        hi = list(self.cfg.horizons).index(horizon)
        return float(q[0, hi, 1]), float(q[0, hi, 0]), float(q[0, hi, 2])


class ModelManager:
    """模型加载与生命周期（热切换支持 reload）。"""

    def __init__(self):
        self._wide = None
        self._feats_tail = None   # 最近 window_l 天的日特征（DL 推理输入）
        self.models: dict = {}        # model_id -> 已拟合基线
        self.dl_models: dict = {}     # model_id -> _DLServingModel
        self.meta: dict = {}          # model_id -> {model_type, horizons, metrics_summary}
        self._intervals: dict = {}    # (model_id, maturity, horizon) -> (q5, q95)，仅基线

    # ---- 加载 ----

    def load(self) -> list[str]:
        self.models.clear()
        self.dl_models.clear()
        self.meta.clear()
        self._intervals.clear()

        self._wide = load_wide_curve("CGB")
        if self._wide is None or self._wide.empty:
            raise RuntimeError("曲线数据为空，请先回补")
        today = self._wide.index[-1].date()

        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT model_id, model_type, horizons, metrics_summary, artifact_path "
                "FROM model_registry WHERE status = 'ACTIVE'"
            )
            rows = cur.fetchall()

        horizons_all: set[int] = set()
        baseline_horizons: set[int] = set()
        for model_id, model_type, horizons, metrics, artifact_path in rows:
            entry = MODEL_CLASSES.get(model_type)
            if entry is None:
                logger.warning("跳过 %s（类型 %s 不受支持）", model_id, model_type)
                continue
            if entry == "dl":
                if not artifact_path:
                    logger.warning("跳过 %s（无 artifact_path）", model_id)
                    continue
                try:
                    self.dl_models[model_id] = _DLServingModel(artifact_path)
                    hs = [int(h) for h in str(horizons).split(",")]
                except Exception as exc:  # noqa: BLE001
                    logger.error("DL 工件加载失败 %s: %s", model_id, exc)
                    continue
                logger.info("加载 DL 工件 %s（%s, %s）", model_id, model_type, artifact_path)
            else:
                logger.info("加载 %s（%s），全量拟合至 %s ...", model_id, model_type, today)
                m = entry()
                m.fit(self._wide, today)
                self.models[model_id] = m
                hs = [int(h) for h in str(horizons).split(",")]
                baseline_horizons.update(hs)
            self.meta[model_id] = {
                "model_id": model_id,
                "model_type": model_type,
                "horizons": hs,
                "metrics_summary": metrics,
            }
            horizons_all.update(hs)

        # DL 推理输入：最近 window_l 天日特征（特征 v1，与训练侧 pipeline.features 一致）
        if self.dl_models:
            from pipeline.features import build_daily_features

            window_l = max(m.cfg.window_l for m in self.dl_models.values())
            analysis = compute_analysis(self._wide)
            feats = build_daily_features(self._wide, analysis)
            self._feats_tail = feats.tail(window_l).to_numpy(dtype=np.float32)
            logger.info("DL 特征窗口就绪：最近 %d 天 × %d 维", *self._feats_tail.shape)

        if not (self.models or self.dl_models):
            logger.warning("model_registry 无可用 ACTIVE 模型")
        if self.models:
            self._compute_intervals(sorted(baseline_horizons))
        logger.info("模型加载完成：基线 %s + DL %s", list(self.models), list(self.dl_models))
        return list(self.models) + list(self.dl_models)

    def _compute_intervals(self, horizons: list[int]) -> None:
        """尾随窗口 h 步误差分位数（启动/重载时一次性计算）。"""
        if not self.models or not horizons:
            return
        n = len(self._wide)
        h_max = max(horizons)
        start = max(60, n - TRAILING_DAYS)  # 保证有历史上下文
        errs: dict = {}
        mat_col = {m: self._wide.columns.get_loc(m) for m in MATURITY_CODES}
        for i in range(start, n - h_max):
            t_date = self._wide.index[i].date()
            for mid, m in self.models.items():
                for mat in MATURITY_CODES:
                    for h in horizons:
                        pos = i + h
                        y_true = float(self._wide.iat[pos, mat_col[mat]])
                        try:
                            y_pred = float(m.predict(self._wide, t_date, mat, h))
                        except Exception:  # noqa: BLE001
                            continue
                        errs.setdefault((mid, mat, h), []).append(y_true - y_pred)
        for key, e in errs.items():
            q5, q95 = np.quantile(e, [0.05, 0.95])
            self._intervals[key] = (float(q5), float(q95))
        logger.info(
            "区间估计完成：%d 组 (模型×期限×horizon)，尾窗口 %d 个起点",
            len(self._intervals), max(0, n - h_max - start),
        )

    # ---- 推理 ----

    @property
    def as_of(self) -> date:
        return self._wide.index[-1].date()

    def predict(self, maturity_code: str, model_id: str, horizon: int) -> dict:
        is_dl = model_id in self.dl_models
        if not is_dl and model_id not in self.models:
            raise ValueError(f"模型未加载或不存在: {model_id}")
        if maturity_code not in MATURITY_CODES:
            raise ValueError(f"未知期限代码: {maturity_code}")
        if horizon not in self.meta[model_id]["horizons"]:
            raise ValueError(f"horizon={horizon} 不在模型支持范围 {self.meta[model_id]['horizons']}")
        y_cur = float(self._wide.iloc[-1][maturity_code])
        if is_dl:
            window_l = self.dl_models[model_id].cfg.window_l
            pred, low, high = self.dl_models[model_id].predict(
                self._feats_tail[-window_l:], maturity_code, horizon
            )
            q5, q95 = round(pred - low, 4), round(high - pred, 4)  # 仅日志口径
            interval_low, interval_high = low, high
        else:
            m = self.models[model_id]
            pred = float(m.predict(self._wide, self.as_of, maturity_code, horizon))
            q5, q95 = self._intervals.get((model_id, maturity_code, horizon), (None, None))
            interval_low = pred + q5 if q5 is not None else None
            interval_high = pred + q95 if q95 is not None else None
        return {
            "maturity_code": maturity_code,
            "model_id": model_id,
            "horizon": horizon,
            "as_of_date": str(self.as_of),
            "ytm_pred": round(pred, 4),
            "chg_bp_pred": round((pred - y_cur) * 100, 2),
            "interval_low": round(interval_low, 4) if interval_low is not None else None,
            "interval_high": round(interval_high, 4) if interval_high is not None else None,
        }

    def predict_batch(self, model_ids: list[str] | None = None) -> list[dict]:
        out = []
        for mid in model_ids or (list(self.models) + list(self.dl_models)):
            for mat in MATURITY_CODES:
                for h in self.meta[mid]["horizons"]:
                    try:
                        out.append(self.predict(mat, mid, h))
                    except Exception as exc:  # noqa: BLE001 —— 单点失败不扩散
                        logger.warning("批量推理失败 %s/%s/h%s: %s", mid, mat, h, exc)
        return out
