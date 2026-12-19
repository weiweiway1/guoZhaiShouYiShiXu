"""walk-forward 滚动验证协议（FR-4.3，禁止随机划分）。

分段：训练 train_years 年 → 验证 val_years 年 → 测试 test_years 年，
整块按 test_years 逐段向前滚动，共 n_folds 折（训练窗长度固定，滑动窗口式滚动）。

协议要点：
- 每折重新估计基线参数 / 重训模型（无跨折信息）
- 验证段供 DL 早停与超参选择（Should），经典基线只用训练段
- 预测起点 t 限定在测试段内且 t + h_max ≤ 数据末日（保证目标可观测）
"""

from dataclasses import dataclass

import pandas as pd


@dataclass
class Fold:
    fold_id: int
    train_start: pd.Timestamp
    train_end: pd.Timestamp      # 含
    val_start: pd.Timestamp
    val_end: pd.Timestamp        # 含
    test_start: pd.Timestamp
    test_end: pd.Timestamp       # 含


def generate_folds(
    dates,
    train_years: int = 8,
    val_years: int = 1,
    test_years: int = 1,
    n_folds: int = 4,
) -> list[Fold]:
    """按日历生成分段。dates 需升序（接受 DatetimeIndex 或可转换序列）；返回 n_folds 折。"""
    idx = pd.DatetimeIndex(pd.to_datetime(list(dates)))
    first, last = idx[0], idx[-1]
    folds: list[Fold] = []
    anchor = first
    for k in range(n_folds):
        train_start = anchor
        train_end = train_start + pd.DateOffset(years=train_years) - pd.Timedelta(days=1)
        val_start = train_end + pd.Timedelta(days=1)
        val_end = val_start + pd.DateOffset(years=val_years) - pd.Timedelta(days=1)
        test_start = val_end + pd.Timedelta(days=1)
        test_end = test_start + pd.DateOffset(years=test_years) - pd.Timedelta(days=1)
        if test_end > last:  # 最后一折裁剪到数据末日
            test_end = last
        if test_start > last:
            break  # 数据不足以再滚动
        folds.append(
            Fold(len(folds) + 1, train_start, train_end, val_start, val_end, test_start, test_end)
        )
        anchor = anchor + pd.DateOffset(years=test_years)  # 整块前滚
    if not folds:
        raise ValueError(f"数据不足以生成任何折（{first}~{last}, train={train_years}y）")
    return folds


def training_masks(origins, targets, fold: Fold):
    """训练及早停所用的全部标签必须在各自段末已经可见。测试仍按起点分折。"""
    train = (origins >= fold.train_start) & (targets <= fold.train_end)
    valid = (origins >= fold.val_start) & (targets <= fold.val_end)
    return train, valid


def final_masks(origins, targets):
    """按唯一交易日切分最后 8%，同一日所有期限必须保持在同一侧。"""
    days = origins.unique().sort_values()
    if len(days) < 2:
        raise ValueError("终模型所需的交易日不足")
    cutoff = days[int(len(days) * 0.92)]
    train, valid = targets < cutoff, origins >= cutoff
    if not train.any():
        raise ValueError("剔除跨段标签后无可用训练样本")
    return train, valid
