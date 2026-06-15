"""
ml/prepare_base.py
==================
Build the clean, modeling-ready base table from the raw EDA load — the single
source every later feature-engineering / training step reads from.

WHAT IT DOES (and, just as important, what it does NOT do):
    * Reuses the already-loaded, type-normalized `tx` table inside
      ml/data/eda.duckdb (built by eda_overview.py). It does NOT re-read the
      8 GB CSV — runs in seconds.
    * Creates a NEW table `tx_base` that:
        1. DROPS the 29,088 anomalous "2026-05" rows (0 fraud, 0 income — a
           degenerate placeholder batch outside the 2024 simulation window).
        2. Keeps every other column exactly as-is (faithful clean copy).
        3. Stamps a leakage-free TEMPORAL `split` column (train/val/test).
    * NON-DESTRUCTIVE: the raw CSV and the raw `tx` table are left untouched.
      To undo:  DROP TABLE tx_base;   (the raw data is still there.)

WHY a temporal split (not random):
    Fraud detection is deployed forward in time — you train on the past and
    score the future. A random split leaks future patterns into training and
    inflates the score. All real data is 2024 and the monthly fraud rate is
    stable (3.44–3.67%), so a within-2024 time split is safe and honest.

HOW TO RUN:
    python ml/prepare_base.py
    # Reads ml/data/eda.duckdb, writes table tx_base into the same file,
    # prints sanity checks. Optionally exports Parquet (see EXPORT_PARQUET).

AFTER IT RUNS, eyeball the printout:
    * removed == 29,088 and removed_fraud == 0      (only the junk batch went)
    * fraud_rate is ~3.5% in train AND val AND test (split didn't distort it)
    * every rare scenario has a usable count in val & test (no starvation)
"""

# %% ── 0. Config ────────────────────────────────────────────────────────────
from __future__ import annotations
import sys
from pathlib import Path

ROOT     = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "ml" / "data"
OUT_DIR  = ROOT / "ml" / "eda_outputs"        # reuse the same temp dir
DB_PATH  = DATA_DIR / "eda.duckdb"

MEMORY_LIMIT = "4GB"                           # DuckDB RAM ceiling (spills to disk)

# Temporal split boundaries (half-open intervals [lo, hi)). All data is 2024.
#   train : Jan–Sep 2024   (~74%)
#   val   : Oct 2024       (~9%)   -> early stopping / threshold + cutoff tuning
#   test  : Nov–Dec 2024   (~17%)  -> touched ONCE, for the final number
TRAIN_LO, TRAIN_HI = "2024-01-01", "2024-10-01"
VAL_LO,   VAL_HI   = "2024-10-01", "2024-11-01"
TEST_LO,  TEST_HI  = "2024-11-01", "2025-01-01"

# Everything at/after this instant is the anomalous batch -> dropped.
CUTOFF = "2025-01-01"

# Drop exact logical-duplicate rows: same (sender_card_id, amount_uzs, ts) with a
# different tx_id. Verified 52 groups / 104 rows, all fraud — a generator
# double-insert artifact (two identical events at the same second is implausible).
# Keeps the lowest tx_id of each group. Set False to keep them.
DEDUP_LOGICAL = True

EXPORT_PARQUET = False          # True -> also write ml/data/base/ (split=*/...)
PARQUET_DIR    = DATA_DIR / "base"

if not DB_PATH.exists():
    sys.exit(f"{DB_PATH} not found. Run ml/eda_overview.py first to build it.")

try:
    import duckdb
except ModuleNotFoundError:
    sys.exit("Missing dependency. Run:  pip install duckdb")

import pandas as pd
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 60)
pd.set_option("display.float_format", lambda v: f"{v:,.4f}")


