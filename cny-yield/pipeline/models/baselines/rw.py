"""随机游走基线（最强朴素基线，需求 2.5）。

ŷ(t+h) = y(t)：高持续性（近单位根）下的市场基准，一切模型必须先与它对比。
无参数、无需拟合；答辩叙事锚点（"样本外打败 RW"是利率预测文献难题）。
"""

from datetime import date

import pandas as pd

from . import BaselineModel


class RWBaseline(BaselineModel):
    model_id = "rw_v1"
    model_type = "RW"

    def fit(self, wide: pd.DataFrame, train_end: date) -> "RWBaseline":
        return self  # 无参数

    def predict(self, wide: pd.DataFrame, as_of: date, maturity: str, horizon: int) -> float:
        s = wide.loc[:pd.Timestamp(as_of), maturity]
        if s.empty:
            raise ValueError(f"as_of={as_of} 早于数据起点")
        return float(s.iloc[-1])
