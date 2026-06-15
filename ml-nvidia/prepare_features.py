"""
ml/prepare_features.py
======================
Build the FULL and HARD feature sets from the clean `tx_base` table, per the
ratified contracts in HANDOFF.md §7. Runs entirely in DuckDB (out-of-core,
scales to 22M rows). Writes one feature table `tx_features` into ml/data/eda.duckdb
plus a `feature_manifest.json` that train.py reads to pick FULL vs HARD columns.

TWO CONTRACTS (same rows, different columns):
  • HARD = realistic signal only (amount/geo/velocity/age + ratified categoricals).
  • FULL = HARD + the generator GIVEAWAYS (is_new_device, channel, receiver_*, income, ...).
  HARD shares NO column with the giveaways — asserted below.

LEAKAGE SAFETY:
  • Velocity/sequence features use ONLY each card's PAST transactions
    (RANGE window framed to the prior interval, EXCLUDE CURRENT ROW). A card's
    cross-split past is fine (causal at scoring time); future rows are never used.
  • fraud_scenario / tx_id / is_fraud are NEVER features (kept only as meta/label).
  • Identity columns (device_id, *_card_id, *_user_id, merchant_id) are never raw
    features — only the causal per-card aggregates above use sender_card_id.

DuckDB 1.5.3 NOTE: do NOT use `SELECT * EXCLUDE (...)` over a star with a computed
column (it misaligns data — see HANDOFF.md §5). This script uses explicit columns.

PREREQUISITE:  python ml/prepare_base.py   (builds tx_base)
RUN:           python ml/prepare_features.py
"""

# %% ── 0. Config & connect ──────────────────────────────────────────────────
from __future__ import annotations
import argparse
import sys
import json
from pathlib import Path

_ap = argparse.ArgumentParser(description="Build FULL/HARD features from a base table.")
_ap.add_argument("--source", default="tx_base",
                 help="input table: tx_base (default) or tx_real (realistic rewrite)")
_args = _ap.parse_args()
SRC    = _args.source
SUFFIX = "" if SRC == "tx_base" else "_real" if SRC == "tx_real" else f"_{SRC}"
FEAT   = f"tx_features{SUFFIX}"

ROOT     = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "ml" / "data"
OUT_DIR  = ROOT / "ml" / "eda_outputs"
DB_PATH  = DATA_DIR / "eda.duckdb"
MANIFEST = DATA_DIR / f"feature_manifest{SUFFIX}.json"
PARQUET_DIR  = DATA_DIR / f"features{SUFFIX}"
MEMORY_LIMIT = "8GB"          # GB10 has plenty; DuckDB still spills if needed
EXPORT_PARQUET = True         # write ml/data/features*/ partitioned by split

if not DB_PATH.exists():
    sys.exit(f"{DB_PATH} not found. Run ml/prepare_base.py first.")
try:
    import duckdb
except ModuleNotFoundError:
    sys.exit("Missing dependency. Run:  pip install duckdb")

con = duckdb.connect(str(DB_PATH))
(OUT_DIR / ".duckdb_tmp").mkdir(parents=True, exist_ok=True)
con.execute(f"SET memory_limit='{MEMORY_LIMIT}'")
con.execute(f"SET temp_directory='{(OUT_DIR / '.duckdb_tmp')}'")
con.execute("PRAGMA enable_progress_bar=true")

if not con.execute(f"SELECT count(*) FROM information_schema.tables WHERE table_name='{SRC}'").fetchone()[0]:
    con.close(); sys.exit(f"Table `{SRC}` missing. Run ml/prepare_base.py (or make_realistic.py) first.")
# region_centroid is created by eda_overview.py; ensure it exists for the geo join.
con.execute("CREATE TABLE IF NOT EXISTS region_centroid(region VARCHAR, hlat DOUBLE, hlon DOUBLE)")
if con.execute("SELECT count(*) FROM region_centroid").fetchone()[0] == 0:
    con.execute("""INSERT INTO region_centroid VALUES
        ('Tashkent',41.2995,69.2401),('Samarkand',39.6547,66.9597),('Fergana',40.3842,71.7843),
        ('Namangan',41.0011,71.6722),('Andijan',40.7821,72.3442),('Bukhara',39.7681,64.4556),
        ('Kashkadarya',38.8600,65.7900),('Surkhandarya',37.9400,67.5600),('Khorezm',41.5222,60.6166),
        ('Navoi',40.0840,65.3792),('Syrdarya',40.8397,68.6663),('Jizzakh',40.1158,67.8422),
        ('Karakalpakstan',43.7662,59.6773)""")


