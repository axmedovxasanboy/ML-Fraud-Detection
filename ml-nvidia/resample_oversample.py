"""
ml/resample_oversample.py
=========================
Random minority (fraud) OVERSAMPLING — duplicate random fraud rows (with
replacement) until minority:majority reaches `ratio` (1.0 = balanced 1:1).

Operates on the one-hot-encoded TRAIN matrix (DataFrame from OneHotPrep). Pure
row selection → NaN-preserving (LightGBM-native), directly comparable to the
cost-sensitive `_real` models.

Trade-off: keeps all majority rows and replicates minority ones, so at 1:1 the
TRAIN set ~doubles (here ~31.7M rows) → slower, more memory. Exact duplicates
(no synthesis) give trees nothing new and can encourage overfitting to the
repeated fraud rows; effect is often similar to scale_pos_weight.

Interface:
    resample(X, y, ratio=1.0, seed=42) -> (X_res, y_res)
"""
from __future__ import annotations

import numpy as np

TAG = "_os"
NAME = "oversample"


def resample(X, y, ratio: float = 1.0, seed: int = 42):
    y = np.asarray(y)
    rng = np.random.default_rng(seed)
    pos = np.flatnonzero(y == 1)
    neg = np.flatnonzero(y == 0)
    # raise minority to n_pos s.t. n_pos / n_neg = ratio  →  n_pos = ratio * n_neg
    n_pos_target = int(round(ratio * len(neg)))
    replace = n_pos_target > len(pos)
    sel_pos = rng.choice(pos, size=n_pos_target, replace=replace)
    idx = np.concatenate([neg, sel_pos])
    rng.shuffle(idx)
    return X.iloc[idx], y[idx]
