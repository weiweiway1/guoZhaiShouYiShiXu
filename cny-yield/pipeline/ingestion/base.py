"""DataSource 抽象接口与标准化曲线数据点（概要设计 3.1 ingestion/base.py）。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date


class DataSourceError(RuntimeError):
    """数据源访问失败（重试耗尽后抛出，上层决定跳过该区间）。"""


@dataclass(frozen=True)
class CurvePoint:
    """标准化曲线数据点：某曲线某日某期限的到期收益率。

    与 yield_curve_daily 表对齐（chg_bp 由落库时预计算）。
    """

    curve_type: str
    trade_date: date
    maturity_code: str  # '3M','6M','1Y','3Y','5Y','7Y','10Y','30Y'
    ytm: float | None


class DataSource(ABC):
    """数据源适配器抽象。实现方负责：中文列名映射、宽表转长表、重试与限频。"""

    name: str = "abstract"

    @abstractmethod
    def fetch_curve(self, start: date, end: date) -> list[CurvePoint]:
        """拉取 [start, end] 闭区间主曲线（国债）全部期限点数据；失败抛 DataSourceError。"""
