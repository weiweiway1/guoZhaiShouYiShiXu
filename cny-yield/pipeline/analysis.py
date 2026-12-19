"""M2 曲线分析预计算：写入 curve_analysis_daily（概要设计 4.2）。

每交易日计算：
- level / slope / curvature：Nelson-Siegel 三因子（固定 λ=0.0609，OLS 拟合，见 pipeline/ns.py）
- spread_10y_1y、spread_30y_3m：关键期限利差（%）
- state_label：利率状态分段——过去 20 个交易日 10Y 累计变动（bp）：
    ≥ +10bp → UP（上行），≤ −10bp → DOWN（下行），其余 → FLAT（震荡）
  （评估协议"分状态切片"依赖此标签，需求 2.7）

CLI：python -m pipeline.analysis [--rebuild]
"""

import argparse
import logging

import numpy as np
import pandas as pd

from . import config
from .db import get_conn
from .ns import LAMBDA_DEFAULT, fit_ns
from .ingestion.symbols import MATURITY_CODES

logger = logging.getLogger("pipeline.analysis")

STATE_WINDOW = 20        # 状态分段的回看交易日数
STATE_THRESHOLD_BP = 10.0  # ±10bp 阈值

TAU_MONTHS = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36, "5Y": 60, "7Y": 84, "10Y": 120, "30Y": 360}


def load_wide_curve(curve_type: str = "CGB") -> pd.DataFrame:
    """从 MySQL 读宽表（行=交易日，列=期限），按日期升序。"""
    with get_conn() as conn:
        df = pd.read_sql(
            "SELECT trade_date, maturity_code, ytm FROM yield_curve_daily "
            "WHERE curve_type = %s ORDER BY trade_date",
            conn,
            params=(curve_type,),
        )
    wide = df.pivot_table(index="trade_date", columns="maturity_code", values="ytm")
    wide = wide[[c for c in MATURITY_CODES if c in wide.columns]]
    wide.index = pd.DatetimeIndex(pd.to_datetime(wide.index), name="trade_date")  # 统一时间索引
    return wide


def compute_analysis(wide: pd.DataFrame, lam: float = LAMBDA_DEFAULT) -> pd.DataFrame:
    """计算逐日分析指标。输入宽表（日期升序），输出与 curve_analysis_daily 对齐的 DataFrame。"""
    tau = np.array([TAU_MONTHS[c] for c in wide.columns], dtype=float)

    # NS 三因子（对每日横截面拟合）
    betas = np.array([fit_ns(row.values, tau, lam) for _, row in wide.iterrows()])
    out = pd.DataFrame(index=wide.index)
    out["level"] = betas[:, 0]
    out["slope"] = betas[:, 1]
    out["curvature"] = betas[:, 2]

    # 关键期限利差（%）
    out["spread_10y_1y"] = wide["10Y"] - wide["1Y"]
    out["spread_30y_3m"] = wide["30Y"] - wide["3M"]

    # 利率状态分段（过去 STATE_WINDOW 日 10Y 累计变动，bp）
    chg_20d_bp = (wide["10Y"].diff(STATE_WINDOW) * 100).round(2)
    out["state_label"] = np.where(
        chg_20d_bp >= STATE_THRESHOLD_BP,
        "UP",
        np.where(chg_20d_bp <= -STATE_THRESHOLD_BP, "DOWN", "FLAT"),
    )
    # 前 STATE_WINDOW 日无累计变动 → FLAT（数据起点冷启动）
    out.loc[chg_20d_bp.isna(), "state_label"] = "FLAT"
    out["state_20d_bp"] = chg_20d_bp

    out = out.reset_index()
    return out


def upsert_analysis_daily(df: pd.DataFrame) -> int:
    """写入 curve_analysis_daily（幂等，按 trade_date 覆盖更新）。"""
    if df.empty:
        return 0
    rows = [
        (
            r.trade_date,
            None if pd.isna(r.level) else round(float(r.level), 4),
            None if pd.isna(r.slope) else round(float(r.slope), 4),
            None if pd.isna(r.curvature) else round(float(r.curvature), 4),
            None if pd.isna(r.spread_10y_1y) else round(float(r.spread_10y_1y), 4),
            None if pd.isna(r.spread_30y_3m) else round(float(r.spread_30y_3m), 4),
            r.state_label,
        )
        for r in df.itertuples(index=False)
    ]
    sql = """
        INSERT INTO curve_analysis_daily
            (trade_date, level, slope, curvature, spread_10y_1y, spread_30y_3m, state_label)
        VALUES (%s, %s, %s, %s, %s, %s, %s) AS new
        ON DUPLICATE KEY UPDATE
            level = new.level, slope = new.slope, curvature = new.curvature,
            spread_10y_1y = new.spread_10y_1y, spread_30y_3m = new.spread_30y_3m,
            state_label = new.state_label
    """
    with get_conn() as conn, conn.cursor() as cur:
        cur.executemany(sql, rows)
        conn.commit()
    return len(rows)


def run_analysis(curve_type: str = None) -> dict:
    curve_type = curve_type or config.CURVE_TYPE
    wide = load_wide_curve(curve_type)
    if wide.empty:
        return {"status": "FAILED", "error": "无曲线数据，请先回补"}
    analysis = compute_analysis(wide)
    n = upsert_analysis_daily(analysis)
    # 状态分布摘要（论文素材）
    dist = analysis["state_label"].value_counts().to_dict()
    logger.info("curve_analysis_daily 写入 %d 天；状态分布: %s", n, dist)
    return {"status": "SUCCESS", "days": n, "state_distribution": dist}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="曲线分析预计算（curve_analysis_daily）")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    result = run_analysis()
    print(result)
    return 0 if result.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
