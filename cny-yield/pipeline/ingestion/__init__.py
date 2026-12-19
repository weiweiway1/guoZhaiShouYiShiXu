"""数据源抽象层（FR-1.6）：akshare 主源 / 中债官网备源实现同一接口。

接口变动只改适配层，上层（校验、落库、回补）不感知具体数据源。
"""

from .base import CurvePoint, DataSource, DataSourceError
from .akshare_ds import AkshareDataSource
from .quality import (
    CHG_ERROR_BP,
    CHG_WARN_BP,
    QualityReport,
    Severity,
    check_curve_completeness,
    check_points,
)
from .symbols import Maturity, maturities


def make_source(name: str = "akshare") -> DataSource:
    """按名称构造数据源；未知名称抛 ValueError。"""
    if name == "akshare":
        return AkshareDataSource()
    if name == "chinabond":
        from .backup_ds import ChinabondDataSource

        return ChinabondDataSource()
    raise ValueError(f"未知数据源: {name}（可选: akshare / chinabond）")


# QualityChecker 兼容别名（point 级检查）
QualityChecker = type("QualityChecker", (), {"check_points": staticmethod(check_points)})


__all__ = [
    "CurvePoint",
    "DataSource",
    "DataSourceError",
    "AkshareDataSource",
    "QualityChecker",
    "QualityReport",
    "Severity",
    "CHG_WARN_BP",
    "CHG_ERROR_BP",
    "check_points",
    "check_curve_completeness",
    "Maturity",
    "maturities",
    "make_source",
]