# %% ── 1. Connect & guard ───────────────────────────────────────────────────
con = duckdb.connect(str(DB_PATH))
(OUT_DIR / ".duckdb_tmp").mkdir(parents=True, exist_ok=True)
con.execute(f"SET memory_limit='{MEMORY_LIMIT}'")
con.execute(f"SET temp_directory='{(OUT_DIR / '.duckdb_tmp')}'")
con.execute("PRAGMA enable_progress_bar=true")

_have_tx = con.execute(
    "SELECT count(*) FROM information_schema.tables WHERE table_name='tx'"
).fetchone()[0]
if not _have_tx:
    con.close()
    sys.exit("Raw table `tx` is missing from eda.duckdb. Run ml/eda_overview.py first.")

def q(sql: str) -> pd.DataFrame:
    return con.execute(sql).df()

n_raw       = int(q("SELECT count(*) n FROM tx").n.iloc[0])
n_raw_fraud = int(q("SELECT count(*) n FROM tx WHERE is_fraud").n.iloc[0])
print(f"Raw  tx : {n_raw:,} rows ({n_raw_fraud:,} fraud)")


# %% ── 2. Build the clean, split-stamped base table ─────────────────────────
# Safe by construction: keep only 2024 rows; CASE assigns each to a split;
# optionally drop exact logical duplicates (same card+amount+ts, diff tx_id).
con.execute("DROP TABLE IF EXISTS tx_base")

_split_case = f"""
        CASE
            WHEN ts >= TIMESTAMP '{TRAIN_LO}' AND ts < TIMESTAMP '{TRAIN_HI}' THEN 'train'
            WHEN ts >= TIMESTAMP '{VAL_LO}'   AND ts < TIMESTAMP '{VAL_HI}'   THEN 'val'
            WHEN ts >= TIMESTAMP '{TEST_LO}'  AND ts < TIMESTAMP '{TEST_HI}'  THEN 'test'
        END AS split"""
_window = f"WHERE ts >= TIMESTAMP '{TRAIN_LO}' AND ts < TIMESTAMP '{CUTOFF}'"

if DEDUP_LOGICAL:
    # QUALIFY (not a CTE + `SELECT * EXCLUDE (_rn)`) is deliberate: DuckDB 1.5.3
    # has a bug where `* EXCLUDE` over a star that contains a COMPUTED column
    # (our CASE `split`) misaligns that column — it ends up holding `ts`.
    # QUALIFY dedups in one pass AND assigns split correctly. (Verified: V5.)
    con.execute(f"""
        CREATE TABLE tx_base AS
        SELECT *, {_split_case}
        FROM tx
        {_window}
        QUALIFY row_number() OVER (
            PARTITION BY sender_card_id, amount_uzs, ts ORDER BY tx_id
        ) = 1
    """)
else:
    con.execute(f"""
        CREATE TABLE tx_base AS
        SELECT *, {_split_case}
        FROM tx
        {_window}
    """)

# Row accounting: separate the 2026-batch drop from the logical-dedup drop.
n_win        = int(q(f"SELECT count(*) n FROM tx {_window}").n.iloc[0])
n_win_fraud  = int(q(f"SELECT count(*) n FROM tx {_window} AND is_fraud").n.iloc[0])
n_base       = int(q("SELECT count(*) n FROM tx_base").n.iloc[0])
n_base_fraud = int(q("SELECT count(*) n FROM tx_base WHERE is_fraud").n.iloc[0])

dropped_2026       = n_raw - n_win
dropped_2026_fraud = n_raw_fraud - n_win_fraud
dropped_dups       = n_win - n_base
dropped_dups_fraud = n_win_fraud - n_base_fraud

print("\n── Cleanup result ───────────────────────────────────────────────")
print(f"  base table   : {n_base:,} rows ({n_base_fraud:,} fraud)")
print(f"  dropped 2026 : {dropped_2026:,} rows ({dropped_2026_fraud:,} fraud)   <-- expect 29,088 / 0 fraud")
print(f"  dropped dups : {dropped_dups:,} rows ({dropped_dups_fraud:,} fraud)   <-- expect ~104 / all fraud (artifact)")

