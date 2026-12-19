"""Transformer-Encoder 上限探索（概要设计 2.5）：全局自注意力。

结构：[特征 ⊕ 期限嵌入] → 线性投影 d_model + 可学习位置编码 →
TransformerEncoder(L 层) → 时间维均值池化 → 分位数头。
参数量与样本量控制过拟合（FR 需求 5 R5）。
"""

import torch
from torch import nn


class TransformerModel(nn.Module):
    def __init__(self, input_dim: int, emb_dim: int, num_maturities: int,
                 d_model: int, nhead: int, num_layers: int, window_l: int,
                 out_horizons: int, out_quantiles: int):
        super().__init__()
        self.emb = nn.Embedding(num_maturities, emb_dim)
        self.proj = nn.Linear(input_dim + emb_dim, d_model)
        self.pos_emb = nn.Parameter(torch.randn(1, window_l, d_model) * 0.02)
        layer = nn.TransformerEncoderLayer(
            d_model, nhead, dim_feedforward=d_model * 2, batch_first=True, dropout=0.1,
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=num_layers)
        self.head = nn.Linear(d_model, out_horizons * out_quantiles)
        self.out_shape = (out_horizons, out_quantiles)

    def forward(self, x, mat_idx):
        e = self.emb(mat_idx).unsqueeze(1).expand(-1, x.size(1), -1)
        z = self.proj(torch.cat([x, e], dim=-1)) + self.pos_emb[:, : x.size(1)]
        z = self.encoder(z)
        return self.head(z.mean(dim=1)).view(-1, *self.out_shape)
