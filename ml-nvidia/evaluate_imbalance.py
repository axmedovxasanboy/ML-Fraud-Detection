"""
ml/evaluate_imbalance.py
========================
Compare imbalance-handling strategies on the realistic TEST split, side by side:

    _real   cost-sensitive  (scale_pos_weight / class_weight='balanced')  ← existing
    _us     random undersampling
    _os     random oversampling
    _smote  SMOTE synthetic oversampling

For every {algo}_{contract}{tag}.joblib that exists it scores TEST once and
reports the §8.3 headline metrics, plus a per-scenario recall comparison for the
HARD LightGBM models (does any resampling method lift the weak small-burst
scenarios — smurfing / telegram_scam — that cost-sensitive struggled with?).

Reuses evaluate.py (metric helpers) and train.py (score / load_split / the prep
classes needed to unpickle). Read-only on the DB. Missing artifacts are skipped
with a note (run the trainer first).

RUN:  python ml/evaluate_imbalance.py --manifest feature_manifest_real.json
"""
from __future__ import annotations
import argparse
import json
import sys
import time

import numpy as np
import pandas as pd

import train
import evaluate

DEFAULT_METHODS = [("_real", "cost_sensitive"), ("_us", "undersample"),
                   ("_os", "oversample"), ("_smote", "SMOTE")]
