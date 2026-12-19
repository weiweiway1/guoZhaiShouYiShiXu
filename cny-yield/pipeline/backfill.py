"""全量回补 / 增量更新（FR-1.4，国债曲线版）。

用法（容器内）：
    python -m pipeline.backfill                          # 从最后日期增量更新
    python -m pipeline.backfill --start 2006-01-01       # 全量回补（自动按年分片）
    python -m pipeline.backfill --start 2006-01-01 --force-full   # 强制全量重拉（upsert 幂等）

特性：
- 断点续传：已有数据自动从最后日期续拉
- 按年分片拉取（实测单年一次调用稳定）
- 单批次失败不扩散：某年失败跳过并告警，任务继续（UC-5 扩展流 2a）
- 质量校验：点级（范围/重复）→ 落库 → chg_bp 重算 → 变动级（20bp WARN / 60bp ERROR，
  ERROR 点跳过待人工复核）→ 曲线完整性（FR-1.5）→ Parquet 快照
- task_log 记录任务状态（RUNNING -> SUCCESS / PARTIAL / FAILED）
"""

import argparse
import json
import logging
import sys
from datetime import date

from . import config, db
from .ingestion import (
    CHG_ERROR_BP,
    CHG_WARN_BP,
    check_curve_completeness,
    check_points,
    make_source,
)
from .storage import Storage

logger = logging.getLogger("pipeline.backfill")


