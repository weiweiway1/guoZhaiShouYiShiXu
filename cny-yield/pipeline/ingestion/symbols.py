"""期限字典：中债国债收益率曲线 8 个关键期限点（需求 3.6，2026-10-29 实测确认）。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Maturity:
    maturity_code: str
    maturity_months: int
    label: str
    akshare_column: str  # bond_china_yield 宽表列名


MATURITIES: list[Maturity] = [
    Maturity("3M", 3, "3个月", "3月"),
    Maturity("6M", 6, "6个月", "6月"),
    Maturity("1Y", 12, "1年", "1年"),
    Maturity("3Y", 36, "3年", "3年"),
    Maturity("5Y", 60, "5年", "5年"),
    Maturity("7Y", 84, "7年", "7年"),
    Maturity("10Y", 120, "10年", "10年"),
    Maturity("30Y", 360, "30年", "30年"),
]

MATURITY_CODES = [m.maturity_code for m in MATURITIES]

_BY_CODE = {m.maturity_code: m for m in MATURITIES}
_BY_COLUMN = {m.akshare_column: m for m in MATURITIES}


def find_maturity(code: str) -> Maturity | None:
    return _BY_CODE.get(code)


def find_by_column(column: str) -> Maturity | None:
    return _BY_COLUMN.get(column)


def maturities() -> list[Maturity]:
    return list(MATURITIES)
