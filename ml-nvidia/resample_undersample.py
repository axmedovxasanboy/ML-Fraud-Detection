"""
ml/resample_undersample.py
==========================
Random majority (legit) UNDERSAMPLING — drop random negative rows until the
minority:majority ratio reaches `ratio` (1.0 = balanced 1:1).

Operates on the already one-hot-encoded TRAIN matrix (a DataFrame from
OneHotPrep). Pure row selection → NaN-preserving, so the LightGBM-native NaN
handling still works and this path is directly comparable to the cost-sensitive
`_real` models (same prep, only the imbalance treatment differs).

Trade-off: throws away the bulk of the majority class (here ~15.3M legit rows
at 1:1) → fast to train, but discards information; can raise variance and shift
calibration. The classic cheap baseline.

Interface (shared by all three resamplers):
    resample(X, y, ratio=1.0, seed=42) -> (X_res, y_res)
"""
from __future__ import annotations

import numpy as np

TAG = "_us"
NAME = "undersample"


def resample(X, y, ratio: float = 1.0, seed: int = 42):
    y = np.asarray(y)
    rng = np.random.default_rng(seed)
    pos = np.flatnonzero(y == 1)
    neg = np.flatnonzero(y == 0)
    # keep n_neg s.t. n_pos / n_neg = ratio  →  n_neg = n_pos / ratio
    n_neg_keep = min(len(neg), int(round(len(pos) / max(ratio, 1e-9))))
    keep = np.concatenate([pos, rng.choice(neg, size=n_neg_keep, replace=False)])
    rng.shuffle(keep)
    return X.iloc[keep], y[keep]
