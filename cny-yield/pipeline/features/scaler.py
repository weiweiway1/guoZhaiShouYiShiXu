"""折内标准化（FR-3.2 防泄漏）：统计量只来自 walk-forward 的训练段。

对 X (n, L, F) 按日特征维（F）计算均值/方差（跨样本与时间步合并），
fit 在训练段、transform 应用到该折的验证/测试段——严禁全样本统计。
"""

import numpy as np


class FoldScaler:
    """按特征维 z-score 标准化（训练段拟合）。"""

    def __init__(self, eps: float = 1e-8):
        self.eps = eps
        self.mean_: np.ndarray | None = None
        self.std_: np.ndarray | None = None

    def fit(self, X_train: np.ndarray) -> "FoldScaler":
        """X_train: (n, L, F)。跨 (样本×时间步) 计算每特征维统计量。"""
        flat = X_train.reshape(-1, X_train.shape[-1])
        self.mean_ = flat.mean(axis=0)
        self.std_ = flat.std(axis=0)
        self.std_[self.std_ < self.eps] = 1.0  # 常数列（如期限无关的冷启动列）不缩放
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        if self.mean_ is None:
            raise RuntimeError("scaler 未 fit")
        return ((X - self.mean_) / self.std_).astype(np.float32)

    def fit_transform(self, X_train: np.ndarray) -> np.ndarray:
        return self.fit(X_train).transform(X_train)

    def stats(self) -> dict:
        """供 scaler_stats_version 溯源（哈希后存 artifact）。"""
        import hashlib

        payload = np.concatenate([self.mean_, self.std_]).astype(np.float64)
        return {
            "n_features": int(len(self.mean_)),
            "stats_md5": hashlib.md5(payload.tobytes()).hexdigest(),
        }
