"""
ml/resample_smote.py
====================
SMOTE — Synthetic Minority Over-sampling. For each fraud row, interpolate
toward one of its k nearest fraud neighbours to synthesize NEW fraud rows
until minority:majority reaches `ratio` (1.0 = balanced 1:1).

Requires `imbalanced-learn`:   pip install imbalanced-learn

Two caveats specific to THIS data (both deliberately surfaced by the eval):
  • SMOTE cannot interpolate across NaN, so the SMOTE trainer uses
    OneHotPrepImpute (median-imputed numerics) instead of the NaN-native
    OneHotPrep. That is an inherent cost of SMOTE on structurally-null fraud
    features — not a bug.
  • It interpolates the one-hot dummy columns too, producing FRACTIONAL
    category memberships (e.g. region=0.6) and amount/geo blends that don't
    correspond to any real transaction. Trees tolerate the fractional inputs,
    but the synthetic rows are not coherent transactions (SMOTENC would treat
    categoricals natively — left out to keep "plain SMOTE" as asked).

Operates on the encoded TRAIN DataFrame; returns synthesized rows appended.

Interface:
    resample(X, y, ratio=1.0, seed=42) -> (X_res, y_res)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TAG = "_smote"
NAME = "SMOTE"


def resample(X, y, ratio: float = 1.0, seed: int = 42, k_neighbors: int = 5):
    try:
        from imblearn.over_sampling import SMOTE
    except ImportError:
        raise SystemExit(
            "SMOTE needs imbalanced-learn. Install it in the project venv:\n"
            "  /home/dilmurod/ml/.fraud_venv/bin/pip install imbalanced-learn")
    y = np.asarray(y)
    sm = SMOTE(sampling_strategy=ratio, random_state=seed, k_neighbors=k_neighbors)
    X_res, y_res = sm.fit_resample(X, y)
    # keep the encoded column names so LightGBM's train/predict feature check
    # stays consistent regardless of imblearn version (older returns ndarray).
    if not isinstance(X_res, pd.DataFrame):
        X_res = pd.DataFrame(X_res, columns=list(X.columns))
    return X_res, y_res
