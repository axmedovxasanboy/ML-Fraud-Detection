"""
ml/train.py
===========
Train the FULL and HARD fraud models from `tx_features` (built by
ml/prepare_features.py) per HANDOFF.md §8.4 / §9 step 2.

  • Algorithms:  LightGBM (primary) + LogisticRegression (simple baseline).
  • Contracts:   FULL (all features incl. giveaways) and HARD (giveaways
                 excluded) — column lists come from ml/data/feature_manifest.json.
  • Imbalance:   scale_pos_weight = neg/pos (≈27) by default; optional negative
                 undersampling via --neg-frac for the empirical comparison (§8.4).
  • Tuning:      early stopping on the val month's PR-AUC (average precision).
  • Calibration: isotonic regression fit on val raw scores — saved with the
                 model; evaluate.py thresholds CALIBRATED probabilities.
  • Output:      ml/models/{algo}_{contract}.joblib
                 ml/models/train_report.json (val metrics, params, timings)

Encoding (ratified §7.4): one-hot for the low-card categoricals, categories
frozen on TRAIN (unseen values at scoring time -> all-zero dummies). Numeric
NaNs are kept for LightGBM (native handling) and median-imputed inside the
LR pipeline only.

RUN (full data):   python ml/train.py
Smoke test:        python ml/train.py --quick 300000
Subset:            python ml/train.py --contracts hard --algos lgbm
"""

# %% ── 0. Config & CLI ─────────────────────────────────────────────────────
from __future__ import annotations
import argparse
import gc
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT      = Path(__file__).resolve().parent.parent
DATA_DIR  = ROOT / "ml" / "data"
DB_PATH   = DATA_DIR / "eda.duckdb"
MANIFEST  = DATA_DIR / "feature_manifest.json"
MODEL_DIR = ROOT / "ml" / "models"
NUM_DTYPE = np.float32

def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Train FULL/HARD fraud models.")
    p.add_argument("--contracts", nargs="+", default=["full", "hard"],
                   choices=["full", "hard"])
    p.add_argument("--algos", nargs="+", default=["lgbm", "lr"],
                   choices=["lgbm", "lr", "xgb", "catboost"])
    p.add_argument("--quick", type=int, default=0, metavar="N",
                   help="smoke test: reservoir-sample N rows per split")
    p.add_argument("--neg-frac", type=float, default=1.0,
                   help="undersample TRAIN negatives to this fraction (§8.4 comparison)")
    p.add_argument("--spw", default="auto",
                   help="scale_pos_weight: 'auto' (neg/pos of the rows trained on) or a "
                        "float; pass 1 with --neg-frac for a pure undersampling arm")
    p.add_argument("--manifest", default="feature_manifest.json",
                   help="manifest filename in ml/data/ (use feature_manifest_real.json "
                        "for the realistic dataset)")
    p.add_argument("--tag", default="",
                   help="suffix for artifact/report filenames, e.g. _real")
    p.add_argument("--device", default="cpu", choices=["cpu", "gpu"],
                   help="gpu => xgb device='cuda', catboost task_type='GPU' "
                        "(DGX Spark GB10); lgbm/lr always run on CPU")
    p.add_argument("--seed", type=int, default=42)
    return p.parse_args(argv)


# %% ── 1. Data loading ──────────────────────────────────────────────────────
def load_split(con, table: str, split: str, columns: list[str], quick: int) -> pd.DataFrame:
    cols = ", ".join(f'"{c}"' for c in columns)
    q = f"SELECT {cols} FROM {table} WHERE split = '{split}'"
    if quick:
        # USING SAMPLE on the base table is applied BEFORE the WHERE filter —
        # sample the filtered subquery instead.
        q = f"SELECT * FROM ({q}) USING SAMPLE reservoir({quick} ROWS) REPEATABLE (42)"
    return con.execute(q).df()


