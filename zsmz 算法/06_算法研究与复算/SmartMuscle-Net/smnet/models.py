"""Causal segmentation baselines and the quality-aware cross-modal fusion model.

The MS-TCN/MS-TCN++-inspired model here is a course reimplementation, not the
official code.  Convolutions are made causal with left-only padding so every
output at a 100 ms bin depends on that bin and earlier bins only.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import torch
from torch import nn
import torch.nn.functional as F


def _pad_left(x: torch.Tensor, dilation: int, kernel: int = 3) -> torch.Tensor:
    return F.pad(x, ((kernel - 1) * dilation, 0))


class TinyCausalTCN(nn.Module):
    """Continuity baseline: the four-layer, 16-channel TCN used in the 3.2 app."""

    def __init__(self, in_dim: int, num_classes: int = 3, channels: int = 16):
        super().__init__()
        self.blocks = nn.ModuleList(
            [
                nn.Conv1d(in_dim if i == 0 else channels, channels, 3, dilation=2**i)
                for i in range(4)
            ]
        )
        self.head = nn.Conv1d(channels, num_classes, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: [B, T, F] -> internal [B, F, T]
        h = x.transpose(1, 2)
        for i, block in enumerate(self.blocks):
            h = F.relu(block(_pad_left(h, 2**i)))
        return self.head(h)


class CausalResidualBlock(nn.Module):
    def __init__(self, channels: int, dilation: int, dropout: float = 0.2):
        super().__init__()
        self.dilation = dilation
        self.conv1 = nn.Conv1d(channels, channels, 3, dilation=dilation)
        self.conv2 = nn.Conv1d(channels, channels, 3, dilation=dilation)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = self.drop(F.relu(self.conv1(_pad_left(x, self.dilation))))
        y = self.drop(self.conv2(_pad_left(y, self.dilation)))
        return F.relu(y + x)


class ResidualTCN(nn.Module):
    """Single-stage causal dilated TCN with residual blocks."""

    def __init__(
        self,
        in_dim: int,
        num_classes: int = 3,
        channels: int = 48,
        n_layers: int = 6,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.in_proj = nn.Conv1d(in_dim, channels, 1)
        self.blocks = nn.ModuleList(
            [
                CausalResidualBlock(channels, 2**i, dropout)
                for i in range(n_layers)
            ]
        )
        self.head = nn.Conv1d(channels, num_classes, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.in_proj(x.transpose(1, 2))
        for block in self.blocks:
            h = block(h)
        return self.head(h)


class DualDilatedResidualBlock(nn.Module):
    """Two causal dilated branches (increasing and decreasing dilation)."""

    def __init__(self, channels: int, layer: int, n_layers: int, dropout: float = 0.2):
        super().__init__()
        self.da = 2**layer
        self.db = 2 ** (n_layers - 1 - layer)
        self.conv_a = nn.Conv1d(channels, channels, 3, dilation=self.da)
        self.conv_b = nn.Conv1d(channels, channels, 3, dilation=self.db)
        self.fuse = nn.Conv1d(2 * channels, channels, 1)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        a = F.relu(self.conv_a(_pad_left(x, self.da)))
        b = F.relu(self.conv_b(_pad_left(x, self.db)))
        y = self.drop(self.fuse(torch.cat([a, b], dim=1)))
        return F.relu(y + x)


class _Stage(nn.Module):
    def __init__(
        self,
        in_dim: int,
        channels: int,
        n_layers: int,
        num_classes: int,
        dropout: float,
        dual: bool,
    ):
        super().__init__()
        self.in_proj = nn.Conv1d(in_dim, channels, 1)
        if dual:
            self.blocks = nn.ModuleList(
                [
                    DualDilatedResidualBlock(channels, i, n_layers, dropout)
                    for i in range(n_layers)
                ]
            )
        else:
            self.blocks = nn.ModuleList(
                [
                    CausalResidualBlock(channels, 2**i, dropout)
                    for i in range(n_layers)
                ]
            )
        self.head = nn.Conv1d(channels, num_classes, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.in_proj(x)
        for block in self.blocks:
            h = block(h)
        return self.head(h)


class CausalMSTCNPlusPlus(nn.Module):
    """Multi-stage causal dilated TCN with deep supervision.

    Stage 1 uses increasing dilations; later stages take raw features plus the
    previous stage's probabilities and use dual-dilation residual blocks.
    This is a compact causal adaptation inspired by MS-TCN / MS-TCN++; it is not
    the authors' original architecture or a claim of an exact reproduction.
    """

    def __init__(
        self,
        in_dim: int,
        num_classes: int = 3,
        channels: int = 48,
        n_layers: int = 6,
        n_stages: int = 3,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.num_classes = num_classes
        self.n_stages = n_stages
        self.stage1 = _Stage(
            in_dim, channels, n_layers, num_classes, dropout, dual=False
        )
        self.stages = nn.ModuleList(
            [
                _Stage(
                    in_dim + num_classes,
                    channels,
                    n_layers,
                    num_classes,
                    dropout,
                    dual=True,
                )
                for _ in range(n_stages - 1)
            ]
        )

    def forward(self, x: torch.Tensor, return_all: bool = False):
        raw = x.transpose(1, 2)
        logits = self.stage1(raw)
        all_logits = [logits]
        for stage in self.stages:
            inp = torch.cat([raw, torch.softmax(logits, dim=1)], dim=1)
            logits = stage(inp)
            all_logits.append(logits)
        if return_all:
            return all_logits
        return logits


class ModalityEncoder(nn.Module):
    def __init__(
        self, in_dim: int, channels: int = 48, n_layers: int = 4, dropout: float = 0.15
    ):
        super().__init__()
        self.in_proj = nn.Conv1d(in_dim, channels, 1)
        self.blocks = nn.ModuleList(
            [
                CausalResidualBlock(channels, 2**i, dropout)
                for i in range(n_layers)
            ]
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.in_proj(x.transpose(1, 2))
        for block in self.blocks:
            h = block(h)
        return h.transpose(1, 2)  # [B, T, C]


class QualityHead(nn.Module):
    """Predicts a per-bin reliability weight from standardized features + availability."""

    def __init__(self, feat_dim: int, hidden: int = 16):
        super().__init__()
        # standardized features, mean |z|, RMS first difference, availability
        self.net = nn.Sequential(
            nn.Linear(feat_dim + 3, hidden),
            nn.ReLU(),
            nn.Linear(hidden, 1),
        )

    def forward(self, x: torch.Tensor, avail: torch.Tensor) -> torch.Tensor:
        # x [B,T,F], avail [B,T]
        xc = x.clamp(-8, 8)
        abs_mean = x.abs().mean(dim=-1, keepdim=True).clamp(max=10)
        diff = torch.zeros_like(abs_mean)
        if x.shape[1] > 1:
            diff[:, 1:, 0] = (x[:, 1:] - x[:, :-1]).pow(2).mean(-1).sqrt().clamp(max=10)
        inp = torch.cat([xc, abs_mean, diff, avail.unsqueeze(-1)], dim=-1)
        logits = self.net(inp).squeeze(-1)
        return avail * torch.sigmoid(logits)


class CrossModalAttention(nn.Module):
    """Multi-head attention across the three modality tokens at each time bin."""

    def __init__(self, channels: int, heads: int = 4, dropout: float = 0.1):
        super().__init__()
        assert channels % heads == 0
        self.channels = channels
        self.heads = heads
        self.head_dim = channels // heads
        self.norm = nn.LayerNorm(channels)
        self.q_proj = nn.Linear(channels, channels)
        self.k_proj = nn.Linear(channels, channels)
        self.v_proj = nn.Linear(channels, channels)
        self.out_proj = nn.Linear(channels, channels)
        self.type_bias = nn.Parameter(torch.zeros(3, 3))
        self.drop = nn.Dropout(dropout)

    def forward(self, h: torch.Tensor, q: torch.Tensor):
        # h [B,T,M,C], q [B,T,M]
        B, T, M, C = h.shape
        z = self.norm(h)
        Q = self.q_proj(z).view(B, T, M, self.heads, self.head_dim)
        K = self.k_proj(z).view(B, T, M, self.heads, self.head_dim)
        V = self.v_proj(z).view(B, T, M, self.heads, self.head_dim)
        scores = torch.einsum("btmhd,btnhd->btmhn", Q, K) / math.sqrt(self.head_dim)
        scores = scores + self.type_bias[None, None, :, None, :]
        # Reliability of the source modality controls how much it can be read.
        scores = scores + torch.log(q.clamp_min(1e-4))[:, :, None, None, :]
        attn = torch.softmax(scores, dim=-1)
        attn = self.drop(attn)
        ctx = torch.einsum("btmhn,btnhd->btmhd", attn, V).reshape(B, T, M, C)
        return h + self.out_proj(ctx), attn


class QualityAwareCrossModalNet(nn.Module):
    """Three causal encoders + quality-gated cross-modal attention + causal head."""

    def __init__(
        self,
        in_dims: List[int],
        num_classes: int = 3,
        channels: int = 48,
        encoder_layers: int = 4,
        attention_layers: int = 2,
        heads: int = 4,
        dropout: float = 0.15,
        use_quality: bool = True,
    ):
        super().__init__()
        self.use_quality = use_quality
        self.encoders = nn.ModuleList(
            [
                ModalityEncoder(d, channels, encoder_layers, dropout)
                for d in in_dims
            ]
        )
        self.quality_heads = nn.ModuleList(
            [QualityHead(d) for d in in_dims] if use_quality else []
        )
        self.attn_layers = nn.ModuleList(
            [
                CrossModalAttention(channels, heads, dropout=0.1)
                for _ in range(attention_layers)
            ]
        )
        self.fuse = nn.Linear(channels * (len(in_dims) + 1), channels)
        self.drop = nn.Dropout(dropout)
        self.temporal = nn.ModuleList(
            [CausalResidualBlock(channels, d, dropout) for d in (1, 2, 4, 8)]
        )
        self.head = nn.Conv1d(channels, num_classes, 1)

    def forward(
        self,
        xs: Dict[str, torch.Tensor],
        avail: torch.Tensor,
        return_aux: bool = False,
    ):
        # xs[m]: [B,T,F_m], avail: [B,3]
        hs = []
        qs = []
        for j, (name, encoder) in enumerate(
            zip(("emg", "imu", "flex"), self.encoders)
        ):
            x = xs[name]
            h = encoder(x)  # [B,T,C]
            a = avail[:, j].unsqueeze(1).expand(-1, x.shape[1])
            if self.use_quality:
                q = self.quality_heads[j](x, a)
            else:
                q = a
            hs.append(h * q.unsqueeze(-1))
            qs.append(q)
        hstack = torch.stack(hs, dim=2)  # [B,T,M,C]
        qstack = torch.stack(qs, dim=2)
        attns = []
        for layer in self.attn_layers:
            hstack, attn = layer(hstack, qstack)
            attns.append(attn)
        ctx = hstack.mean(dim=2)  # average over query modalities
        flat = hstack.reshape(hstack.shape[0], hstack.shape[1], -1)
        fused = self.drop(F.relu(self.fuse(torch.cat([ctx, flat], dim=-1))))
        fused = fused.transpose(1, 2)
        for block in self.temporal:
            fused = block(fused)
        logits = self.head(fused)
        if return_aux:
            return {
                "logits": logits,
                "quality": qstack,
                "attention": attns,
            }
        return logits


def count_parameters(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
