"""Shared parts of train.py and evaluate.py: decompression, the validation devices, metrics."""
import math
import os
import sys

import numpy as np
import torch

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
# The validation halves are defined once, in base.py (no torch), for every step.
from base import VAL_SHARE, bootstrap, is_val, pe_auc, threshold_at, val_half  # noqa: E402,F401

SIDE = 64  # blocks per window side (512 pixels)


def dct_matrix():
    d = np.zeros((8, 8), dtype=np.float64)
    for k in range(8):
        for n in range(8):
            scale = math.sqrt(1 / 8) if k == 0 else math.sqrt(2 / 8)
            d[k, n] = scale * math.cos(math.pi * (2 * n + 1) * k / 16)
    return torch.tensor(d, dtype=torch.float32)


def decompress(coef, qt, d):
    """(B, R, C, 8, 8) coefficients and (B, 8, 8) tables -> (B, 1, 8R, 8C) pixels minus 128, without
    rounding or clipping, so that a +-1 change of one coefficient stays visible."""
    x = coef.float() * qt.float()[:, None, None]
    p = torch.einsum("uy,bijuv,vx->bijyx", d, x, d)
    b, r, c = p.shape[:3]
    return p.permute(0, 1, 3, 2, 4).reshape(b, 1, r * 8, c * 8)


def block_map(p, scale=1.0):
    """(B, R, C, 8, 8) change probabilities -> (B, 1, 8R, 8C), each block's sum over its pixels."""
    s = p.float().sum(dim=(3, 4)) * scale
    return s.repeat_interleave(8, dim=1).repeat_interleave(8, dim=2)[:, None]


