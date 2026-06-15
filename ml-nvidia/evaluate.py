"""
ml/evaluate.py
==============
Score the held-out TEST split for the FULL and HARD models and report the
§8.3 metrics, per-scenario recall, the stealth probe (§8.2) and the headline
FULL-vs-HARD gap. Test is touched ONCE — here.

What it reports (per model: lgbm/lr × full/hard, whichever artifacts exist):
  • PR-AUC (primary), ROC-AUC.
  • recall @ fixed precision 0.90 / 0.95.
  • Precision@K / Recall@K, K = a realistic daily review budget × test days.
  • a trivial baseline to beat (FULL: is_new_device OR has_receiver OR Web;
    HARD: an amount+geo threshold) and the model's recall at the baseline's
    precision — the "do we beat the dumb rule" check.
  • per-scenario recall at a threshold FROZEN on val (precision target); test-
    absent scenarios (e.g. holiday_shell, all in train) render "unmeasurable".
  • stealth probe (§8.2): HARD recall on holiday_shell — clearly labelled
    IN-SAMPLE (train), never as held-out.
  • the FULL−HARD PR-AUC / recall gap.

Reuses train.py (score / load_split / recall_at_precision / OneHotPrep — the
last is also required to unpickle the artifacts).

RUN (realistic dataset):
    python ml/evaluate.py --manifest feature_manifest_real.json --tag _real
RUN (original tx_features):
    python ml/evaluate.py
"""
from __future__ import annotations
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

import train  # reuse helpers; also binds train.OneHotPrep for joblib.load

ROOT      = Path(__file__).resolve().parent.parent
DATA_DIR  = ROOT / "ml" / "data"
DB_PATH   = DATA_DIR / "eda.duckdb"
MODEL_DIR = ROOT / "ml" / "models"

# Test window = 2024-11-01 .. 2024-12-31 (HANDOFF §8.1) → 61 days.
N_TEST_DAYS = 61
# The 10 attack types (HANDOFF §4.3); used to render test-absent ones explicitly.
ALL_SCENARIOS = [
    "microloan_cashout", "smurfing", "pensioner_trap", "social_engineering",
    "account_takeover", "remote_access", "telegram_scam", "salami_attack",
    "holiday_shell", "rapid_funneling",
]


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Evaluate FULL/HARD fraud models on TEST.")
    p.add_argument("--manifest", default="feature_manifest.json",
                   help="manifest filename in ml/data/ (feature_manifest_real.json "
                        "for the realistic dataset)")
    p.add_argument("--tag", default="", help="artifact suffix, e.g. _real")
    p.add_argument("--algos", nargs="+", default=["lgbm", "lr"],
                   choices=["lgbm", "lr", "xgb", "catboost"])
    p.add_argument("--contracts", nargs="+", default=["full", "hard"],
                   choices=["full", "hard"])
    p.add_argument("--precision-target", type=float, default=0.95,
                   help="precision at which the per-scenario threshold is frozen on val")
    p.add_argument("--daily-capacity", type=int, default=200,
                   help="alerts/day a review team handles; K = capacity × test days")
    p.add_argument("--quick", type=int, default=0, metavar="N",
                   help="smoke test: reservoir-sample N rows per split")
    return p.parse_args(argv)


# ── metric helpers ───────────────────────────────────────────────────────────
def threshold_at_precision(y, p, target: float):
    """Lowest score threshold whose precision ≥ target on (y, p); None if none."""
    from sklearn.metrics import precision_recall_curve
    prec, rec, thr = precision_recall_curve(y, p)
    ok = prec[:-1] >= target                      # thr aligns with prec[:-1]/rec[:-1]
    if not ok.any():
        return None
    idx = np.where(ok)[0]
    best = idx[np.argmax(rec[:-1][idx])]          # max recall = lowest qualifying thr
    return float(thr[best])


def precision_recall_at_k(y, p, k: int):
    k = int(min(k, len(p)))
    top = np.argpartition(p, -k)[-k:]
    tp = int(y[top].sum())
    return tp / max(k, 1), tp / max(int(y.sum()), 1), k


def test_metrics(y, p, k: int) -> dict:
    from sklearn.metrics import average_precision_score, roc_auc_score
    pk, rk, k = precision_recall_at_k(y, p, k)
    return {
        "pr_auc":        float(average_precision_score(y, p)),
        "roc_auc":       float(roc_auc_score(y, p)),
        "recall_at_p90": train.recall_at_precision(y, p, 0.90),
        "recall_at_p95": train.recall_at_precision(y, p, 0.95),
        "precision_at_k": float(pk),
        "recall_at_k":    float(rk),
        "k": k,
    }