# %% ── 2. Preprocessing (shared by both algos, fit on TRAIN only) ───────────
class OneHotPrep:
    """Freeze one-hot categories on TRAIN; emit a float32 matrix.
    Numeric NaNs pass through (LightGBM-native; LR imputes downstream)."""

    def __init__(self, numeric: list[str], categorical: list[str]):
        self.numeric = list(numeric)
        self.categorical = list(categorical)
        self.categories_: dict[str, list] = {}
        self.feature_names_: list[str] | None = None

    def fit_transform(self, df: pd.DataFrame) -> pd.DataFrame:
        for c in self.categorical:
            vals = df[c].fillna("missing").astype(str)
            self.categories_[c] = sorted(vals.unique().tolist())
        X = self.transform(df)
        self.feature_names_ = list(X.columns)
        return X

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        parts = [df[self.numeric].astype(NUM_DTYPE)]
        for c in self.categorical:
            vals = df[c].fillna("missing").astype(str)
            # unseen values -> NaN -> all-zero dummies (pandas 3 deprecates
            # constructing a Categorical with out-of-category values)
            vals = vals.where(vals.isin(self.categories_[c]))
            cat = pd.Categorical(vals, categories=self.categories_[c])
            d = pd.get_dummies(cat, prefix=c, dtype=NUM_DTYPE)
            # get_dummies(Categorical) returns a fresh RangeIndex; re-anchor to
            # the caller's index or concat misaligns on filtered/shuffled frames
            d.index = df.index
            parts.append(d)
        out = pd.concat(parts, axis=1)
        assert len(out) == len(df), "row count drifted in transform (index misalignment)"
        if self.feature_names_ is not None:
            assert list(out.columns) == self.feature_names_, \
                "feature columns drifted between fit and transform"
        return out


class OneHotPrepImpute(OneHotPrep):
    """OneHotPrep that median-imputes numeric NaN. SMOTE can't interpolate
    across NaN, so the SMOTE path needs a NaN-free matrix; medians are frozen
    on TRAIN and re-applied at transform/score time so the model never meets a
    NaN it didn't see in training. (The NaN-native LightGBM paths keep plain
    OneHotPrep.)"""

    def __init__(self, numeric, categorical):
        super().__init__(numeric, categorical)
        self.medians_: dict[str, float] = {}

    def fit_transform(self, df: pd.DataFrame) -> pd.DataFrame:
        self.medians_ = {c: float(pd.to_numeric(df[c], errors="coerce").median())
                         for c in self.numeric}
        return super().fit_transform(df)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        out = super().transform(df)
        for c in self.numeric:
            m = self.medians_.get(c, 0.0)
            out[c] = out[c].fillna(0.0 if pd.isna(m) else m)
        return out


# %% ── 3. Models ─────────────────────────────────────────────────────────────
def train_lgbm(X_tr, y_tr, X_val, y_val, spw: float, seed: int):
    import lightgbm as lgb
    params = dict(
        objective="binary",
        metric="average_precision",
        learning_rate=0.05,
        num_leaves=255,
        min_child_samples=200,
        feature_fraction=0.9,
        bagging_fraction=0.8,
        bagging_freq=1,
        scale_pos_weight=spw,
        seed=seed,
        num_threads=0,
        verbosity=-1,
    )
    dtrain = lgb.Dataset(X_tr, label=y_tr)
    dval   = lgb.Dataset(X_val, label=y_val, reference=dtrain)
    booster = lgb.train(
        params, dtrain,
        num_boost_round=2000,
        valid_sets=[dval], valid_names=["val"],
        callbacks=[lgb.early_stopping(100, verbose=False), lgb.log_evaluation(100)],
    )
    p_val = booster.predict(X_val, num_iteration=booster.best_iteration)
    return booster, p_val, {"params": params, "best_iteration": booster.best_iteration}

def train_lr(X_tr, y_tr, X_val, y_val, seed: int, class_weight="balanced"):
    # class_weight="balanced" for the cost-sensitive path; pass None when the
    # training rows were already balanced by resampling (else double-correcting).
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    pipe = Pipeline([
        ("impute", SimpleImputer(strategy="median", add_indicator=True)),
        ("scale",  StandardScaler()),
        ("lr",     LogisticRegression(max_iter=1000, class_weight=class_weight,
                                      random_state=seed)),
    ])
    pipe.fit(X_tr, y_tr)
    p_val = pipe.predict_proba(X_val)[:, 1]
    n_iter = int(np.asarray(pipe.named_steps["lr"].n_iter_).max())
    return pipe, p_val, {"params": {"solver": "lbfgs", "max_iter": 1000,
                                    "class_weight": class_weight},
                         "n_iter": n_iter}