# Hard guards: stop loudly if anything unexpected happened.
assert dropped_2026_fraud == 0, f"ABORT: dropping the 2026 batch deleted {dropped_2026_fraud} fraud labels!"
assert dropped_dups <= max(1000, n_base * 0.001), \
    f"ABORT: dedup removed {dropped_dups:,} rows — far more than the expected handful; investigate before trusting."
stray = int(q(f"SELECT count(*) n FROM tx_base WHERE ts >= TIMESTAMP '{CUTOFF}'").n.iloc[0])
assert stray == 0, f"ABORT: {stray} post-2024 rows survived the filter."
unassigned = int(q("SELECT count(*) n FROM tx_base WHERE split IS NULL").n.iloc[0])
assert unassigned == 0, f"ABORT: {unassigned} rows fell outside every split window."
bad_split = int(q("SELECT count(*) n FROM tx_base WHERE split NOT IN ('train','val','test')").n.iloc[0])
assert bad_split == 0, f"ABORT: {bad_split} rows have split outside train/val/test (column corruption?)."
print("  guards : OK (2026 batch dropped without losing fraud; dedup tiny; no stray rows; split in train/val/test)")


# %% ── 3. Split sanity — sizes + fraud-rate stability ───────────────────────
split_summary = q("""
    SELECT split,
           count(*)                                   AS n,
           sum(CAST(is_fraud AS INT))                 AS fraud_n,
           round(100.0*avg(CAST(is_fraud AS INT)), 4) AS fraud_rate_pct,
           min(ts)                                    AS first_ts,
           max(ts)                                    AS last_ts
    FROM tx_base GROUP BY split
    ORDER BY first_ts
""")
print("\n── Temporal split ───────────────────────────────────────────────")
print(split_summary.to_string(index=False))
print("  (fraud_rate_pct should be ~3.5% in all three — confirms no time distortion)")


# %% ── 4. Rare-scenario coverage per split (the starvation check) ───────────
# If a rare attack type lands almost entirely in train, val/test can't measure
# recall on it. This table is how we DECIDE whether the time split is viable
# for the tiny scenarios — or whether to widen val/test.
scen_by_split = q("""
    SELECT fraud_scenario,
           sum(CASE WHEN split='train' THEN 1 ELSE 0 END) AS train,
           sum(CASE WHEN split='val'   THEN 1 ELSE 0 END) AS val,
           sum(CASE WHEN split='test'  THEN 1 ELSE 0 END) AS test,
           count(*)                                       AS total
    FROM tx_base WHERE is_fraud
    GROUP BY fraud_scenario
    ORDER BY total DESC
""")
print("\n── Fraud scenario × split (watch the rare ones in val/test) ──────")
print(scen_by_split.to_string(index=False))
scen_by_split.to_csv(OUT_DIR / "scenario_by_split.csv", index=False)
split_summary.to_csv(OUT_DIR / "split_summary.csv", index=False)
print(f"\n  saved: {OUT_DIR/'split_summary.csv'}")
print(f"  saved: {OUT_DIR/'scenario_by_split.csv'}")


# %% ── 5. Optional Parquet export (portable, partitioned by split) ──────────
if EXPORT_PARQUET:
    PARQUET_DIR.mkdir(parents=True, exist_ok=True)
    print(f"\nWriting Parquet (partitioned by split) -> {PARQUET_DIR} ...")
    con.execute(f"""
        COPY tx_base TO '{PARQUET_DIR.as_posix()}'
        (FORMAT PARQUET, PARTITION_BY (split), OVERWRITE_OR_IGNORE)
    """)
    print("  Parquet export complete.")
else:
    print("\n(Parquet export skipped — set EXPORT_PARQUET=True if you want it.)")

print("\nDONE. Clean modeling table = `tx_base` inside ml/data/eda.duckdb.")
print("Raw `tx` and the CSV are untouched. To undo: DROP TABLE tx_base;")
con.close()