METRIC_COLS = ["pr_auc", "roc_auc", "recall_at_p90", "recall_at_p95",
               "precision_at_k", "recall_at_k"]


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Compare imbalance methods on TEST.")
    p.add_argument("--manifest", default="feature_manifest_real.json")
    p.add_argument("--algos", nargs="+", default=["lgbm", "xgb", "catboost", "lr"],
                   choices=["lgbm", "lr", "xgb", "catboost"])
    p.add_argument("--contracts", nargs="+", default=["full", "hard"],
                   choices=["full", "hard"])
    p.add_argument("--scenario-algo", default="lgbm",
                   choices=["lgbm", "lr", "xgb", "catboost"],
                   help="which algo's HARD model drives the per-scenario table")
    p.add_argument("--tags", nargs="+", default=None,
                   help="override methods as tag:name pairs, e.g. _real:cost _us:under")
    p.add_argument("--precision-target", type=float, default=0.95)
    p.add_argument("--daily-capacity", type=int, default=200)
    p.add_argument("--quick", type=int, default=0, metavar="N")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    manifest_path = evaluate.DATA_DIR / args.manifest
    if not evaluate.DB_PATH.exists() or not manifest_path.exists():
        sys.exit(f"eda.duckdb / {args.manifest} missing — run the pipeline first.")
    import duckdb
    import joblib

    mf        = json.loads(manifest_path.read_text())
    table     = mf.get("table", "tx_features")
    label     = mf["label"]
    group_col = mf.get("eval_group_col", "fraud_scenario")
    full_cols = mf["full_features"]
    methods = ([tuple(t.split(":", 1)) for t in args.tags] if args.tags
               else DEFAULT_METHODS)

    # Load val (freeze thresholds) + test (metrics + per-scenario) once.
    con = duckdb.connect(str(evaluate.DB_PATH), read_only=True)
    t0 = time.perf_counter()
    df_val  = train.load_split(con, table, "val",  full_cols + [label], args.quick)
    df_test = train.load_split(con, table, "test", full_cols + [label, group_col], args.quick)
    con.close()
    y_val, y_test = df_val[label].to_numpy(int), df_test[label].to_numpy(int)
    K = args.daily_capacity * evaluate.N_TEST_DAYS
    print(f"Methods: {', '.join(n for _t, n in methods)}")
    print(f"  val={len(df_val):,} test={len(df_test):,} test_fraud={int(y_test.sum()):,}"
          f"  K={K:,}  ({time.perf_counter()-t0:.0f}s)\n")

    rows, scen_methods, missing = [], {}, []
    for tag, mname in methods:
        for contract in args.contracts:
            for algo in args.algos:
                f = evaluate.MODEL_DIR / f"{algo}_{contract}{tag}.joblib"
                if not f.exists():
                    missing.append(f.name)
                    continue
                art = joblib.load(f)
                p_test = train.score(art, df_test)
                m = evaluate.test_metrics(y_test, p_test, K)
                rows.append({"method": mname, "algo": algo, "contract": contract,
                             **{c: m[c] for c in METRIC_COLS}})
                if algo == args.scenario_algo and contract == "hard":
                    t = evaluate.threshold_at_precision(
                        y_val, train.score(art, df_val), args.precision_target)
                    scen_methods[mname] = (t, p_test)
                del art

    if not rows:
        sys.exit("No artifacts found — run train.py and the resampling trainers first.")

    df = pd.DataFrame(rows)
    morder = {n: i for i, (_t, n) in enumerate(methods)}
    df["_mo"] = df["method"].map(morder)

    # ── 1. Headline comparison: every method × algo × contract ───────────────
    print("=" * 84)
    print(f"TEST METRICS by imbalance method  (table={table}, "
          f"fraud rate {y_test.mean():.3%})")
    show = (df.sort_values(["contract", "algo", "_mo"])
              [["contract", "algo", "method"] + METRIC_COLS])
    print(show.to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    # ── 2. Focused pivots: who wins on PR-AUC and rec@p95 ────────────────────
    for metric in ("pr_auc", "recall_at_p95"):
        piv = (df.sort_values("_mo")
                 .pivot_table(index="method", columns=["algo", "contract"],
                              values=metric, sort=False))
        print(f"\n  {metric} by method × (algo, contract):")
        print(piv.to_string(float_format=lambda v: f"{v:.4f}"))

    # ── 3. Per-scenario recall (HARD lgbm) across methods ────────────────────
    if scen_methods:
        print("\n" + "=" * 84)
        print(f"PER-SCENARIO RECALL — {args.scenario_algo}_hard, each method's own "
              f"val-frozen threshold (p={args.precision_target:.2f})")
        for mname, (t, _p) in scen_methods.items():
            op = evaluate.rule_pr(y_test, _p >= t) if t is not None else None
            tt = f"{t:.4f}" if t is not None else "unreachable"
            extra = (f" test precision={op['precision']:.4f} recall={op['recall']:.4f}"
                     if op else "")
            print(f"    {mname}: thr={tt}{extra}")
        scen_test = df_test[group_col].to_numpy(dtype=object)
        fraud = y_test == 1
        present = [s for s in pd.Series(scen_test[fraud]).dropna().unique()]
        srows = []
        for s in evaluate.ALL_SCENARIOS + [x for x in present if x not in evaluate.ALL_SCENARIOS]:
            mrow = fraud & (scen_test == s)
            row = {"scenario": s, "test_fraud_n": int(mrow.sum())}
            for mname, (t, p_test) in scen_methods.items():
                row[mname] = (np.nan if (mrow.sum() == 0 or t is None)
                              else float((p_test[mrow] >= t).mean()))
            srows.append(row)
        scen_df = pd.DataFrame(srows)
        print()
        print(scen_df.to_string(index=False, na_rep="unmeasurable",
                                float_format=lambda v: f"{v:.4f}"))
    else:
        scen_df = pd.DataFrame()

    if missing:
        print(f"\n[skipped — artifact not found: {', '.join(missing)}]")

    out = evaluate.MODEL_DIR / "evaluate_imbalance_report.json"
    out.write_text(json.dumps(
        {"table": table, "n_test": int(len(df_test)), "K": K,
         "metrics": df.drop(columns="_mo").to_dict(orient="records"),
         f"per_scenario_recall_{args.scenario_algo}_hard": scen_df.to_dict(orient="records"),
         "missing": missing}, indent=2, default=float))
    print(f"\nreport -> {out}")


if __name__ == "__main__":
    main()
