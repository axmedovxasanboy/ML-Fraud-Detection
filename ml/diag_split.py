"""
ml/diag_split.py
================
One-shot diagnostic for the all-zeros scenario x split table. It sidesteps the
CASE expression entirely (long-form GROUP BY) and reports the actual type and
values stored in tx_base.split.

NOTE: this script asks you NOTHING — it only prints headings then runs two
queries. Each "===" heading is followed by a table once the scan finishes
(a few seconds over 22M rows). Just let it run and paste both tables back.
"""
from __future__ import annotations
import sys
from pathlib import Path

ROOT    = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "ml" / "data" / "eda.duckdb"
try:
    import duckdb
except ModuleNotFoundError:
    sys.exit("pip install duckdb")
import pandas as pd
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 40)

# Read-only: this cannot modify the DB and won't be blocked by/​block anything.
con = duckdb.connect(str(DB_PATH), read_only=True)
con.execute("SET memory_limit='4GB'")

print("=== 1) What does tx_base.split actually contain? (value, type, rows, fraud) ===", flush=True)
print("    scanning tx_base ... (a few seconds, NOT waiting for input)", flush=True)
df1 = con.execute("""
    SELECT split, typeof(split) AS type, count(*) AS n,
           sum(CAST(is_fraud AS INT)) AS fraud_n
    FROM tx_base GROUP BY split, typeof(split) ORDER BY n DESC
""").df()
print(df1.to_string(index=False), flush=True)

print("\n=== 2) Fraud scenario x split (long form, NO CASE) — the real coverage ===", flush=True)
print("    scanning tx_base ... (a few seconds, NOT waiting for input)", flush=True)
df2 = con.execute("""
    SELECT fraud_scenario, split, count(*) AS fraud_n
    FROM tx_base WHERE is_fraud
    GROUP BY fraud_scenario, split
    ORDER BY fraud_scenario, split
""").df()
print(df2.to_string(index=False), flush=True)

con.close()
print("\nDONE — paste both tables back.", flush=True)
