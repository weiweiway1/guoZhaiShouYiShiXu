"""经典基线（FR-4.1）：随机游走 / ARIMA / Diebold-Li。

统一协议（概要设计 3.2 的训练侧等价物）：
    fit(wide, train_end)      —— 用截至 train_end 的数据估计参数（walk-forward 折内）
    predict(wide, as_of, maturity, horizon) —— 只允许使用 as_of 及之前的数据（防泄漏硬约束）

所有基线均为"逐折重估"：walk-forward 每折重新 fit。
"""

from abc import ABC, abstractmethod
from datetime import date

import pandas as pd


class BaselineModel(ABC):
    model_id: str = "abstract"
    model_type: str = "ABSTRACT"

    @abstractmethod
    def fit(self, wide: pd.DataFrame, train_end: date) -> "BaselineModel":
        """在训练段（wide 中 trade_date <= train_end 的行）上估计参数。"""

    @abstractmethod
    def predict(self, wide: pd.DataFrame, as_of: date, maturity: str, horizon: int) -> float:
        """返回 ŷ(as_of + horizon 个交易日, maturity)（YTM %，水平值）。"""


from .arima import ARIMABaseline  # noqa: E402
from .diebold_li import DieboldLiBaseline  # noqa: E402
from .rw import RWBaseline  # noqa: E402

__all__ = ["BaselineModel", "RWBaseline", "ARIMABaseline", "DieboldLiBaseline"]
