"""CNN-LSTM 对比变体（概要设计 2.5）：局部模式（短期跳跃）+ 长期依赖。

结构：[特征 ⊕ 期限嵌入] → Conv1d(k=3, 局部模式) → LSTM → 分位数头。
"""

import torch
from torch import nn


class CNNLSTMModel(nn.Module):
    def __init__(self, input_dim: int, emb_dim: int, num_maturities: int,
                 hidden: int, out_horizons: int, out_quantiles: int):
        super().__init__()
        self.emb = nn.Embedding(num_maturities, emb_dim)
        self.conv = nn.Conv1d(input_dim + emb_dim, hidden, kernel_size=3, padding=1)
        self.lstm = nn.LSTM(hidden, hidden, batch_first=True)
        self.head = nn.Linear(hidden, out_horizons * out_quantiles)
        self.out_shape = (out_horizons, out_quantiles)

    def forward(self, x, mat_idx):
        e = self.emb(mat_idx).unsqueeze(1).expand(-1, x.size(1), -1)
        z = torch.cat([x, e], dim=-1).transpose(1, 2)   # (B, C, T)
        z = torch.relu(self.conv(z)).transpose(1, 2)    # (B, T, C)
        h, _ = self.lstm(z)
        return self.head(h[:, -1]).view(-1, *self.out_shape)