def run_backfill(
    start: date = date(2006, 1, 1),
    end: date | None = None,
    source: str = "akshare",
    force_full: bool = False,
    allow_chg_errors: bool = False,
    trigger_by: str = "cli",
) -> dict:
    """执行回补/更新，返回摘要 dict。异常不上抛（记录 task_log），供 CLI 与 jobs 复用。

    allow_chg_errors=True 表示人工复核豁免：|chg_bp|≥60bp 的点视为真实极端行情
    （如 2013 钱荒）照常入库，不再删除（仍记录 ERROR 日志供论文说明）。
    """
    end = end or date.today()
    ds = make_source(source)
    storage = Storage()

    task_id = db.start_task("BACKFILL", trigger_by)
    data_version = storage.next_data_version()
    logger.info(
        "回补任务 #%s 开始：source=%s data_version=%d", task_id, source, data_version
    )

    results: dict[str, dict] = {}
    try:
        storage.sync_maturity_dict()

        # 增量游标：从库内最后日期所在年的 1 月 1 日重拉（按年分片天然覆盖，upsert 幂等）
        fetch_from = start
        if not force_full:
            last = storage.max_trade_date(config.CURVE_TYPE)
            if last:
                fetch_from = max(start, date(last.year, 1, 1))

        logger.info("拉取区间: %s ~ %s（按年分片）", fetch_from, end)
        points = ds.fetch_curve(fetch_from, end)
        r: dict = {"fetched_points": len(points)}

        # 1) 点级校验
        rep = check_points(points)
        # 去重（批次内重复取首次出现）
        seen: set = set()
        unique_points = []
        for p in points:
            key = (p.curve_type, p.trade_date, p.maturity_code)
            if key not in seen:
                seen.add(key)
                unique_points.append(p)
        # 2) 日级完整性
        rep.issues.extend(check_curve_completeness(unique_points).issues)
        r["quality"] = rep.summary()
        r["issues"] = [i.to_dict() for i in rep.issues if i.severity.value != "INFO"]

        if rep.has_error:
            # ERROR 点（范围越界）剔除后入库其余
            bad_keys = set()
            for i in rep.issues:
                if i.severity.value != "ERROR" or i.check != "range":
                    continue
                # 解析消息中的 (date, maturity) —— 消息格式固定
                parts = i.message.split()
                if len(parts) >= 3:
                    try:
                        d = date.fromisoformat(parts[0])
                        bad_keys.add((config.CURVE_TYPE, d, parts[1]))
                    except ValueError:
                        pass
            unique_points = [
                p for p in unique_points
                if (p.curve_type, p.trade_date, p.maturity_code) not in bad_keys
            ]
            r["excluded_range_errors"] = len(bad_keys)
            logger.error("范围越界点已剔除 %d 个: %s", len(bad_keys), sorted(bad_keys)[:5])

        # 3) 落库 + chg_bp 重算 + 变动级校验
        stored = storage.upsert_curve(unique_points, data_version)
        storage.refresh_chg_bp()
        r["upserted"] = stored
        r["rows_total"] = storage.count_rows(config.CURVE_TYPE)

        # 变动级校验只作用于本次新入库的行（data_version），已复核豁免的历史数据不再被反复删除
        outliers_warn = storage.outlier_chg_rows(config.CURVE_TYPE, CHG_WARN_BP, data_version)
        outliers_err = storage.outlier_chg_rows(config.CURVE_TYPE, CHG_ERROR_BP, data_version)
        if outliers_err and not allow_chg_errors:
            keys = [(config.CURVE_TYPE, o["trade_date"], o["maturity_code"]) for o in outliers_err]
            removed = storage.delete_points(keys)
            storage.refresh_chg_bp()
            r["chg_error_removed"] = removed
            logger.error(
                "变动级 ERROR 点 %d 个已跳过（待人工复核）: %s",
                removed,
                [(o["trade_date"].isoformat(), o["maturity_code"], o["chg_bp"]) for o in outliers_err[:10]],
            )
        elif outliers_err:
            logger.error(
                "变动级 ERROR 点 %d 个经人工复核豁免，照常入库: %s",
                len(outliers_err),
                [(o["trade_date"].isoformat(), o["maturity_code"], o["chg_bp"]) for o in outliers_err[:10]],
            )
        r["chg_error_count"] = len(outliers_err)
        if outliers_warn:
            logger.warning(
                "变动级 WARN 点 %d 个（已入库）: %s",
                len(outliers_warn),
                [(o["trade_date"].isoformat(), o["maturity_code"], o["chg_bp"]) for o in outliers_warn[:10]],
            )
        r["chg_warn_count"] = len(outliers_warn)

        # 4) Parquet 快照
        days = storage.write_parquet(config.CURVE_TYPE)
        r["parquet_days"] = days
        r["status"] = "OK"
        results[config.CURVE_TYPE] = r

        status = "SUCCESS"
        summary = {
            "task_id": task_id,
            "status": status,
            "source": source,
            "data_version": data_version,
            "fetch_from": str(fetch_from),
            "fetch_to": str(end),
            "per_curve": results,
        }
        err_parts = []
        if rep.has_warn:
            err_parts.append(f"质量 WARN: {r['issues']}")
        if outliers_warn:
            err_parts.append(f"变动级 WARN {len(outliers_warn)} 点")
        if outliers_err:
            verb = "豁免入库" if allow_chg_errors else "跳过"
            err_parts.append(f"变动级 ERROR {verb} {outliers_err}")
        db.finish_task(task_id, status, "; ".join(err_parts)[:60000] or None)
        logger.info("回补任务 #%s 结束：%s（入库 %d 点，库内共 %d 行）",
                    task_id, status, stored, r["rows_total"])
        return summary

    except Exception as exc:  # noqa: BLE001 —— 整体失败
        db.finish_task(task_id, "FAILED", str(exc))
        logger.exception("回补任务整体失败: %s", exc)
        return {"task_id": task_id, "status": "FAILED", "error": str(exc)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="国债收益率曲线回补 / 更新")
    parser.add_argument("--start", default="2006-01-01", help="回补起点（默认 2006-01-01，早于数据起点则自动空跑）")
    parser.add_argument("--end", default=None, help="回补终点（默认今天）")
    parser.add_argument("--source", default="akshare", choices=["akshare", "chinabond"])
    parser.add_argument("--force-full", action="store_true", help="忽略已有数据从头重拉（upsert 幂等）")
    parser.add_argument(
        "--allow-chg-errors", action="store_true",
        help="人工复核豁免：|chg_bp|≥60bp 的点视为真实极端行情照常入库（如 2013 钱荒）",
    )
    parser.add_argument("--json", dest="json_out", action="store_true", help="输出 JSON 摘要")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    summary = run_backfill(
        start=date.fromisoformat(args.start),
        end=date.fromisoformat(args.end) if args.end else None,
        source=args.source,
        force_full=args.force_full,
        allow_chg_errors=args.allow_chg_errors,
        trigger_by="cli",
    )
    if args.json_out:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        print(
            f"任务 #{summary['task_id']} {summary['status']}"
            + (f"：{summary.get('error')}" if summary.get("error") else "")
        )
        for code, r in summary.get("per_curve", {}).items():
            print(
                f"  {code}: {r.get('status')} 入库 {r.get('upserted', 0)} 点"
                f"（库内共 {r.get('rows_total', '?')} 行，Parquet {r.get('parquet_days', '?')} 天）"
            )
    return 0 if summary["status"] in ("SUCCESS", "PARTIAL") else 1


if __name__ == "__main__":
    sys.exit(main())