def rule_pr(y: np.ndarray, mask: np.ndarray) -> dict:
    mask = np.asarray(mask, dtype=bool)
    tp = int((mask & (y == 1)).sum())
    fp = int((mask & (y == 0)).sum())
    fn = int((~mask & (y == 1)).sum())
    return {"precision": tp / max(tp + fp, 1), "recall": tp / max(tp + fn, 1),
            "flagged": int(mask.sum())}


# ── main ─────────────────────────────────────────────────────────────────────
def main(argv=None):
    args = parse_args(argv)
    manifest_path = DATA_DIR / args.manifest
    if not DB_PATH.exists() or not manifest_path.exists():
        sys.exit(f"eda.duckdb / {args.manifest} missing — run prepare_features.py + train.py first.")
    import duckdb
    import joblib

    mf        = json.loads(manifest_path.read_text())
    table     = mf.get("table", "tx_features")
    label     = mf["label"]
    group_col = mf.get("eval_group_col", "fraud_scenario")
    full_cols = mf["full_features"]

    # Load artifacts that exist for the requested algos × contracts.
    models: dict[str, dict] = {}
    for contract in args.contracts:
        for algo in args.algos:
            f = MODEL_DIR / f"{algo}_{contract}{args.tag}.joblib"
            if f.exists():
                models[f"{algo}_{contract}"] = joblib.load(f)
    if not models:
        sys.exit(f"No artifacts {{algo}}_{{contract}}{args.tag}.joblib in {MODEL_DIR} — run train.py.")
    print(f"Models: {', '.join(models)}")

    # Load val (to freeze thresholds) and test (full feature set + label + scenario).
    con = duckdb.connect(str(DB_PATH), read_only=True)
    t0 = time.perf_counter()
    df_val  = train.load_split(con, table, "val",  full_cols + [label], args.quick)
    df_test = train.load_split(con, table, "test", full_cols + [label, group_col], args.quick)
    # Stealth population: holiday_shell is entirely in TRAIN (§8.2) → in-sample only.
    hs_cols = ", ".join(f'"{c}"' for c in full_cols + [label, group_col])
    df_hs = con.execute(
        f"SELECT {hs_cols} FROM {table} WHERE split='train' AND {group_col}='holiday_shell'"
    ).df()
    con.close()
    y_val, y_test = df_val[label].to_numpy(int), df_test[label].to_numpy(int)
    K = args.daily_capacity * N_TEST_DAYS
    print(f"  val={len(df_val):,}  test={len(df_test):,}  test_fraud={int(y_test.sum()):,}"
          f"  holiday_shell(train)={len(df_hs):,}  ({time.perf_counter()-t0:.0f}s)")
    print(f"  K (Precision@K) = {args.daily_capacity}/day × {N_TEST_DAYS} days = {K:,}\n")

    # Score every model once on val + test; freeze a per-model threshold on val.
    scored, thr = {}, {}
    for name, art in models.items():
        p_val  = train.score(art, df_val)
        p_test = train.score(art, df_test)
        scored[name] = {"p_test": p_test, "metrics": test_metrics(y_test, p_test, K)}
        thr[name] = threshold_at_precision(y_val, p_val, args.precision_target)

    # ── 1. Headline test metrics + FULL-vs-HARD gap ──────────────────────────
    print("=" * 78)
    print(f"TEST METRICS  (table={table}, {len(df_test):,} rows, "
          f"fraud rate {y_test.mean():.3%})")
    summ = pd.DataFrame({n: s["metrics"] for n, s in scored.items()}).T
    summ = summ[["pr_auc", "roc_auc", "recall_at_p90", "recall_at_p95",
                 "precision_at_k", "recall_at_k"]]
    print(summ.to_string(float_format=lambda v: f"{v:.4f}"))
    for c in ("lgbm", "lr"):
        if f"{c}_full" in scored and f"{c}_hard" in scored:
            gf, gh = scored[f"{c}_full"]["metrics"], scored[f"{c}_hard"]["metrics"]
            print(f"\n  {c.upper()} FULL−HARD gap:  "
                  f"PR-AUC {gf['pr_auc']-gh['pr_auc']:+.4f}   "
                  f"rec@p95 {gf['recall_at_p95']-gh['recall_at_p95']:+.4f}   "
                  f"rec@K {gf['recall_at_k']-gh['recall_at_k']:+.4f}")

    # ── 2. Trivial baselines (the dumb rule the model must beat) ──────────────
    print("\n" + "=" * 78)
    print("TRIVIAL BASELINES vs MODEL (on test)")
    def as_bool(s):                                  # 0/1/bool/NA → numpy bool
        return s.astype("float64").fillna(0.0).to_numpy() > 0.5
    baselines = {}
    if {"channel", "is_new_device", "has_receiver"} <= set(df_test.columns):
        full_mask = (as_bool(df_test["is_new_device"])
                     | as_bool(df_test["has_receiver"])
                     | (df_test["channel"] == "Web").to_numpy())
        baselines["FULL rule: is_new_device|has_receiver|Web"] = (full_mask, "full")
    if {"distance_from_home_km", "amount_uzs"} <= set(df_test.columns):
        hard_mask = ((df_test["distance_from_home_km"] > 100)
                     | (df_test["amount_uzs"] > 2_000_000)).to_numpy()
        baselines["HARD rule: dist>100km | amount>2M"] = (hard_mask, "hard")
    for desc, (mask, contract) in baselines.items():
        b = rule_pr(y_test, mask)
        line = (f"  {desc}\n      rule: precision={b['precision']:.4f} "
                f"recall={b['recall']:.4f} (flagged {b['flagged']:,})")
        # model recall AT the rule's precision — apples-to-apples
        for algo in ("lgbm", "lr"):
            nm = f"{algo}_{contract}"
            if nm in scored:
                mr = train.recall_at_precision(y_test, scored[nm]["p_test"], b["precision"])
                line += f"\n      {nm} recall @ that precision = {mr:.4f}"
        print(line)

    # ── 3. Per-scenario recall at the val-frozen threshold ───────────────────
    print("\n" + "=" * 78)
    print(f"PER-SCENARIO RECALL  (threshold frozen on val @ precision="
          f"{args.precision_target:.2f}; applied to test)")
    scen_test = df_test[group_col].to_numpy(dtype=object)
    fraud = y_test == 1
    present = pd.Series(scen_test[fraud]).dropna().unique().tolist()
    rows = []
    for s in ALL_SCENARIOS + [x for x in present if x not in ALL_SCENARIOS]:
        m = fraud & (scen_test == s)
        row = {"scenario": s, "test_fraud_n": int(m.sum())}
        for name in scored:
            t = thr[name]
            if m.sum() == 0:
                row[name] = np.nan          # unmeasurable on test (e.g. train-only)
            elif t is None:
                row[name] = np.nan          # precision target unreachable on val
            else:
                row[name] = float((scored[name]["p_test"][m] >= t).mean())
        rows.append(row)
    scen_df = pd.DataFrame(rows)
    # frozen thresholds + resulting overall test precision/recall (val→test drift)
    print("  frozen thresholds + their test operating point:")
    for name in scored:
        t = thr[name]
        if t is None:
            print(f"    {name}: precision={args.precision_target:.2f} unreachable on val "
                  f"→ scenarios unmeasurable")
            continue
        op = rule_pr(y_test, scored[name]["p_test"] >= t)
        print(f"    {name}: thr={t:.4f}  test precision={op['precision']:.4f} "
              f"recall={op['recall']:.4f} (flagged {op['flagged']:,})")
    print()
    print(scen_df.to_string(index=False, na_rep="unmeasurable",
                            float_format=lambda v: f"{v:.4f}"))

    # ── 4. Stealth probe (§8.2): holiday_shell, IN-SAMPLE (train) only ───────
    print("\n" + "=" * 78)
    print("STEALTH PROBE — holiday_shell recall  [IN-SAMPLE (train); NOT held-out]")
    stealth = {}
    if len(df_hs):
        y_hs = df_hs[label].to_numpy(int)               # all 1 by construction
        for name, art in models.items():
            t = thr[name]
            p_hs = train.score(art, df_hs)
            rec = float((p_hs >= t).mean()) if t is not None else float("nan")
            stealth[name] = rec
            print(f"    {name}: recall={rec:.4f}  (n={len(df_hs):,}, frozen thr)")
        print("    NOTE: train-only population; this is a leakage-prone upper bound, "
              "reported per §8.2 — never present as held-out.")
    else:
        print("    holiday_shell not found in train — skipped.")

    # ── 5. Persist ───────────────────────────────────────────────────────────
    report = {
        "table": table, "tag": args.tag, "n_test": int(len(df_test)),
        "test_fraud_rate": float(y_test.mean()), "K": K,
        "precision_target": args.precision_target,
        "metrics": {n: s["metrics"] for n, s in scored.items()},
        "frozen_thresholds": {n: thr[n] for n in scored},
        "baselines": {d: rule_pr(y_test, m) for d, (m, _c) in baselines.items()},
        "per_scenario_recall": scen_df.to_dict(orient="records"),
        "stealth_holiday_shell_in_sample": stealth,
    }
    out = MODEL_DIR / f"evaluate_report{args.tag}.json"
    out.write_text(json.dumps(report, indent=2, default=float))
    print(f"\nreport -> {out}")


if __name__ == "__main__":
    main()
