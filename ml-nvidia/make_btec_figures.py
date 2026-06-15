"""
ml/make_btec_figures.py
=======================
Generate the publication-ready figures and the complete metric table for the
BTEC evidence document (BTEC_EVIDENCE_PART2_ML.md). Recomputes the metrics the
training/evaluation pipeline did NOT persist natively — F1, MCC and the
confusion matrix — exactly, by loading the saved model artefacts and scoring the
held-out TEST split. Read-only on the database.

Outputs -> btec_figures/
  metrics_table.csv                      precision/recall/F1/ROC-AUC/PR-AUC/MCC + confusion (all 3 GBDTs + LR, FULL/HARD)
  fig_class_distribution.png             Figure 4.1
  fig_confusion_matrix_lgbm_hard.png     Figure 4.2  (best honest model)
  fig_confusion_matrix_lgbm_full.png     Figure 4.2b (upper-bound model)
  fig_roc_curves.png                     Figure 4.3  (3 GBDTs + LR × FULL/HARD)
  fig_pr_curves.png                      Figure 4.4  (3 GBDTs + LR × FULL/HARD)
  fig_feature_importance.png             Figure 4.5  (LightGBM · HARD)
  fig_model_comparison.png               Figure 4.6  (3 GBDTs + LR × FULL/HARD)
  fig_imbalance_methods.png              Figure 4.7  (LightGBM; from evaluate_imbalance_report.json)
  fig_gbdt_comparison.png                Figure 4.8  (3 GBDTs × 4 strategies; Table 4.2 from JSON)

RUN:  python ml/make_btec_figures.py --manifest feature_manifest_real.json --tag _real
"""
from __future__ import annotations
import argparse
import json
import os

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")                       # headless, file output only
import matplotlib.pyplot as plt

from sklearn.metrics import (average_precision_score, roc_auc_score, roc_curve,
                             precision_recall_curve, confusion_matrix,
                             f1_score, matthews_corrcoef)

import train                                # score / load_split / OneHotPrep(Impute) for unpickle

ROOT      = train.ROOT
DATA_DIR  = train.DATA_DIR
DB_PATH   = train.DB_PATH
MODEL_DIR = train.MODEL_DIR
plt.rcParams.update({"figure.dpi": 150, "savefig.dpi": 150, "figure.facecolor": "white",
                     "axes.facecolor": "white", "font.size": 11, "axes.grid": True,
                     "grid.alpha": 0.3})

# Frozen-threshold F1/MCC/confusion are recomputed for every learner (all three
# GBDTs + LR, both contracts) so metrics_table.csv is complete. The ROC/PR
# curves and the headline bar chart (Figs 4.3/4.4/4.6) span all three GBDTs + LR
# so the model-family comparison is visual, not table-only; the confusion
# matrices and feature-importance figure stay LightGBM-specific (4.2/4.5; the
# gain importance is a LightGBM API and not comparable across libraries), and
# the per-strategy cross-GBDT view is its own figure (fig_gbdt_comparison, 4.8).
METRIC_MODELS = [("lgbm", "full"), ("lgbm", "hard"),
                 ("xgb", "full"), ("xgb", "hard"),
                 ("catboost", "full"), ("catboost", "hard"),
                 ("lr", "full"), ("lr", "hard")]
# Models drawn on the ROC/PR curves and the headline bar chart, in plot order.
# Encoding: colour = algorithm, line style = contract (FULL solid / HARD dashed),
# so the eight curves read as four colours × two styles rather than eight lines.
CURVE = ["lgbm_full", "lgbm_hard", "xgb_full", "xgb_hard",
         "catboost_full", "catboost_hard", "lr_full", "lr_hard"]
CURVE_COLOR = {"lgbm": "#4C72B0", "xgb": "#DD8452", "catboost": "#55A868", "lr": "#C44E52"}
CURVE_STYLE = {"full": "-", "hard": "--"}
LABELFMT = {"lgbm_full": "LightGBM · FULL", "lgbm_hard": "LightGBM · HARD",
            "xgb_full": "XGBoost · FULL", "xgb_hard": "XGBoost · HARD",
            "catboost_full": "CatBoost · FULL", "catboost_hard": "CatBoost · HARD",
            "lr_full": "Logistic Reg · FULL", "lr_hard": "Logistic Reg · HARD"}


