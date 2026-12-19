"""akshare 适配器（主源）：bond_china_yield 中债收益率曲线（源为中债官网）。

- 按日期区间拉取，宽表（每日期限一列）→ 长表 CurvePoint
- 只取主曲线：中债国债收益率曲线（curve_type='CGB'）
- 职责：中文列名映射、数值清洗（'--'/空值 → NaN）、指数退避重试、限频休眠
- 大区间按年分片拉取（实测单年一次调用稳定可用）
"""

import logging
import time
from datetime import date, timedelta

import pandas as pd

from .. import config
from .base import CurvePoint, DataSource, DataSourceError
from .symbols import find_by_column

logger = logging.getLogger(__name__)


class AkshareDataSource(DataSource):
    name = "akshare"

    def __init__(
        self,
        chunk_years: bool = True,
        retries: int = 3,
        backoff_seconds: tuple = (2, 8, 30),
        sleep_between_calls: float = 1.0,
    ):
        self._chunk_years = chunk_years
        self._retries = retries
        self._backoff = backoff_seconds
        self._sleep_between = sleep_between_calls

    # ---- 对外接口 ----

    def fetch_curve(self, start: date, end: date) -> list[CurvePoint]:
        if not self._chunk_years:
            return self._normalize(self._fetch_with_retry(start, end), start, end)

        # 按年分片（含首尾两年）
        points: list[CurvePoint] = []
        for lo, hi in self._year_chunks(start, end):
            df = self._fetch_with_retry(lo, hi)
            points.extend(self._normalize(df, lo, hi))
            time.sleep(self._sleep_between)  # 限频
        return points

    # ---- 内部实现 ----

    @staticmethod
    def _year_chunks(start: date, end: date):
        """生成 [(年初, 年末)] 分片，首尾年份取与 [start,end] 的交集。"""
        year = start.year
        while year <= end.year:
            lo = max(start, date(year, 1, 1))
            hi = min(end, date(year, 12, 31))
            if lo <= hi:
                yield lo, hi
            year += 1

    def _fetch_raw(self, start: date, end: date) -> pd.DataFrame:
        import akshare as ak

        return ak.bond_china_yield(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))

    def _fetch_with_retry(self, start: date, end: date) -> pd.DataFrame:
        """指数退避重试（UC-5 扩展流 1a）。"""
        last_exc: Exception | None = None
        for attempt in range(self._retries):
            try:
                return self._fetch_raw(start, end)
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                wait = self._backoff[min(attempt, len(self._backoff) - 1)]
                logger.warning(
                    "akshare 拉取 %s~%s 失败(第%d次): %s，%ss 后重试",
                    start, end, attempt + 1, exc, wait,
                )
                time.sleep(wait)
        raise DataSourceError(f"akshare 拉取 {start}~{end} 重试耗尽: {last_exc}") from last_exc

    @staticmethod
    def _clean_number(series: pd.Series) -> pd.Series:
        """清洗数值列：'--'、空串 -> NaN。"""
        return pd.to_numeric(
            series.astype(str).str.replace("--", "", regex=False), errors="coerce"
        )

    def _normalize(self, df: pd.DataFrame, start: date, end: date) -> list[CurvePoint]:
        if df is None or df.empty:
            logger.info("%s~%s 无数据（可能早于曲线发布起点）", start, end)
            return []

        if "曲线名称" not in df.columns or "日期" not in df.columns:
            raise DataSourceError(f"bond_china_yield 返回列异常: {list(df.columns)}")

        # 只取国债主曲线
        df = df.loc[df["曲线名称"].astype(str) == config.CURVE_NAME_CN].copy()
        if df.empty:
            return []

        df["日期"] = pd.to_datetime(df["日期"]).dt.date
        df = (
            df.drop_duplicates(subset="日期")
            .sort_values("日期")
            .loc[lambda d: (d["日期"] >= start) & (d["日期"] <= end)]
        )

        points: list[CurvePoint] = []
        date_idx = df.columns.get_loc("日期")
        columns = list(df.columns)
        for row in df.itertuples(index=False):
            trade_date = row[date_idx]
            for idx, value in enumerate(row):
                if idx == date_idx:
                    continue
                m = find_by_column(str(columns[idx]))
                if m is None:
                    continue
                raw = pd.to_numeric(str(value).replace("--", ""), errors="coerce")
                points.append(
                    CurvePoint(
                        curve_type=config.CURVE_TYPE,
                        trade_date=trade_date,
                        maturity_code=m.maturity_code,
                        ytm=None if pd.isna(raw) else float(raw),
                    )
                )
        return points