# %% ── 1. Build tx_features (all features in one pass) ──────────────────────
print(f"Building {FEAT} (window/velocity pass over {SRC})...")
con.execute(f"DROP TABLE IF EXISTS {FEAT}")
con.execute(f"""
CREATE TABLE {FEAT} AS
WITH b AS (
    SELECT
        t.*,
        TRY_CAST(split_part(t.lat_long, ',', 1) AS DOUBLE) AS _lat,
        TRY_CAST(split_part(t.lat_long, ',', 2) AS DOUBLE) AS _lon,
        6371.0 * 2 * asin(sqrt(
            power(sin(radians((rc.hlat - TRY_CAST(split_part(t.lat_long, ',', 1) AS DOUBLE))/2)), 2) +
            cos(radians(TRY_CAST(split_part(t.lat_long, ',', 1) AS DOUBLE))) * cos(radians(rc.hlat)) *
            power(sin(radians((rc.hlon - TRY_CAST(split_part(t.lat_long, ',', 2) AS DOUBLE))/2)), 2)
        )) AS dist_km
    FROM {SRC} t
    LEFT JOIN region_centroid rc ON rc.region = t.sender_region
)
SELECT
    -- ── meta / label (NEVER features) ──
    tx_id,
    split,
    CAST(is_fraud AS INT)                                              AS is_fraud,
    fraud_scenario,

    -- ══ HARD-safe: amount / money ══
    amount_uzs,
    ln(1 + greatest(amount_uzs, 0))                                   AS log1p_amount,
    CAST(amount_uzs < 100      AS INT)                                AS is_probe,
    CAST(amount_uzs = 0        AS INT)                                AS is_zero,
    CAST(amount_uzs > 0 AND (CAST(amount_uzs AS BIGINT) % 1000000) = 0 AS INT) AS amount_round_1m,
    CAST(abs(amount_uzs -  5000000) <= 50000 AS INT)                  AS near_5m,
    CAST(abs(amount_uzs - 10000000) <= 50000 AS INT)                  AS near_10m,
    CAST(amount_uzs > 7000000  AS INT)                                AS over_legit_cap,

    -- ══ HARD-safe: temporal (ts only — no aggregation) ══
    hour(ts)                                                          AS hour,
    sin(2*pi()*hour(ts)/24.0)                                         AS hour_sin,
    cos(2*pi()*hour(ts)/24.0)                                         AS hour_cos,
    CAST(hour(ts) < 5 OR hour(ts) >= 23 AS INT)                       AS is_night,
    dayofweek(ts)                                                     AS day_of_week,   -- 0=Sun..6=Sat
    CAST(dayofweek(ts) IN (0, 6) AS INT)                              AS is_weekend,

    -- ══ HARD-safe: geo ══
    dist_km                                                          AS distance_from_home_km,
    CAST(dist_km > 100 AS INT)                                       AS far_100,
    CAST(dist_km > 500 AS INT)                                       AS far_500,

    -- ══ HARD-safe: velocity / sequence — SENDER CARD, causal (past only) ══
    coalesce(count(*)        OVER w1h,  0)                           AS card_tx_count_1h,
    coalesce(count(*)        OVER w24h, 0)                           AS card_tx_count_24h,
    coalesce(sum(amount_uzs) OVER w1h,  0)                           AS card_amt_sum_1h,
    coalesce(sum(amount_uzs) OVER w24h, 0)                           AS card_amt_sum_24h,
    date_diff('second',
              lag(ts) OVER (PARTITION BY sender_card_id ORDER BY ts, tx_id), ts) AS card_secs_since_last_tx,
    coalesce(count(*)        OVER wamt, 0)                           AS card_same_amount_count_24h,

    -- ══ HARD-safe: card / user attributes ══
    greatest(0, date_diff('day',  sender_card_created_at, ts))      AS card_age_days,
    CAST(date_diff('day', sender_card_created_at, ts) < 7 AS INT)   AS card_new_account,
    greatest(0, date_diff('year', sender_birth_date, ts))           AS user_age_years,
    CAST(date_diff('year', sender_birth_date, ts) >= 60 AS INT)     AS user_is_senior,
    CAST(sender_is_virtual AS INT)                                  AS sender_is_virtual,
    greatest(0, date_diff('day', sender_registration_date, ts))     AS account_tenure_days,

    -- ══ HARD-safe: categoricals (ratified) — kept as values; one-hot in train.py ══
    sender_region,
    sender_card_type,
    sender_gender,
    sender_bank_mfo,
    CAST(merchant_mcc AS VARCHAR)                                    AS merchant_mcc,
    CASE WHEN merchant_id IS NULL THEN 'no_merchant'
         WHEN merchant_is_online THEN 'online' ELSE 'offline' END   AS merchant_online_state,

    -- ══ GIVEAWAYS — FULL only (excluded from HARD) ══
    CAST(is_new_device AS INT)                                      AS is_new_device,
    session_duration,
    CAST(session_duration IS NOT NULL AND session_duration < 5 AS INT) AS short_session,
    CAST(status = 'Failed' AS INT)                                  AS is_failed,
    channel,
    CAST(description IS NOT NULL AS INT)                            AS has_description,
    CAST(lower(coalesce(description,'')) LIKE '%qarz%'   AS INT)    AS desc_qarz,
    CAST(lower(coalesce(description,'')) LIKE '%yordam%' AS INT)    AS desc_yordam,
    CAST(receiver_card_id IS NOT NULL AS INT)                      AS has_receiver,
    CAST(merchant_id      IS NOT NULL AS INT)                      AS has_merchant,
    CAST(receiver_is_virtual AS INT)                               AS receiver_is_virtual,
    greatest(0, date_diff('day', receiver_card_created_at, ts))    AS receiver_age_days,
    sender_monthly_income,
    CAST(abs(sender_monthly_income - 29500000) <= 1000 AS INT)     AS income_at_cap,
    amount_uzs / NULLIF(sender_monthly_income, 0)                  AS amount_to_income,
    receiver_card_type
FROM b
WINDOW
    w1h  AS (PARTITION BY sender_card_id ORDER BY ts
             RANGE BETWEEN INTERVAL '1 hour'   PRECEDING AND CURRENT ROW EXCLUDE CURRENT ROW),
    w24h AS (PARTITION BY sender_card_id ORDER BY ts
             RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW EXCLUDE CURRENT ROW),
    wamt AS (PARTITION BY sender_card_id, amount_uzs ORDER BY ts
             RANGE BETWEEN INTERVAL '24 hours' PRECEDING AND CURRENT ROW EXCLUDE CURRENT ROW)
""")
n_feat = con.execute(f"SELECT count(*) FROM {FEAT}").fetchone()[0]
print(f"{FEAT} built: {n_feat:,} rows.")


