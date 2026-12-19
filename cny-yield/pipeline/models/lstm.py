"""LSTM 主力模型（概要设计 2.5 / 3.1）：捕捉长依赖与非线性。

结构：[特征(20) ⊕ 期限嵌入(8)] → LSTM(hidden) → 末步隐状态 → 分位数头。
pooled 跨期限训练：8 期限共享参数，期限信息经 embedding 注入每个时间步。
"""

import torch
from torch import nn


class LSTMModel(nn.Module):
    def __init__(self, input_dim: int, emb_dim: int, num_maturities: int,
                 hidden: int, num_layers: int, out_horizons: int, out_quantiles: int):
        super().__init__()
        self.emb = nn.Embedding(num_maturities, emb_dim)
        self.lstm = nn.LSTM(input_dim + emb_dim, hidden, num_layers=num_layers, batch_first=True)
        self.head = nn.Linear(hidden, out_horizons * out_quantiles)
        self.out_shape = (out_horizons, out_quantiles)

    def forward(self, x, mat_idx):
        e = self.emb(mat_idx).unsqueeze(1).expand(-1, x.size(1), -1)
        h, _ = self.lstm(torch.cat([x, e], dim=-1))
        return self.head(h[:, -1]).view(-1, *self.out_shape)