def train_xgb(X_tr, y_tr, X_val, y_val, spw: float, seed: int, device: str = "cpu"):
    # GBDT peer of LightGBM; leaf-wise growth (lossguide, 255 leaves) and hist
    # binning to mirror the lgbm config. Native NaN handling; early stopping on
    # the val PR-AUC (aucpr). scale_pos_weight=spw (=1 when balanced by resampling).
    # device='gpu' -> CUDA hist on the GB10 (data streamed to unified memory).
    from xgboost import XGBClassifier
    xdev = "cuda" if device == "gpu" else "cpu"
    model = XGBClassifier(
        n_estimators=2000, learning_rate=0.05,
        tree_method="hist", grow_policy="lossguide", max_leaves=255, max_depth=0,
        subsample=0.8, colsample_bytree=0.9, min_child_weight=5,
        objective="binary:logistic", eval_metric="aucpr",
        scale_pos_weight=spw, early_stopping_rounds=100,
        random_state=seed, n_jobs=-1, device=xdev,
    )
    model.fit(X_tr, y_tr, eval_set=[(X_val, y_val)], verbose=False)
    if device == "gpu":
        # Trained on GPU; predict on CPU since val/test frames live in host
        # memory. Avoids the per-call host->device copy (and its warning) here
        # and at score()/evaluate time. The fitted trees are unchanged.
        model.set_params(device="cpu")
    p_val = model.predict_proba(X_val)[:, 1]
    best = int(getattr(model, "best_iteration", 0) or 0)
    return model, p_val, {"params": {"n_estimators": 2000, "learning_rate": 0.05,
        "max_leaves": 255, "subsample": 0.8, "colsample_bytree": 0.9,
        "min_child_weight": 5, "scale_pos_weight": spw, "eval_metric": "aucpr",
        "tree_method": "hist", "grow_policy": "lossguide", "device": xdev},
        "best_iteration": best}


def train_catboost(X_tr, y_tr, X_val, y_val, spw: float, seed: int, device: str = "cpu"):
    # GBDT with symmetric (oblivious) trees; depth 8 ~ 256 leaves to match lgbm.
    # Native numeric-NaN handling; early stopping on val PR-AUC. Needs a recent
    # catboost:  /home/dilmurod/ml/.fraud_venv/bin/pip install catboost
    # device='gpu' -> task_type='GPU' on the GB10. PRAUC is computed on CPU even
    # in GPU mode; if a catboost build rejects it on GPU, validate cheaply on the
    # _us arm first and we swap the eval_metric.
    try:
        from catboost import CatBoostClassifier
    except ImportError:
        raise SystemExit("CatBoost needs the catboost package:\n"
                         "  /home/dilmurod/ml/.fraud_venv/bin/pip install catboost")
    # PRAUC isn't implemented on CatBoost-GPU — it silently computes the metric
    # on CPU each round, which throttles the GPU speedup (badly on the 31.7M
    # arms). On GPU early-stop on AUC instead: both are rank metrics, every
    # CatBoost arm uses the same one, and the reported test metric is PR-AUC from
    # evaluate.py regardless. CPU keeps PRAUC (its native, no penalty there).
    eval_metric = "AUC" if device == "gpu" else "PRAUC"
    params = dict(
        iterations=2000, learning_rate=0.05, depth=8,
        loss_function="Logloss", eval_metric=eval_metric,
        scale_pos_weight=spw, random_seed=seed, thread_count=-1,
        early_stopping_rounds=100, verbose=False, allow_writing_files=False,
        task_type=("GPU" if device == "gpu" else "CPU"),
    )
    if device == "gpu":
        params["devices"] = "0"
    model = CatBoostClassifier(**params)
    model.fit(X_tr, y_tr, eval_set=(X_val, y_val), use_best_model=True)
    p_val = model.predict_proba(X_val)[:, 1]
    best = int(model.get_best_iteration() or 0)
    return model, p_val, {"params": {"iterations": 2000, "learning_rate": 0.05,
        "depth": 8, "eval_metric": eval_metric, "loss_function": "Logloss",
        "scale_pos_weight": spw, "task_type": params["task_type"]},
        "best_iteration": best}


