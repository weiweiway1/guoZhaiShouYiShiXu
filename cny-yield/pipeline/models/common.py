"""深度模型训练协议（概要设计 3.1 models/common.py）。

- 分位数头（概要设计遗留问题 1 的既定方案）：输出 3 个 horizon × {5%, 50%, 95%} 分位，
  pinball 损失训练；点预测 = 中位数，90% 区间 = [q05, q95]，区间覆盖率可检验
- pooled 跨期限训练：期限 embedding（8 期限，嵌入维度 emb_dim）作为输入
- 早停：walk-forward 每折在验证段上早停（FR-4.6 固定种子）
- 工件规范（概要设计 3.2）：{model.pt + config.json + metrics_summary.json + scaler_stats.npz}
"""

import copy
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from ..ingestion.symbols import MATURITY_CODES

logger = logging.getLogger("pipeline.models")

QUANTILES = (0.05, 0.5, 0.95)
HORIZONS = (1, 5, 10)
INPUT_DIM = 20          # 特征集 v1：8 YTM + 8 chg_bp + slope/curvature/2 利差
NUM_MATURITIES = 8
SEED = 42


@dataclass
class DLConfig:
    """模型超参与结构参数（工件 config.json 的内容）。"""

    model_id: str
    model_type: str                      # LSTM/CNN_LSTM/LSTM_ATTN/TRANSFORMER
    window_l: int = 60
    horizons: list = field(default_factory=lambda: list(HORIZONS))
    quantiles: list = field(default_factory=lambda: list(QUANTILES))
    input_dim: int = INPUT_DIM
    emb_dim: int = 8
    hidden: int = 64
    num_layers: int = 1                  # LSTM 层数 / Transformer 层数
    d_model: int = 64                    # Transformer
    nhead: int = 4
    feature_version: str = "v1"
    train_window: str = ""
    as_of: str = ""


def build_model(cfg: DLConfig):
    """按类型构造模型（训练与推理共用，保证结构一致）。结构定义见同目录四个模型文件。"""
    from .cnn_lstm import CNNLSTMModel
    from .lstm import LSTMModel
    from .lstm_attn import LSTMAttentionModel
    from .transformer import TransformerModel

    n_h, n_q = len(cfg.horizons), len(cfg.quantiles)
    common = dict(
        input_dim=cfg.input_dim, emb_dim=cfg.emb_dim,
        num_maturities=NUM_MATURITIES, out_horizons=n_h, out_quantiles=n_q,
    )
    if cfg.model_type == "LSTM":
        return LSTMModel(hidden=cfg.hidden, num_layers=cfg.num_layers, **common)
    if cfg.model_type == "CNN_LSTM":
        return CNNLSTMModel(hidden=cfg.hidden, **common)
    if cfg.model_type == "LSTM_ATTN":
        return LSTMAttentionModel(hidden=cfg.hidden, **common)
    if cfg.model_type == "TRANSFORMER":
        return TransformerModel(
            d_model=cfg.d_model, nhead=cfg.nhead, num_layers=cfg.num_layers,
            window_l=cfg.window_l, **common,
        )
    raise ValueError(f"未知模型类型: {cfg.model_type}")


# ---- 训练 ----

def pinball_loss(pred, y, quantiles=QUANTILES):
    """pred: (B, H, Q)；y: (B, H)。返回标量（pinball / 分位数损失）。"""
    import torch

    e = y.unsqueeze(-1) - pred                          # (B, H, Q)
    loss = 0.0
    for i, q in enumerate(quantiles):
        loss = loss + torch.maximum(q * e[..., i], (q - 1) * e[..., i]).mean()
    return loss / len(quantiles)


def train_dl_model(
    model,
    Xtr, ytr, mtr,
    Xva, yva, mva,
    *,
    epochs: int = 80,
    batch_size: int = 1024,
    lr: float = 1e-3,
    patience: int = 6,
    seed: int = SEED,
    device: str = "cpu",
    verbose: bool = True,
) -> dict:
    """早停训练（验证段 pinball 损失）。返回 history。"""
    import torch

    torch.manual_seed(seed)
    np.random.seed(seed)
    model = model.to(device)
    Xtr_t, ytr_t, mtr_t = (
        torch.as_tensor(Xtr, dtype=torch.float32, device=device),
        torch.as_tensor(ytr, dtype=torch.float32, device=device),
        torch.as_tensor(mtr, dtype=torch.long, device=device),
    )
    Xva_t, yva_t, mva_t = (
        torch.as_tensor(Xva, dtype=torch.float32, device=device),
        torch.as_tensor(yva, dtype=torch.float32, device=device),
        torch.as_tensor(mva, dtype=torch.long, device=device),
    )
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    n = len(Xtr_t)
    best_val, best_state, bad = float("inf"), None, 0
    history = []
    for epoch in range(epochs):
        model.train()
        perm = torch.randperm(n, device=device)
        for i in range(0, n, batch_size):
            idx = perm[i : i + batch_size]
            opt.zero_grad()
            loss = pinball_loss(model(Xtr_t[idx], mtr_t[idx]), ytr_t[idx])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
        model.eval()
        with torch.no_grad():
            val = float(pinball_loss(model(Xva_t, mva_t), yva_t))
        history.append({"epoch": epoch + 1, "train": float(loss), "val": val})
        if val < best_val - 1e-6:
            best_val, bad = val, 0
            best_state = copy.deepcopy(model.state_dict())
        else:
            bad += 1
            if bad >= patience:
                break
        if verbose and (epoch + 1) % 10 == 0:
            logger.info("  epoch %d: train=%.5f val=%.5f (best=%.5f)", epoch + 1, float(loss), val, best_val)
    if best_state is not None:
        model.load_state_dict(best_state)
    return {"best_val": best_val, "epochs_run": len(history), "history": history}


def predict_quantiles(model, X, mat_idx, device: str = "cpu") -> np.ndarray:
    """返回 (n, H, Q) 分位预测。"""
    import torch

    model.eval()
    with torch.no_grad():
        out = model(
            torch.as_tensor(X, dtype=torch.float32, device=device),
            torch.as_tensor(mat_idx, dtype=torch.long, device=device),
        )
    return out.cpu().numpy()


# ---- 工件 ----

def save_artifact(model, cfg: DLConfig, scaler, artifact_dir: str | Path) -> Path:
    """保存 {model.pt, config.json, scaler_stats.npz}（概要设计模型工件规范）。"""
    import torch

    d = Path(artifact_dir)
    d.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), d / "model.pt")
    (d / "config.json").write_text(
        json.dumps(asdict(cfg), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    np.savez(d / "scaler_stats.npz", mean=scaler.mean_, std=scaler.std_)
    logger.info("工件保存: %s", d)
    return d


def load_artifact(artifact_dir: str | Path):
    """加载工件：返回 (model, cfg, mean, std)。"""
    import torch

    d = Path(artifact_dir)
    cfg = DLConfig(**json.loads((d / "config.json").read_text(encoding="utf-8")))
    model = build_model(cfg)
    model.load_state_dict(torch.load(d / "model.pt", map_location="cpu"))
    model.eval()
    stats = np.load(d / "scaler_stats.npz")
    return model, cfg, stats["mean"], stats["std"]