def parse_args():
    p = argparse.ArgumentParser(description="BTEC figures + recomputed F1/MCC/confusion.")
    p.add_argument("--manifest", default="feature_manifest_real.json")
    p.add_argument("--tag", default="_real")
    p.add_argument("--precision-target", type=float, default=0.95)
    p.add_argument("--outdir", default="btec_figures")
    p.add_argument("--quick", type=int, default=0)
    return p.parse_args()


def threshold_at_precision(y, p, target):
    prec, rec, thr = precision_recall_curve(y, p)
    ok = prec[:-1] >= target
    if not ok.any():
        return None
    idx = np.where(ok)[0]
    return float(thr[idx[np.argmax(rec[:-1][idx])]])


def to_raw(name, feats):
    if name in feats:
        return name
    cands = [f for f in feats if name.startswith(f + "_")]
    return max(cands, key=len) if cands else name


def main():
    a = parse_args()
    out = ROOT / "ml" / a.outdir if (ROOT / "ml").exists() else ROOT / a.outdir
    os.makedirs(out, exist_ok=True)
    import duckdb
    import joblib

    mf = json.loads((DATA_DIR / a.manifest).read_text())
    table, label = mf["table"], mf["label"]
    full_cols = mf["full_features"]

    con = duckdb.connect(str(DB_PATH), read_only=True)
    cls = con.execute(f"SELECT {label} AS y, count(*) AS n FROM {table} GROUP BY {label}").df()
    df_val  = train.load_split(con, table, "val",  full_cols + [label], a.quick)
    df_test = train.load_split(con, table, "test", full_cols + [label], a.quick)
    con.close()
    y_val, y_test = df_val[label].to_numpy(int), df_test[label].to_numpy(int)
    print(f"val={len(df_val):,} test={len(df_test):,} test_fraud={int(y_test.sum()):,}")

    # ── score models, compute exact metrics + confusion at frozen threshold ──
    # (every model in METRIC_MODELS is scored once and retained for both the CSV
    #  and the figures; the curves/bar-chart select from CURVE, while confusion &
    #  feature-importance select LightGBM explicitly below)
    scored, rows = {}, []
    for algo, contract in METRIC_MODELS:
        name = f"{algo}_{contract}"
        f = MODEL_DIR / f"{name}{a.tag}.joblib"
        if not f.exists():
            print(f"  [skip] {f.name} not found"); continue
        art = joblib.load(f)
        p_test = train.score(art, df_test)
        thr = threshold_at_precision(y_val, train.score(art, df_val), a.precision_target)
        pred = (p_test >= thr).astype(int) if thr is not None else np.zeros_like(y_test)
        tn, fp, fn, tp = confusion_matrix(y_test, pred).ravel()
        rows.append({
            "model": name, "threshold": thr,
            "precision": tp / max(tp + fp, 1), "recall": tp / max(tp + fn, 1),
            "f1": float(f1_score(y_test, pred, zero_division=0)),
            "roc_auc": float(roc_auc_score(y_test, p_test)),
            "pr_auc": float(average_precision_score(y_test, p_test)),
            "mcc": float(matthews_corrcoef(y_test, pred)),
            "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn)})
        scored[name] = {"p_test": p_test, "art": art, "cm": (tn, fp, fn, tp)}
        print(f"  {name}: PR-AUC={rows[-1]['pr_auc']:.4f} F1={rows[-1]['f1']:.4f} MCC={rows[-1]['mcc']:.4f}")

    mt = pd.DataFrame(rows)
    mt.to_csv(out / "metrics_table.csv", index=False)
    print(f"  -> {out/'metrics_table.csv'}")

    # ── Figure 4.1: class distribution (log scale) ──
    cls = cls.sort_values("y")
    fig, ax = plt.subplots(figsize=(7, 4.5))
    bars = ax.bar(["Legitimate", "Fraud"], cls["n"], color=["#4C72B0", "#C44E52"])
    ax.set_yscale("log"); ax.set_ylabel("Transactions (log scale)")
    ax.set_title("Class distribution — modelling dataset (tx_features_real)")
    tot = cls["n"].sum()
    for b, n in zip(bars, cls["n"]):
        ax.text(b.get_x() + b.get_width()/2, n, f"{int(n):,}\n({100*n/tot:.2f}%)",
                ha="center", va="bottom", fontsize=10)
    fig.tight_layout(); fig.savefig(out / "fig_class_distribution.png"); plt.close(fig)

    # ── Figure 4.2 / 4.2b: confusion matrices for lgbm models ──
    for name in ("lgbm_hard", "lgbm_full"):
        if name not in scored:
            continue
        tn, fp, fn, tp = scored[name]["cm"]
        cm = np.array([[tn, fp], [fn, tp]])
        fig, ax = plt.subplots(figsize=(5.5, 4.8))
        im = ax.imshow(cm, cmap="Blues", norm=matplotlib.colors.LogNorm())
        ax.set_xticks([0, 1], ["Pred. legit", "Pred. fraud"])
        ax.set_yticks([0, 1], ["Actual legit", "Actual fraud"])
        for i in range(2):
            for j in range(2):
                ax.text(j, i, f"{cm[i, j]:,}", ha="center", va="center",
                        color="white" if cm[i, j] > cm.max()/50 else "black", fontsize=12)
        ax.set_title(f"Confusion matrix — {LABELFMT[name]}\n(test, val-frozen threshold)")
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="count (log)")
        fig.tight_layout(); fig.savefig(out / f"fig_confusion_matrix_{name}.png"); plt.close(fig)

    # ── Figure 4.3 / 4.4: ROC and PR curves ──
    for kind in ("roc", "pr"):
        fig, ax = plt.subplots(figsize=(7.8, 6))
        for name in CURVE:
            if name not in scored:
                continue
            algo, contract = name.rsplit("_", 1)
            p = scored[name]["p_test"]
            sty = dict(color=CURVE_COLOR[algo], ls=CURVE_STYLE[contract],
                       lw=2.0 if algo == "lr" else 1.6,
                       alpha=0.95 if algo == "lr" else 0.8)
            if kind == "roc":
                fx, fy, _ = roc_curve(y_test, p); auc = roc_auc_score(y_test, p)
                ax.plot(fx, fy, label=f"{LABELFMT[name]} (AUC={auc:.3f})", **sty)
            else:
                pr, rc, _ = precision_recall_curve(y_test, p); ap = average_precision_score(y_test, p)
                ax.plot(rc, pr, label=f"{LABELFMT[name]} (AP={ap:.3f})", **sty)
        if kind == "roc":
            ax.plot([0, 1], [0, 1], "k--", alpha=0.4, label="No-skill")
            ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate")
            ax.set_title("ROC curves — held-out test month")
        else:
            ax.axhline(y_test.mean(), ls="--", color="k", alpha=0.4,
                       label=f"No-skill ({y_test.mean():.4f})")
            ax.set_xlabel("Recall"); ax.set_ylabel("Precision")
            ax.set_title("Precision–Recall curves — test (more informative than ROC under 27:1 imbalance)")
        ax.legend(loc="lower left" if kind == "pr" else "lower right", fontsize=8, ncol=1)
        fig.tight_layout(); fig.savefig(out / f"fig_{kind}_curves.png"); plt.close(fig)

    # ── Figure 4.5: feature importance (lgbm_hard, gain, aggregated to raw) ──
    if "lgbm_hard" in scored:
        bst = scored["lgbm_hard"]["art"]["model"]
        g = pd.Series(bst.feature_importance("gain"),
                      index=[to_raw(n, full_cols) for n in bst.feature_name()])
        g = (g.groupby(level=0).sum().sort_values(ascending=False).head(15))
        g = (g / g.sum() * 100).iloc[::-1]
        fig, ax = plt.subplots(figsize=(7.5, 6))
        ax.barh(g.index, g.values, color="#55A868")
        ax.set_xlabel("Gain share (%)")
        ax.set_title("Feature importance — LightGBM · HARD (top 15, gain)")
        for i, v in enumerate(g.values):
            ax.text(v, i, f" {v:.1f}%", va="center", fontsize=9)
        fig.tight_layout(); fig.savefig(out / "fig_feature_importance.png"); plt.close(fig)

    # ── Figure 4.6: headline metric comparison (all 3 GBDTs + LR × FULL/HARD) ──
    if not mt.empty:
        present = [c for c in CURVE if c in set(mt.model)]
        mm = mt.set_index("model").reindex(present)
        metrics = ["pr_auc", "roc_auc", "recall", "f1", "mcc"]
        x = np.arange(len(mm)); w = 0.15
        fig, ax = plt.subplots(figsize=(14, 6))
        for i, m in enumerate(metrics):
            ax.bar(x + (i - 2) * w, mm[m], w, label=m.upper().replace("_", "-"))
        ax.set_xticks(x, [LABELFMT.get(k, k) for k in mm.index], rotation=20, ha="right")
        ax.set_ylabel("Score (test)"); ax.set_ylim(0, 1.15)
        ax.set_title("Model comparison — headline metrics, three GBDTs + Logistic Regression (held-out test)")
        ax.legend(ncol=5, fontsize=9, loc="upper center")
        fig.tight_layout(); fig.savefig(out / "fig_model_comparison.png"); plt.close(fig)

    # ── Figure 4.7: imbalance-method comparison (from saved JSON; no scoring) ──
    rep = MODEL_DIR / "evaluate_imbalance_report.json"
    if rep.exists():
        d = pd.DataFrame(json.loads(rep.read_text())["metrics"])
        d = d[d.algo == "lgbm"]
        order = ["cost_sensitive", "undersample", "oversample", "SMOTE"]
        piv = d.pivot_table(index="method", columns="contract", values="pr_auc").reindex(order)
        x = np.arange(len(piv)); w = 0.38
        fig, ax = plt.subplots(figsize=(8, 5))
        ax.bar(x - w/2, piv["full"], w, label="FULL", color="#4C72B0")
        ax.bar(x + w/2, piv["hard"], w, label="HARD", color="#C44E52")
        ax.set_xticks(x, order, rotation=10); ax.set_ylim(0.8, 0.96)
        ax.set_ylabel("Test PR-AUC (LightGBM)")
        ax.set_title("Class-imbalance strategy comparison — test PR-AUC")
        for i in range(len(piv)):
            ax.text(i - w/2, piv["full"].iloc[i], f"{piv['full'].iloc[i]:.3f}", ha="center", va="bottom", fontsize=8)
            ax.text(i + w/2, piv["hard"].iloc[i], f"{piv['hard'].iloc[i]:.3f}", ha="center", va="bottom", fontsize=8)
        ax.legend(); fig.tight_layout(); fig.savefig(out / "fig_imbalance_methods.png"); plt.close(fig)

    # ── Figure 4.8: three-GBDT × four-strategy comparison (Table 4.2; from JSON) ──
    if rep.exists():
        d = pd.DataFrame(json.loads(rep.read_text())["metrics"])
        order = ["cost_sensitive", "undersample", "oversample", "SMOTE"]
        algos = ["lgbm", "xgb", "catboost"]
        algo_lab = {"lgbm": "LightGBM", "xgb": "XGBoost", "catboost": "CatBoost"}
        colors = {"lgbm": "#4C72B0", "xgb": "#DD8452", "catboost": "#55A868"}
        fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), sharey=True)
        for ax, contract in zip(axes, ("full", "hard")):
            sub = (d[d.contract == contract]
                   .pivot_table(index="method", columns="algo", values="pr_auc")
                   .reindex(order))
            x = np.arange(len(order)); w = 0.26
            for i, al in enumerate(algos):
                if al not in sub.columns:
                    continue
                vals = sub[al].to_numpy()
                ax.bar(x + (i - 1) * w, vals, w, label=algo_lab[al], color=colors[al])
                for xi, v in zip(x, vals):
                    if np.isfinite(v):
                        ax.text(xi + (i - 1) * w, v, f"{v:.3f}", ha="center",
                                va="bottom", fontsize=7, rotation=90)
            ax.set_xticks(x, order, rotation=12)
            ax.set_title(f"{contract.upper()} contract")
            ax.set_ylim(0.83, 0.96)
        axes[0].set_ylabel("Test PR-AUC")
        axes[1].legend(title="GBDT", fontsize=9, loc="upper left")
        fig.suptitle("Gradient-boosting algorithm comparison across imbalance strategies "
                     "— held-out test PR-AUC")
        fig.tight_layout(); fig.savefig(out / "fig_gbdt_comparison.png"); plt.close(fig)

    print(f"\nDONE — figures + metrics_table.csv written to {out}")


if __name__ == "__main__":
    main()