# %% ── 2. Column contracts + integrity asserts ──────────────────────────────
META    = ["tx_id", "split", "fraud_scenario"]   # NOT features
LABEL   = "is_fraud"

HARD_NUMERIC = [
    "amount_uzs", "log1p_amount", "is_probe", "is_zero", "amount_round_1m",
    "near_5m", "near_10m", "over_legit_cap",
    "hour", "hour_sin", "hour_cos", "is_night", "day_of_week", "is_weekend",
    "distance_from_home_km", "far_100", "far_500",
    "card_tx_count_1h", "card_tx_count_24h", "card_amt_sum_1h", "card_amt_sum_24h",
    "card_secs_since_last_tx", "card_same_amount_count_24h",
    "card_age_days", "card_new_account", "user_age_years", "user_is_senior",
    "sender_is_virtual", "account_tenure_days",
]
HARD_CATEGORICAL = [
    "sender_region", "sender_card_type", "sender_gender",
    "sender_bank_mfo", "merchant_mcc", "merchant_online_state",
]
GIVEAWAY_NUMERIC = [
    "is_new_device", "session_duration", "short_session", "is_failed",
    "has_description", "desc_qarz", "desc_yordam", "has_receiver", "has_merchant",
    "receiver_is_virtual", "receiver_age_days",
    "sender_monthly_income", "income_at_cap", "amount_to_income",
]
GIVEAWAY_CATEGORICAL = ["channel", "receiver_card_type"]

