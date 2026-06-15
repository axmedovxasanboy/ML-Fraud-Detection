"""
ml/export_demo_sample.py
========================
Export a SMALL, self-contained slice of the held-out TEST month for the
frontend/backend demo, so the application can score live transactions WITHOUT
the 15 GB eda.duckdb. Run this ONCE on the machine that still has eda.duckdb
(the NVIDIA box) BEFORE copying the project to your local computer.

Output -> ml/data/demo_sample.parquet        (~100k test rows: raw FULL features
          + is_fraud + fraud_scenario; preserves the real ~3.46% fraud rate)
          ml/data/demo_sample_preview.csv     (first 300 rows, human-readable)

The exported columns are the FULL feature set (a superset of HARD), so the same
file feeds both the HARD and FULL models. Read-only on the database.

RUN:  python ml/export_demo_sample.py                # 100k rows
      python ml/export_demo_sample.py --rows 50000   # smaller
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "ml" / "data"
DB   = DATA / "eda.duckdb"


def main():
    ap = argparse.ArgumentParser(description="Export a small demo sample for the app.")
    ap.add_argument("--rows", type=int, default=100_000)
    ap.add_argument("--split", default="test", choices=["train", "val", "test"])
    ap.add_argument("--manifest", default="feature_manifest_real.json")
    a = ap.parse_args()

    mf = json.loads((DATA / a.manifest).read_text())
    table, label = mf["table"], mf["label"]
    meta = [c for c in mf.get("meta", []) if c != "split"]      # tx_id, fraud_scenario
    cols = mf["full_features"] + [label] + meta
    sel = ", ".join(f'"{c}"' for c in cols)

    con = duckdb.connect(str(DB), read_only=True)
    base = f"SELECT {sel} FROM {table} WHERE split = '{a.split}'"
    # reservoir-sample the FILTERED subquery (same pattern as train.load_split)
    q = f"SELECT * FROM ({base}) USING SAMPLE reservoir({a.rows} ROWS) REPEATABLE (42)"
    df = con.execute(q).df()
    con.close()

    out_pq = DATA / "demo_sample.parquet"
    df.to_parquet(out_pq, index=False)
    df.head(300).to_csv(DATA / "demo_sample_preview.csv", index=False)

    n_fraud = int(df[label].sum())
    print(f"wrote {out_pq}")
    print(f"  rows={len(df):,}  fraud={n_fraud:,} ({n_fraud/max(len(df),1):.2%})  "
          f"cols={len(df.columns)}  (~{out_pq.stat().st_size/1e6:.1f} MB)")
    print(f"wrote {DATA/'demo_sample_preview.csv'} (300-row human-readable preview)")


if __name__ == "__main__":
    main()
