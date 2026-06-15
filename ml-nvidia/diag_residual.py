"""
ml/diag_residual.py
===================
After make_realistic, the LightGBM models still hit ~0.99 PR-AUC while the
linear models sit at ~0.73 — so there is residual NONLINEAR signal that still
near-separates fraud. This read-only diagnostic finds it, two ways:

  1. LightGBM gain importance (aggregated back to RAW features) for the
     hard + full realistic models — what the tree actually leans on.
  2. Univariate separation: the ROC-AUC of each feature ALONE on the val
     split (numeric used directly; categorical target-rate encoded in-sample
     as an upper bound). A single feature near 1.0 is a residual giveaway.

Plus fraud-vs-legit p50/p90 for the strongest numeric suspects, to show HOW to
dilute them. No writes; opens the DB read-only.

RUN:  python diag_residual.py
"""
from __future__ import annotations
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import duckdb
from sklearn.metrics import roc_auc_score

ROOT     = Path(__file__).resolve().parent.parent
DB_PATH  = ROOT / "ml" / "data" / "eda.duckdb"
MODELS   = ROOT / "ml" / "models"
MANIFEST = json.loads((ROOT / "ml" / "data" / "feature_manifest_real.json").read_text())

FEAT  = MANIFEST["table"]            # tx_features_real
LABEL = MANIFEST["label"]            # is_fraud
FULL  = MANIFEST["full_features"]
HARD  = set(MANIFEST["hard_features"])
CAT   = set(MANIFEST["categorical_features"])
pd.set_option("display.width", 140)


def to_raw(name: str, feats: list[str]) -> str:
    """Map an encoded column (numeric==raw, categorical=='raw_level') to its raw feature."""
    if name in feats:
        return name
    cands = [f for f in feats if name.startswith(f + "_")]
    return max(cands, key=len) if cands else name


# ── 1. LightGBM gain, aggregated to raw features ─────────────────────────────
print("=" * 72)
print("TOP LIGHTGBM GAIN (aggregated to raw features, % of total)")
for tag in ["lgbm_hard_real", "lgbm_full_real"]:
    art   = joblib.load(MODELS / f"{tag}.joblib")
    bst   = art["model"]
    names = bst.feature_name()
    gains = bst.feature_importance(importance_type="gain")
    raw   = pd.Series(gains, index=[to_raw(n, FULL) for n in names])
    agg   = raw.groupby(level=0).sum().sort_values(ascending=False)
    agg   = agg / agg.sum() * 100.0
    print(f"\n-- {tag}  (best_iter={art.get('best_iteration')}) --")
    print(agg.head(15).to_string(float_format=lambda v: f"{v:5.1f}%"))


# ── 2. Univariate separation on val ──────────────────────────────────────────
print("\n" + "=" * 72)
print(f"UNIVARIATE ROC-AUC ON VAL  ({FEAT}, single feature alone)")
con  = duckdb.connect(str(DB_PATH), read_only=True)
cols = ", ".join(sorted(set(FULL) | {LABEL}))
df   = con.execute(f"SELECT {cols} FROM {FEAT} WHERE split='val'").df()
y    = df[LABEL].astype(int).values
base = y.mean()

rows = []
for f in FULL:
    x = df[f]
    if f in CAT:
        score = df.groupby(f, observed=True)[LABEL].transform("mean").fillna(base).values
    else:
        col   = pd.to_numeric(x, errors="coerce")
        score = col.fillna(col.median()).values
    auc = roc_auc_score(y, score)
    rows.append((f, "HARD" if f in HARD else "full",
                 max(auc, 1 - auc), float(np.asarray(df[f].notna()).mean())))

res = (pd.DataFrame(rows, columns=["feature", "contract", "univ_auc", "coverage"])
         .sort_values("univ_auc", ascending=False))
print(res.to_string(index=False, float_format=lambda v: f"{v:.4f}"))


# ── 3. Fraud vs legit quantiles for the strongest numeric suspects ───────────
print("\n" + "=" * 72)
print("FRAUD vs LEGIT QUANTILES (top numeric separators — shows how to dilute)")
top_num = [f for f in res["feature"] if f not in CAT][:8]
rows3 = []
for f in top_num:
    col = pd.to_numeric(df[f], errors="coerce")
    g0, g1 = col[y == 0], col[y == 1]
    rows3.append((f, g0.quantile(.5), g0.quantile(.9), g1.quantile(.5), g1.quantile(.9)))
q = pd.DataFrame(rows3, columns=["feature", "legit_p50", "legit_p90", "fraud_p50", "fraud_p90"])
print(q.to_string(index=False, float_format=lambda v: f"{v:,.2f}"))
con.close()
print("\nDONE. Residual giveaways = features that are BOTH high-gain AND high univ_auc.")
