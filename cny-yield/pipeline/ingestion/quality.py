"""质量校验（FR-1.2 / FR-1.5，v0.3 需求口径）。

数据点级检查：YTM 范围越界、重复记录。
日级检查：曲线完整性（每交易日 8 期限点齐全）。
变动级检查（基于库内 chg_bp）：|单日变动| ≥ 20bp 记 WARN、≥ 60bp 记 ERROR（需人工复核，
历史极端事件如 2013 钱荒短端可能触发）。

ERROR 的数据点不入库（跳过该点，人工复核后重补）；WARN 照常入库并标注。
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum

from .base import CurvePoint
from .symbols import MATURITY_CODES

logger = logging.getLogger(__name__)

CHG_WARN_BP = 20.0   # |单日变动| ≥ 20bp → WARN
CHG_ERROR_BP = 60.0  # |单日变动| ≥ 60bp → ERROR（该点跳过，人工复核）
YTM_MIN, YTM_MAX = 0.0, 10.0  # 合理范围（%），越界即数据错误


class Severity(str, Enum):
    INFO = "INFO"
    WARN = "WARN"    # 可入库，人工复核
    ERROR = "ERROR"  # 该数据点跳过不入库（UC-5 扩展流 2a）


@dataclass
class Issue:
    check: str
    severity: Severity
    message: str

    def to_dict(self) -> dict:
        return {"check": self.check, "severity": self.severity.value, "message": self.message}


@dataclass
class QualityReport:
    issues: list[Issue] = field(default_factory=list)

    @property
    def has_error(self) -> bool:
        return any(i.severity == Severity.ERROR for i in self.issues)

    @property
    def has_warn(self) -> bool:
        return any(i.severity == Severity.WARN for i in self.issues)

    def add(self, check: str, severity: Severity, message: str) -> None:
        self.issues.append(Issue(check, severity, message))

    def to_dict(self) -> dict:
        return {"passed": not self.has_error, "issues": [i.to_dict() for i in self.issues]}

    def summary(self) -> str:
        errs = sum(1 for i in self.issues if i.severity == Severity.ERROR)
        warns = sum(1 for i in self.issues if i.severity == Severity.WARN)
        return f"ERROR={errs} WARN={warns}"


def check_points(points: list[CurvePoint]) -> QualityReport:
    """点级检查（拉取批次内）：范围越界、重复记录。"""
    rep = QualityReport()
    if not points:
        rep.add("empty", Severity.WARN, "本批次无任何数据点")
        return rep

    # 1) YTM 范围越界
    bad = [p for p in points if p.ytm is not None and not (YTM_MIN <= p.ytm <= YTM_MAX)]
    if bad:
        for p in bad[:10]:
            rep.add("range", Severity.ERROR, f"{p.trade_date} {p.maturity_code} YTM={p.ytm} 超出 [{YTM_MIN},{YTM_MAX}]")
        if len(bad) > 10:
            rep.add("range", Severity.ERROR, f"另有 {len(bad) - 10} 个越界点")

    # 2) 重复（curve, date, maturity）
    seen: set = set()
    dups: list = []
    for p in points:
        key = (p.curve_type, p.trade_date, p.maturity_code)
        if key in seen:
            dups.append(key)
        seen.add(key)
    if dups:
        rep.add("duplicate", Severity.WARN, f"批次内重复记录 {len(dups)} 条（取首次出现）: {dups[:5]}")
    return rep


def check_curve_completeness(points: list[CurvePoint]) -> QualityReport:
    """日级曲线完整性（FR-1.5）：每个交易日 8 期限点应齐全。"""
    rep = QualityReport()
    by_date: dict = defaultdict(set)
    for p in points:
        if p.ytm is not None:
            by_date[p.trade_date].add(p.maturity_code)
    missing_days = {
        d: sorted(set(MATURITY_CODES) - codes) for d, codes in by_date.items() if len(codes) < len(MATURITY_CODES)
    }
    if missing_days:
        sample = list(missing_days.items())[:5]
        rep.add(
            "completeness",
            Severity.WARN,
            f"期限点缺失日 {len(missing_days)} 天（该点按缺失处理）: {sample}",
        )
    return rep


def check_chg_outliers(rows: list[dict]) -> QualityReport:
    """变动级检查（基于库内 chg_bp，落库后执行）。

    rows: [{"trade_date": date, "maturity_code": str, "chg_bp": float}, ...]
    返回 WARN/ERROR 清单；ERROR 点由调用方负责删除并复核。
    """
    rep = QualityReport()
    warn_pts = [r for r in rows if abs(r["chg_bp"]) >= CHG_WARN_BP]
    error_pts = [r for r in rows if abs(r["chg_bp"]) >= CHG_ERROR_BP]
    if warn_pts:
        rep.add(
            "chg_bp",
            Severity.WARN,
            f"|单日变动|≥{CHG_WARN_BP:.0f}bp 共 {len(warn_pts)} 点: "
            + "; ".join(f"{r['trade_date']} {r['maturity_code']} {r['chg_bp']:+.1f}bp" for r in warn_pts[:10]),
        )
    if error_pts:
        rep.add(
            "chg_bp",
            Severity.ERROR,
            f"|单日变动|≥{CHG_ERROR_BP:.0f}bp 共 {len(error_pts)} 点（该点跳过，需人工复核）: "
            + "; ".join(f"{r['trade_date']} {r['maturity_code']} {r['chg_bp']:+.1f}bp" for r in error_pts[:10]),
        )
    return rep
