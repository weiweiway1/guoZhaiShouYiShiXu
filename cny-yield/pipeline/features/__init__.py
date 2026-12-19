"""M3 特征工程（FR-3.1~3.3）。

- builder：从曲线宽表构建 (样本, L, 日特征) 序列特征 + 期限索引 + 多 horizon 目标
- scaler：walk-forward 折内标准化（只用训练段统计量，FR-3.2 防泄漏）
- registry：特征集版本管理（FR-3.3）
"""

from .builder import build_daily_features, build_feature_windows
from .registry import FEATURE_VERSION, FEATURE_SETS

__all__ = ["build_feature_windows", "build_daily_features", "FEATURE_VERSION", "FEATURE_SETS"]
