"""model-service FastAPI 入口（概要设计 5.2 服务间协议）。

端点（仅内网，由 app-server 调用）：
- POST /internal/predict        单点推理
- POST /internal/predict/batch  全期限×模型×horizon 批量刷新
- POST /internal/reload         模型热加载（FR-6.2）
- GET  /internal/models         已加载模型清单（调试用）
- GET  /healthz
"""

import logging
from contextlib import asynccontextmanager
from datetime import date
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .adapters import ModelManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("model_service")

manager = ModelManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        manager.load()
    except Exception as exc:  # noqa: BLE001 —— 启动失败不退出进程，healthz 呈现 degraded
        logger.error("模型初始加载失败: %s", exc)
    yield


app = FastAPI(title="cny-yield model-service", version="0.1.0", lifespan=lifespan)


class PredictRequest(BaseModel):
    maturity_code: str
    model_id: str
    horizon: int
    as_of: Optional[date] = None  # 预留：当前仅支持最新数据日


@app.post("/internal/predict")
def internal_predict(req: PredictRequest):
    if req.as_of is not None and str(req.as_of) != str(manager.as_of):
        raise HTTPException(501, f"历史 as_of 暂不支持（当前数据日 {manager.as_of}）")
    try:
        return {"code": 0, "message": "ok", "data": manager.predict(req.maturity_code, req.model_id, req.horizon)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


class BatchRequest(BaseModel):
    model_ids: Optional[list[str]] = None


@app.post("/internal/predict/batch")
def internal_predict_batch(req: BatchRequest):
    data = manager.predict_batch(req.model_ids)
    return {"code": 0, "message": "ok", "data": {"count": len(data), "predictions": data}}


@app.post("/internal/reload")
def internal_reload():
    try:
        loaded = manager.load()
        return {"code": 0, "message": "ok", "data": {"models": loaded}}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"reload 失败: {exc}") from exc


@app.get("/internal/models")
def internal_models():
    return {"code": 0, "message": "ok", "data": list(manager.meta.values())}


@app.get("/healthz")
def healthz():
    return {
        "status": "ok" if manager.models else "degraded",
        "models": list(manager.models),
        "as_of": str(manager.as_of) if manager.models else None,
    }
