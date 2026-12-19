"""cny-yield pipeline：国债收益率曲线采集 / 质量校验 / 存储 / 特征 / 训练 / 评估。

M1 阶段交付：ingestion（数据源适配 + 质量校验）、storage（MySQL + Parquet）、
backfill（全量回补 / 增量更新）、jobs（FastAPI 管理端点）。

沿革：原 astock-vol（A股行业指数波动率）pipeline 改版，2026-10-29 题目变更。
"""

__version__ = "0.2.0"
