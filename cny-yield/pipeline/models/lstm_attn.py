"""LSTM-Attention 对比变体（概要设计 2.5）：对历史时刻赋予可解释权重。

结构：[特征 ⊕ 期限嵌入] → LSTM → 时间维加性注意力池化 → 分位数头。
注意力权重可可视化（哪些历史交易日对当前预测更重要），论文可解释性卖点。
"""

import torch
from torch import nn


class LSTMAttentionModel(nn.Module):
    def __init__(self, input_dim: int, emb_dim: int, num_maturities: int,
                 hidden: int, out_horizons: int, out_quantiles: int,
                 attn_dim: int = 32):
        super().__init__()
        self.emb = nn.Embedding(num_maturities, emb_dim)
        self.lstm = nn.LSTM(input_dim + emb_dim, hidden, batch_first=True)
        self.attn_w = nn.Linear(hidden, attn_dim)
        self.attn_v = nn.Linear(attn_dim, 1, bias=False)
        self.head = nn.Linear(hidden, out_horizons * out_quantiles)
        self.out_shape = (out_horizons, out_quantiles)

    def forward(self, x, mat_idx, return_attention: bool = False):
        e = self.emb(mat_idx).unsqueeze(1).expand(-1, x.size(1), -1)
        h, _ = self.lstm(torch.cat([x, e], dim=-1))     # (B, T, H)
        scores = self.attn_v(torch.tanh(self.attn_w(h)))  # (B, T, 1)
        weights = torch.softmax(scores, dim=1)
        context = (h * weights).sum(dim=1)
        out = self.head(context).view(-1, *self.out_shape)
        if return_attention:
            return out, weights.squeeze(-1)             # (B, T)
        return out