def _fit_algo(algo, X_tr, y_tr, X_val, y_val, spw, seed, lr_class_weight, device="cpu"):
    """Dispatch to the chosen learner. The three GBDTs take scale_pos_weight
    (=1 when the rows were balanced by resampling); LR takes lr_class_weight
    ('balanced' for the cost-sensitive path, None when resampling handles it).
    device='gpu' is honoured only by xgb/catboost; lgbm/lr stay on CPU."""
    if algo == "lgbm":
        return train_lgbm(X_tr, y_tr, X_val, y_val, spw, seed)
    if algo == "xgb":
        return train_xgb(X_tr, y_tr, X_val, y_val, spw, seed, device=device)
    if algo == "catboost":
        return train_catboost(X_tr, y_tr, X_val, y_val, spw, seed, device=device)
    return train_lr(X_tr, y_tr, X_val, y_val, seed, class_weight=lr_class_weight)


# %% ── 4. Val metrics & calibration ─────────────────────────────────────────
def recall_at_precision(y, p, target: float) -> float:
    from sklearn.metrics import precision_recall_curve
    prec, rec, _ = precision_recall_curve(y, p)
    ok = prec[:-1] >= target            # last point is P=1,R=0 sentinel
    return float(rec[:-1][ok].max()) if ok.any() else 0.0

def val_metrics(y, p) -> dict:
    from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
    return {
        "pr_auc": float(average_precision_score(y, p)),
        "roc_auc": float(roc_auc_score(y, p)),
        "brier": float(brier_score_loss(y, p)),
        "recall_at_p90": recall_at_precision(y, p, 0.90),
        "recall_at_p95": recall_at_precision(y, p, 0.95),
    }

def fit_calibrator(y_val, p_val):
    from sklearn.isotonic import IsotonicRegression
    iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
    iso.fit(p_val, y_val)
    return iso


# %% ── 5. Scoring helper (evaluate.py imports this) ─────────────────────────
def score(artifact: dict, df: pd.DataFrame, calibrated: bool = True) -> np.ndarray:
    """Raw-feature DataFrame -> fraud probability, via the saved prep/model."""
    X = artifact["prep"].transform(df)
    if artifact["algo"] == "lgbm":
        p = artifact["model"].predict(X, num_iteration=artifact["best_iteration"])
    else:
        p = artifact["model"].predict_proba(X)[:, 1]
    if calibrated:
        p = artifact["calibrator"].predict(p)
    return p