HARD_FEATURES = HARD_NUMERIC + HARD_CATEGORICAL
GIVEAWAYS     = GIVEAWAY_NUMERIC + GIVEAWAY_CATEGORICAL
FULL_FEATURES = HARD_FEATURES + GIVEAWAYS
CATEGORICAL   = HARD_CATEGORICAL + GIVEAWAY_CATEGORICAL

# (a) HARD must share NO column with the giveaways.
overlap = set(HARD_FEATURES) & set(GIVEAWAYS)
assert not overlap, f"ABORT: HARD contains giveaway columns: {overlap}"
# (b) label / meta must never be in a feature list.
forbidden = {LABEL, *META}
assert not (forbidden & set(FULL_FEATURES)), f"ABORT: label/meta leaked into features: {forbidden & set(FULL_FEATURES)}"
# (c) every declared column must actually exist in the table (no typos).
actual = {r[0] for r in con.execute(
    f"SELECT column_name FROM information_schema.columns WHERE table_name='{FEAT}'").fetchall()}
declared = set(FULL_FEATURES) | forbidden
missing = declared - actual
assert not missing, f"ABORT: declared columns missing from tx_features: {missing}"
# (d) no stray/unaccounted columns in the table.
extra = actual - declared
assert not extra, f"ABORT: tx_features has unaccounted columns: {extra}"
print(f"  contracts OK — HARD={len(HARD_FEATURES)} feats, FULL={len(FULL_FEATURES)} feats, "
      f"{len(CATEGORICAL)} categorical; HARD∩giveaways=∅.")


# %% ── 3. Write manifest ─────────────────────────────────────────────────────
manifest = {
    "table": FEAT,
    "source_table": SRC,
    "db_path": "ml/data/eda.duckdb",
    "label": LABEL,
    "meta": META,
    "split_col": "split",
    "eval_group_col": "fraud_scenario",
    "hard_features": HARD_FEATURES,
    "full_features": FULL_FEATURES,
    "giveaways_full_only": GIVEAWAYS,
    "categorical_features": CATEGORICAL,
    "numeric_features": HARD_NUMERIC + GIVEAWAY_NUMERIC,
    "notes": "HARD excludes all giveaways. Velocity features are causal (past-only). "
             "merchant_mcc kept in HARD by user choice — watch its importance.",
}
MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print(f"  manifest -> {MANIFEST}")


# %% ── 4. Sanity summary (per split + leakage spot-checks) ──────────────────
import pandas as pd
pd.set_option("display.width", 200)
pd.set_option("display.float_format", lambda v: f"{v:,.4f}")

per_split = con.execute(f"""
    SELECT split, count(*) AS n, sum(is_fraud) AS fraud_n,
           round(100.0*avg(is_fraud), 4) AS fraud_rate_pct,
           round(100.0*avg(CASE WHEN card_secs_since_last_tx IS NULL THEN 1 ELSE 0 END), 2) AS pct_first_tx_for_card,
           round(avg(card_tx_count_24h), 3) AS mean_card_tx_24h,
           round(avg(distance_from_home_km), 1) AS mean_dist_km
    FROM {FEAT} GROUP BY split ORDER BY min(split)
""").df()
print("\n── Per-split feature sanity ──")
print(per_split.to_string(index=False))
print(f"\nDONE. Feature table = `{FEAT}` in eda.duckdb; column lists in {MANIFEST.name}.")
print("FULL and HARD models both read tx_features and select columns via the manifest.")

# %% ── 5. Optional Parquet export (partitioned by split) ────────────────────
if EXPORT_PARQUET:
    PARQUET_DIR.mkdir(parents=True, exist_ok=True)
    print(f"\nWriting Parquet -> {PARQUET_DIR} (partitioned by split)...")
    con.execute(f"""
        COPY {FEAT} TO '{PARQUET_DIR.as_posix()}'
        (FORMAT PARQUET, PARTITION_BY (split), OVERWRITE_OR_IGNORE)
    """)
    print("  Parquet export complete.")
con.close()
