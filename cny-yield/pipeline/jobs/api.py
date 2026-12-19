"""pipeline 任务管理端点（概要设计 5.2 / 6.2：app-server/调度器调用）。

- POST /jobs/update          增量更新链（每日 17:00 调度）：
    回补(校验+落库+快照) → 重算 curve_analysis_daily → model-service reload（按最新数据重估）
    → Redis pred:* 预测缓存清理（数据更新后统一重建，概要设计 7）
- POST /jobs/backfill        手动全量回补（FR-1.4）
- GET  /jobs/status/{id}     任务状态查询
- GET  /healthz
"""

import logging
from datetime import date
from typing import Optional

import requests
from fastapi import BackgroundTasks, FastAPI
from pydantic import BaseModel

from .. import config, db
from ..analysis import run_analysis
from ..backfill import run_backfill

logger = logging.getLogger("pipeline.jobs")

app = FastAPI(title="cny-yield pipeline jobs", version="0.2.0")


def _daily_update_chain() -> None:
    """UC-5 完整链路（概要设计 6.2）。单点失败不扩散。"""
    summary = run_backfill(trigger_by="api:/jobs/update")
    if summary.get("status") not in ("SUCCESS", "PARTIAL"):
        logger.error("回补失败，跳过后续链路: %s", summary.get("error"))
        return
    try:
        ana = run_analysis()
        logger.info("分析表重算: %s", ana)
    except Exception as exc:  # noqa: BLE001
        logger.error("分析表重算失败: %s", exc)
    try:
        r = requests.post("http://model-service:8000/internal/reload", timeout=180)
        logger.info("model-service reload: %s", r.status_code)
    except Exception as exc:  # noqa: BLE001
        logger.error("model-service reload 失败: %s", exc)
    try:
        import redis as redis_lib

        rc = redis_lib.Redis(host=config.REDIS_HOST, port=config.REDIS_PORT)
        keys = rc.keys("pred:*")
        if keys:
            rc.delete(*keys)
        logger.info("预测缓存清理 %d 个 key", len(keys))
    except Exception as exc:  # noqa: BLE001
        logger.error("预测缓存清理失败: %s", exc)


class UpdateRequest(BaseModel):
    pass  # 增量更新无参数：从库内最后日期所在年续拉


class BackfillRequest(BaseModel):
    start: date = date(2006, 1, 1)
    end: Optional[date] = None
    force_full: bool = False


@app.post("/jobs/update")
def trigger_update(req: UpdateRequest, background: BackgroundTasks):
    background.add_task(_daily_update_chain)
    return {"code": 0, "message": "增量更新链已提交后台执行（回补→分析→推理重载→缓存清理）", "data": None}


@app.post("/jobs/backfill")
def trigger_backfill(req: BackfillRequest, background: BackgroundTasks):
    background.add_task(
        run_backfill,
        start=req.start,
        end=req.end,
        force_full=req.force_full,
        trigger_by="api:/jobs/backfill",
    )
    return {"code": 0, "message": "全量回补已提交后台执行", "data": None}


@app.get("/jobs/status/{task_id}")
def job_status(task_id: int):
    with db.get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, task_type, status, started_at, finished_at, error_msg, trigger_by "
            "FROM task_log WHERE id = %s",
            (task_id,),
        )
        row = cur.fetchone()
    if row is None:
        return {"code": 404, "message": "任务不存在", "data": None}
    keys = ("id", "task_type", "status", "started_at", "finished_at", "error_msg", "trigger_by")
    return {"code": 0, "message": "ok", "data": dict(zip(keys, row))}


@app.get("/jobs")
def job_list(limit: int = 20):
    with db.get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, task_type, status, started_at, finished_at, error_msg, trigger_by "
            "FROM task_log ORDER BY id DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall()
    keys = ("id", "task_type", "status", "started_at", "finished_at", "error_msg", "trigger_by")
    return {
        "code": 0,
        "message": "ok",
        "data": [dict(zip(keys, r)) for r in rows],
    }


@app.get("/healthz")
def healthz():
    try:
        with db.get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return {"status": "ok", "mysql": "up"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "degraded", "mysql": str(exc)}


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run(app, host="0.0.0.0", port=8000)
