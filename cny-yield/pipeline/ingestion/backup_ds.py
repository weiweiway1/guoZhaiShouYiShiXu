"""中债官网备源适配器（FR-1.6 双源兜底）。

akshare（源为中债官网）不可用时切换。中债估值中心官网提供
收益率曲线数据页面与历史数据文件（chinabond.com.cn），需要单独适配
页面/文件格式。M1 阶段先实现接口占位，akshare 主源不可用时给出明确错误。
"""

from .base import CurvePoint, DataSource, DataSourceError


class ChinabondDataSource(DataSource):
    name = "chinabond"

    def fetch_curve(self, start, end) -> list[CurvePoint]:
        raise DataSourceError(
            "中债官网备源适配器待实现：请参照 chinabond.com.cn 中债收益率曲线历史数据页面 "
            "实现 fetch_curve（列结构与 akshare bond_china_yield 对齐后走同一校验/落库流程）"
        )
