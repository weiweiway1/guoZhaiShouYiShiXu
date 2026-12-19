"""评估协议与指标（M4 evaluation）。"""

from .dm import dm_matrix, dm_test
from .metrics import direction_hit, mae_bp, mape_pct, rmse_bp, summarize_predictions
from .walkforward import Fold, generate_folds

__all__ = [
    "Fold",
    "generate_folds",
    "rmse_bp",
    "mae_bp",
    "mape_pct",
    "direction_hit",
    "summarize_predictions",
    "dm_test",
    "dm_matrix",
]