# %% ── 6. Main ───────────────────────────────────────────────────────────────
def main(argv=None):
    args = parse_args(argv)
    manifest_path = DATA_DIR / args.manifest
    if not DB_PATH.exists() or not manifest_path.exists():
        sys.exit(f"eda.duckdb / {args.manifest} missing — run ml/prepare_features.py first.")
    import duckdb
    import joblib

    mf = json.loads(manifest_path.read_text())
    table = mf.get("table", "tx_features")
    label = mf["label"]
    contract_cols = {"full": mf["full_features"], "hard": mf["hard_features"]}
    all_cols = mf["full_features"] + [label]

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    print(f"Loading train/val from {DB_PATH.name}:{table}"
          + (f" (quick={args.quick:,} rows/split)" if args.quick else " (full)"))
    t0 = time.perf_counter()
    df_tr  = load_split(con, table, "train", all_cols, args.quick)
    df_val = load_split(con, table, "val",   all_cols, args.quick)
    con.close()
    print(f"  train={len(df_tr):,}  val={len(df_val):,}  ({time.perf_counter()-t0:.0f}s)")

    if args.neg_frac < 1.0:
        pos = df_tr[df_tr[label] == 1]
        neg = df_tr[df_tr[label] == 0].sample(frac=args.neg_frac, random_state=args.seed)
        df_tr = (pd.concat([pos, neg]).sample(frac=1.0, random_state=args.seed)
                 .reset_index(drop=True))
        print(f"  undersampled negatives to {args.neg_frac:.0%}: train={len(df_tr):,}")

    y_tr  = df_tr[label].to_numpy(dtype=np.int8)
    y_val = df_val[label].to_numpy(dtype=np.int8)
    spw = (float((y_tr == 0).sum() / max((y_tr == 1).sum(), 1))
           if args.spw == "auto" else float(args.spw))
    print(f"  fraud: train {y_tr.mean():.4%}, val {y_val.mean():.4%}; "
          f"scale_pos_weight={spw:.1f}; device={args.device}")

    report, rows = {}, []
    for contract in args.contracts:
        feats = contract_cols[contract]
        cat = [c for c in mf["categorical_features"] if c in feats]
        num = [c for c in feats if c not in cat]
        prep = OneHotPrep(num, cat)
        X_tr, X_val = prep.fit_transform(df_tr), prep.transform(df_val)
        print(f"\n── {contract.upper()}: {len(feats)} raw -> {len(prep.feature_names_)} encoded ──")

        for algo in args.algos:
            t1 = time.perf_counter()
            model, p_val, info = _fit_algo(algo, X_tr, y_tr, X_val, y_val, spw,
                                           args.seed, lr_class_weight="balanced",
                                           device=args.device)
            secs = time.perf_counter() - t1

            iso = fit_calibrator(y_val, p_val)
            m_raw = val_metrics(y_val, p_val)
            m_cal = {"brier_calibrated": val_metrics(y_val, iso.predict(p_val))["brier"]}

            artifact = {
                "algo": algo, "contract": contract,
                "prep": prep, "model": model, "calibrator": iso,
                "best_iteration": info.get("best_iteration"),
                "feature_names": prep.feature_names_,
                "label": label, "seed": args.seed,
                "neg_frac": args.neg_frac, "quick": args.quick,
            }
            out = MODEL_DIR / f"{algo}_{contract}{args.tag}.joblib"
            joblib.dump(artifact, out, compress=3)

            entry = {**info, **m_raw, **m_cal, "train_seconds": round(secs, 1),
                     "n_train": int(len(y_tr)), "n_val": int(len(y_val)),
                     "neg_frac": args.neg_frac, "quick": args.quick,
                     "artifact": out.name}
            report[f"{algo}_{contract}"] = entry
            rows.append({"model": f"{algo}_{contract}", "val_pr_auc": m_raw["pr_auc"],
                         "val_roc_auc": m_raw["roc_auc"],
                         "rec@p95": m_raw["recall_at_p95"],
                         "best_iter": info.get("best_iteration", info.get("n_iter")),
                         "secs": round(secs, 1)})
            print(f"  {algo}_{contract}: val PR-AUC={m_raw['pr_auc']:.5f} "
                  f"ROC={m_raw['roc_auc']:.5f} rec@p95={m_raw['recall_at_p95']:.4f} "
                  f"({secs:.0f}s) -> {out.name}")

        del X_tr, X_val
        gc.collect()

    report_path = MODEL_DIR / f"train_report{args.tag}.json"
    report_path.write_text(json.dumps(report, indent=2))
    print(f"\nreport -> {report_path}")
    print("\n── Val summary "
          + ("(QUICK SAMPLE — not comparable to full runs) " if args.quick else "")
          + "──")
    print(pd.DataFrame(rows).to_string(index=False))
    print("\nNext: ml/evaluate.py scores the TEST split (§8.3 metrics, per-scenario "
          "recall, stealth probe, FULL-vs-HARD gap).")


