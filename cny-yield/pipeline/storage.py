"""存储层（FR-1.3 双写）：MySQL yield_curve_daily 批量 upsert + Parquet 快照。

- chg_bp 入库时预计算（按 (curve_type, maturity_code) 全序列窗口函数重算，幂等）
- data_version 每次回补/更新任务 +1，行级标记数据快照版本
- Parquet 快照从 MySQL 读出后透视成宽表（date × 8 期限）写入（训练侧只读快照）
"""

import logging
from datetime import date
from pathlib import Path

import pandas as pd

from . import config
from .db import get_conn
from .ingestion.base import CurvePoint
from .ingestion.symbols import MATURITY_CODES, maturities

logger = logging.getLogger(__name__)


class Storage:
    _UPSERT_SQL = """
        INSERT INTO yield_curve_daily
            (curve_type, trade_date, maturity_code, ytm, data_version)
        VALUES (%s, %s, %s, %s, %s) AS new
        ON DUPLICATE KEY UPDATE
            ytm = new.ytm, data_version = new.data_version
    """

    # ---- 元数据 ----

    def sync_maturity_dict(self) -> None:
        with get_conn() as conn, conn.cursor() as cur:
            for m in maturities():
                cur.execute(
                    """
                    INSERT INTO maturity_dict (maturity_code, maturity_months, label)
                    VALUES (%s, %s, %s) AS new
                    ON DUPLICATE KEY UPDATE maturity_months = new.maturity_months, label = new.label
                    """,
                    (m.maturity_code, m.maturity_months, m.label),
                )
            conn.commit()

    # ---- 版本与增量游标 ----

    def next_data_version(self) -> int:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(data_version), 0) FROM yield_curve_daily")
            (v,) = cur.fetchone()
            return int(v) + 1

    def max_trade_date(self, curve_type: str) -> date | None:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT MAX(trade_date) FROM yield_curve_daily WHERE curve_type = %s", (curve_type,)
            )
            (d,) = cur.fetchone()
            return d

    def count_rows(self, curve_type: str) -> int:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM yield_curve_daily WHERE curve_type = %s", (curve_type,))
            (n,) = cur.fetchone()
            return int(n)

    # ---- 曲线写入 ----

    def upsert_curve(self, points: list[CurvePoint], data_version: int) -> int:
        if not points:
            return 0
        rows = [
            (p.curve_type, p.trade_date, p.maturity_code, p.ytm, data_version)
            for p in points
        ]
        with get_conn() as conn, conn.cursor() as cur:
            cur.executemany(self._UPSERT_SQL, rows)
            conn.commit()
        return len(rows)

    def refresh_chg_bp(self) -> None:
        """按 (curve_type, maturity_code) 全序列重算单日变动（bp），幂等。"""
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE yield_curve_daily d
                JOIN (
                    SELECT curve_type, trade_date, maturity_code, ytm,
                           LAG(ytm) OVER (
                               PARTITION BY curve_type, maturity_code ORDER BY trade_date
                           ) AS prev_ytm
                    FROM yield_curve_daily
                ) t ON d.curve_type = t.curve_type
                  AND d.trade_date = t.trade_date
                  AND d.maturity_code = t.maturity_code
                SET d.chg_bp = CASE
                    WHEN t.prev_ytm IS NULL THEN NULL
                    ELSE ROUND((t.ytm - t.prev_ytm) * 100, 2)
                END
                """
            )
            conn.commit()

    def delete_points(self, keys: list[tuple]) -> int:
        """删除指定数据点（ERROR 级复核流程：先跳过，人工复核后重补）。keys: [(curve_type, date, maturity)]"""
        if not keys:
            return 0
        with get_conn() as conn, conn.cursor() as cur:
            cur.executemany(
                "DELETE FROM yield_curve_daily WHERE curve_type=%s AND trade_date=%s AND maturity_code=%s",
                keys,
            )
            conn.commit()
            return cur.rowcount if cur.rowcount > 0 else len(keys)

    def outlier_chg_rows(self, curve_type: str, min_abs_bp: float, data_version: int | None = None) -> list[dict]:
        """库内 |chg_bp| ≥ min_abs_bp 的数据点（变动级校验数据源）。

        data_version 不为 None 时只查本次任务新入库的行——人工复核豁免的既有数据
        （如 2013 钱荒真实极端点）不因后续例行更新被反复删除（FR-1.2 数据治理设计）。
        """
        sql = """
            SELECT trade_date, maturity_code, chg_bp FROM yield_curve_daily
            WHERE curve_type = %s AND chg_bp IS NOT NULL AND ABS(chg_bp) >= %s
        """
        params: list = [curve_type, min_abs_bp]
        if data_version is not None:
            sql += " AND data_version = %s"
            params.append(data_version)
        sql += " ORDER BY trade_date"
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return [
                {"trade_date": d, "maturity_code": m, "chg_bp": float(v)}
                for d, m, v in cur.fetchall()
            ]

    # ---- Parquet 快照 ----

    def _parquet_path(self, curve_type: str) -> Path:
        p = Path(config.PARQUET_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p / f"yield_curve_{curve_type}.parquet"

    def write_parquet(self, curve_type: str) -> int:
        """从 MySQL 读全序列透视宽表（行=交易日，列=期限）写 Parquet（训练快照）。"""
        with get_conn() as conn:
            df = pd.read_sql(
                """
                SELECT trade_date, maturity_code, ytm, chg_bp, data_version
                FROM yield_curve_daily
                WHERE curve_type = %s
                ORDER BY trade_date
                """,
                conn,
                params=(curve_type,),
            )
        if df.empty:
            logger.warning("%s 无数据，跳过 Parquet 快照", curve_type)
            return 0
        wide = df.pivot_table(index="trade_date", columns="maturity_code", values="ytm")
        wide = wide[[c for c in MATURITY_CODES if c in wide.columns]]  # 固定期限列顺序
        # 附带 chg_bp 宽表（列名加后缀）
        chg = df.pivot_table(index="trade_date", columns="maturity_code", values="chg_bp")
        chg.columns = [f"{c}_chg_bp" for c in chg.columns]
        out = wide.join(chg, how="left").reset_index()
        out["curve_type"] = curve_type
        path = self._parquet_path(curve_type)
        out.to_parquet(path, index=False)
        logger.info("Parquet 快照 %s <- %d 天", path, len(out))
        return len(out)
