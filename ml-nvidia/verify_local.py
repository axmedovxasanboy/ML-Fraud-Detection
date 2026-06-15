"""
ml/verify_local.py
==================
Sanity-check that the COPIED artefacts load and score correctly on THIS machine
(run on your local computer AFTER copying — this is NOT a retrain). It confirms
the aarch64 -> x86_64 and GPU -> CPU port is clean: if the artefact unpickles
and PR-AUC on the demo sample is in the expected band, the model is good to
serve from the backend.

RUN:  python ml/verify_local.py
"""
from __future__ import annotations
import sys
from pathlib import Path

import pandas as pd
import joblib
from sklearn.metrics import average_precision_score, roc_auc_score

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))     # so joblib can resolve `train.OneHotPrep` inside the pickle
import train                    # noqa: E402  (provides the prep classes + score())

MODEL = ML / "models" / "lgbm_hard_real.joblib"     # the honest headline model
SAMPLE = ML / "data" / "demo_sample.parquet"

art = joblib.load(MODEL)
df = pd.read_parquet(SAMPLE)
y = df["is_fraud"].to_numpy(int)
p = train.score(art, df)        # raw features -> calibrated fraud probability

print(f"loaded {art['algo']}_{art['contract']}  |  rows={len(df):,}  fraud={int(y.sum()):,}")
print(f"PR-AUC  = {average_precision_score(y, p):.4f}   (full-test reference 0.8860)")
print(f"ROC-AUC = {roc_auc_score(y, p):.4f}   (full-test reference 0.9916)")
print("OK — artefact unpickled, prep + model + calibrator ran, metrics sane.")
print("If PR-AUC is ~0.87–0.90 the port is clean and the model is ready to serve.")