# %% ── 7. Shared engine for the resampling trainers ─────────────────────────
def train_with_resampler(resample_fn, *, tag: str, method: str, manifest: str,
                         prep_class=None, contracts=("full", "hard"),
                         algos=("lgbm", "lr"), ratio: float = 1.0,
                         quick: int = 0, seed: int = 42, device: str = "cpu"):
    """Engine behind train_undersample/oversample/smote.py: load TRAIN/VAL,
    encode TRAIN, resample the ENCODED matrix via resample_fn(X, y, ratio, seed),
    then fit LightGBM/LR with NO class weighting (resampling handles imbalance;
    scale_pos_weight is derived from the resampled counts, ≈1 when balanced).
    VAL/TEST are never resampled. Artifacts match train.main()'s schema so
    score()/evaluate_imbalance.py read them unchanged."""
    import duckdb
    import joblib
    prep_class = prep_class or OneHotPrep
    manifest_path = DATA_DIR / manifest
    if not DB_PATH.exists() or not manifest_path.exists():
        sys.exit(f"eda.duckdb / {manifest} missing — run prepare_features.py first.")

    mf = json.loads(manifest_path.read_text())
    table = mf.get("table", "tx_features")
    label = mf["label"]
    contract_cols = {"full": mf["full_features"], "hard": mf["hard_features"]}
    all_cols = mf["full_features"] + [label]
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(DB_PATH), read_only=True)
    print(f"[{method}] loading {table}" + (f" (quick={quick:,}/split)" if quick else " (full)")
          + f"; device={device}")
    t0 = time.perf_counter()
    df_tr  = load_split(con, table, "train", all_cols, quick)
    df_val = load_split(con, table, "val",   all_cols, quick)
    con.close()
    y_val = df_val[label].to_numpy(np.int8)
    print(f"  train={len(df_tr):,} val={len(df_val):,} ({time.perf_counter()-t0:.0f}s)")

    report, rows = {}, []
    for contract in contracts:
        feats = contract_cols[contract]
        cat = [c for c in mf["categorical_features"] if c in feats]
        num = [c for c in feats if c not in cat]
        prep = prep_class(num, cat)
        X_tr  = prep.fit_transform(df_tr)
        X_val = prep.transform(df_val)
        y_tr  = df_tr[label].to_numpy(np.int8)

        t1 = time.perf_counter()
        X_res, y_res = resample_fn(X_tr, y_tr, ratio=ratio, seed=seed)
        y_res = np.asarray(y_res)
        pos, neg = int((y_res == 1).sum()), int((y_res == 0).sum())
        spw = neg / max(pos, 1)
        print(f"\n── {contract.upper()} [{method}]: {len(feats)} raw -> "
              f"{len(prep.feature_names_)} enc; resampled {len(X_tr):,} -> "
              f"{len(X_res):,} (pos={pos:,} neg={neg:,}, spw={spw:.2f}, "
              f"{time.perf_counter()-t1:.0f}s)")

        for algo in algos:
            t2 = time.perf_counter()
            model, p_val, info = _fit_algo(algo, X_res, y_res, X_val, y_val, spw,
                                           seed, lr_class_weight=None, device=device)
            secs = time.perf_counter() - t2
            iso = fit_calibrator(y_val, p_val)
            m = val_metrics(y_val, p_val)
            artifact = {
                "algo": algo, "contract": contract,
                "prep": prep, "model": model, "calibrator": iso,
                "best_iteration": info.get("best_iteration"),
                "feature_names": prep.feature_names_,
                "label": label, "seed": seed,
                "method": method, "ratio": ratio, "quick": quick,
            }
            out = MODEL_DIR / f"{algo}_{contract}{tag}.joblib"
            joblib.dump(artifact, out, compress=3)
            report[f"{algo}_{contract}"] = {
                **info, **m, "method": method, "ratio": ratio,
                "n_resampled": int(len(X_res)), "train_seconds": round(secs, 1),
                "artifact": out.name}
            rows.append({"model": f"{algo}_{contract}", "method": method,
                         "val_pr_auc": m["pr_auc"], "val_roc_auc": m["roc_auc"],
                         "rec@p95": m["recall_at_p95"],
                         "best_iter": info.get("best_iteration", info.get("n_iter")),
                         "secs": round(secs, 1)})
            print(f"  {algo}_{contract}{tag}: val PR-AUC={m['pr_auc']:.5f} "
                  f"ROC={m['roc_auc']:.5f} rec@p95={m['recall_at_p95']:.4f} "
                  f"({secs:.0f}s) -> {out.name}")

        del X_tr, X_val, X_res
        gc.collect()

    report_path = MODEL_DIR / f"train_report{tag}.json"
    report_path.write_text(json.dumps(report, indent=2, default=float))
    print(f"\nreport -> {report_path}")
    print(f"\n── Val summary [{method}] "
          + ("(QUICK SAMPLE) " if quick else "") + "──")
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    # Run through the importable module so pickled artifacts record
    # train.OneHotPrep (not __main__.OneHotPrep) — else joblib.load fails
    # anywhere the class isn't bound into __main__.
    import train
    train.main()
