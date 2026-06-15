"""
ml/profile_gaps.py
==================
Close the EDA gaps the completeness audit flagged — the analyses that were NOT
in eda_overview.py but must inform feature engineering. All run over the CLEAN
`tx_base` table (so 2026 junk + logical dups are already gone). Outputs are
small CSVs in ml/eda_outputs/ — hand them back to me.

WHAT IT PROFILES (and why):
    A. Entity-graph signals  — device sharing, receiver fan-in, multi-card users.
       These are the literal MECHANISM of smurfing / funneling / device rings,
       and the strongest non-giveaway signal we have. EDA only counted distinct
       entities; it never measured fan-out/fan-in or their fraud lift.
    B. Per-scenario signatures — each attack type's amount/geo/time/channel
       profile. Global fraud stats average 10 very different regimes together;
       we need each scenario's fingerprint to design features that separate them
       AFTER the deterministic giveaways are removed (hard mode).
    C. Geo giveaway check — fraud_rate across distance deciles. If a decile is
       ~0% or ~100%, distance-from-home is itself a synthetic giveaway, not a
       realistic signal, and must be treated like one.
    D. Round-number / at-cap structuring — amounts pinned to 5M/10M, income
       pinned to 29.5M. Tells us which "cap" flags to engineer.
    E. Day-of-month timing — pension-date clustering (pensioner_trap) etc.

PREREQUISITE:
    python ml/prepare_base.py      # builds tx_base first
THEN:
    python ml/profile_gaps.py
"""

# %% ── 0. Config & connect ──────────────────────────────────────────────────
from __future__ import annotations
import sys
from pathlib import Path

ROOT     = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "ml" / "data"
OUT_DIR  = ROOT / "ml" / "eda_outputs"
DB_PATH  = DATA_DIR / "eda.duckdb"
MEMORY_LIMIT = "4GB"

if not DB_PATH.exists():
    sys.exit(f"{DB_PATH} not found. Run ml/eda_overview.py then ml/prepare_base.py first.")
try:
    import duckdb
except ModuleNotFoundError:
    sys.exit("Missing dependency. Run:  pip install duckdb")
import pandas as pd
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 80)
pd.set_option("display.float_format", lambda v: f"{v:,.4f}")

con = duckdb.connect(str(DB_PATH))
(OUT_DIR / ".duckdb_tmp").mkdir(parents=True, exist_ok=True)
con.execute(f"SET memory_limit='{MEMORY_LIMIT}'")
con.execute(f"SET temp_directory='{(OUT_DIR / '.duckdb_tmp')}'")
con.execute("PRAGMA enable_progress_bar=true")

_have = con.execute(
    "SELECT count(*) FROM information_schema.tables WHERE table_name='tx_base'"
).fetchone()[0]
if not _have:
    con.close()
    sys.exit("Table `tx_base` is missing. Run ml/prepare_base.py first.")

def q(sql: str) -> pd.DataFrame:
    return con.execute(sql).df()

def save(df: pd.DataFrame, name: str, title: str):
    df.to_csv(OUT_DIR / name, index=False)
    print(f"\n=== {title} -> {name} ===")
    print(df.to_string(index=False))

# Region centroids (recreate idempotently so this script is self-contained).
con.execute("CREATE TABLE IF NOT EXISTS region_centroid(region VARCHAR, hlat DOUBLE, hlon DOUBLE)")
if con.execute("SELECT count(*) FROM region_centroid").fetchone()[0] == 0:
    con.execute("""INSERT INTO region_centroid VALUES
        ('Tashkent',41.2995,69.2401),('Samarkand',39.6547,66.9597),('Fergana',40.3842,71.7843),
        ('Namangan',41.0011,71.6722),('Andijan',40.7821,72.3442),('Bukhara',39.7681,64.4556),
        ('Kashkadarya',38.8600,65.7900),('Surkhandarya',37.9400,67.5600),('Khorezm',41.5222,60.6166),
        ('Navoi',40.0840,65.3792),('Syrdarya',40.8397,68.6663),('Jizzakh',40.1158,67.8422),
        ('Karakalpakstan',43.7662,59.6773)""")

# Derived view on the CLEAN base: ratios, time parts, parsed geo + distance.
con.execute("""
    CREATE OR REPLACE VIEW bx AS
    SELECT b.*,
        CAST(b.is_fraud AS INT)                              AS is_fraud_i,
        b.amount_uzs / NULLIF(b.sender_monthly_income, 0)    AS amount_to_income,
        hour(b.ts)                                           AS hour,
        day(b.ts)                                            AS dom,
        TRY_CAST(split_part(b.lat_long, ',', 1) AS DOUBLE)   AS lat,
        TRY_CAST(split_part(b.lat_long, ',', 2) AS DOUBLE)   AS lon,
        6371.0 * 2 * asin(sqrt(
            power(sin(radians((rc.hlat - TRY_CAST(split_part(b.lat_long, ',', 1) AS DOUBLE))/2)), 2) +
            cos(radians(TRY_CAST(split_part(b.lat_long, ',', 1) AS DOUBLE))) * cos(radians(rc.hlat)) *
            power(sin(radians((rc.hlon - TRY_CAST(split_part(b.lat_long, ',', 2) AS DOUBLE))/2)), 2)
        ))                                                   AS dist_km
    FROM tx_base b
    LEFT JOIN region_centroid rc ON rc.region = b.sender_region
""")

base_rate = float(q("SELECT avg(is_fraud_i) r FROM bx").r.iloc[0])
print(f"tx_base loaded. base fraud rate = {base_rate*100:.4f}%")


# %% ── A. Entity-graph signals ──────────────────────────────────────────────
# A1. Device sharing: how many distinct users/cards ride each device, and does
#     sharing predict fraud. (Audit found a device shared by up to 4,115 users.)
dev = q("""
    WITH d AS (
        SELECT device_id,
               count(*)                              AS n_tx,
               approx_count_distinct(sender_user_id) AS n_users,
               approx_count_distinct(sender_card_id) AS n_cards,
               avg(CAST(is_fraud AS INT))            AS fraud_rate
        FROM tx_base GROUP BY device_id
    )
    SELECT
        CASE WHEN n_users = 1 THEN '1 user'
             WHEN n_users <= 3 THEN '2-3 users'
             WHEN n_users <= 10 THEN '4-10 users'
             WHEN n_users <= 100 THEN '11-100 users'
             ELSE '100+ users' END                   AS device_sharing_bucket,
        count(*)        AS n_devices,
        sum(n_tx)       AS n_tx,
        round(avg(fraud_rate), 5) AS mean_device_fraud_rate,
        max(n_users)    AS max_users_on_one_device
    FROM d GROUP BY 1
    ORDER BY min(n_users)
""")
save(dev, "graph_device_sharing.csv", "A1. Device sharing vs fraud")

# A2. Receiver fan-in: many senders -> one receiver card = funneling/mule.
recv = q("""
    WITH r AS (
        SELECT receiver_card_id,
               count(*)                              AS n_tx,
               approx_count_distinct(sender_card_id) AS n_senders,
               sum(amount_uzs)                       AS total_in,
               avg(CAST(is_fraud AS INT))            AS fraud_rate
        FROM tx_base WHERE receiver_card_id IS NOT NULL GROUP BY receiver_card_id
    )
    SELECT
        CASE WHEN n_senders = 1 THEN '1 sender'
             WHEN n_senders <= 3 THEN '2-3 senders'
             WHEN n_senders <= 10 THEN '4-10 senders'
             WHEN n_senders <= 50 THEN '11-50 senders'
             ELSE '50+ senders' END                  AS fanin_bucket,
        count(*)        AS n_receivers,
        sum(n_tx)       AS n_tx,
        round(avg(fraud_rate), 5) AS mean_receiver_fraud_rate,
        max(n_senders)  AS max_senders_into_one_receiver
    FROM r GROUP BY 1
    ORDER BY min(n_senders)
""")
save(recv, "graph_receiver_fanin.csv", "A2. Receiver fan-in vs fraud")

# A3. Multi-card users: cards per user and the user's fraud rate.
usr = q("""
    WITH u AS (
        SELECT sender_user_id,
               approx_count_distinct(sender_card_id) AS n_cards,
               count(*)                              AS n_tx,
               avg(CAST(is_fraud AS INT))            AS fraud_rate
        FROM tx_base GROUP BY sender_user_id
    )
    SELECT n_cards, count(*) AS n_users, sum(n_tx) AS n_tx,
           round(avg(fraud_rate), 5) AS mean_user_fraud_rate
    FROM u GROUP BY n_cards ORDER BY n_cards
""")
save(usr, "graph_user_cards.csv", "A3. Cards-per-user vs fraud")


# %% ── B. Per-scenario feature signatures ───────────────────────────────────
# Each scenario's fingerprint across NON-giveaway-ish dimensions. This is how we
# confirm every scenario still has a separating signal in hard mode.
scen_sig = q("""
    SELECT
        coalesce(fraud_scenario, '(legit)')                AS scenario,
        count(*)                                           AS n,
        round(quantile_cont(amount_uzs, 0.50), 0)          AS amt_p50,
        round(quantile_cont(amount_uzs, 0.95), 0)          AS amt_p95,
        round(quantile_cont(amount_to_income, 0.50), 4)    AS amt_to_inc_p50,
        round(median(dist_km), 1)                          AS dist_km_p50,
        round(median(session_duration), 0)                 AS sess_p50,
        round(100.0*avg(CASE WHEN receiver_card_id IS NOT NULL THEN 1 ELSE 0 END), 1) AS pct_p2p,
        round(100.0*avg(CASE WHEN is_new_device THEN 1 ELSE 0 END), 1)                AS pct_new_dev,
        mode(channel)                                      AS top_channel,
        mode(hour)                                         AS top_hour,
        round(median(sender_monthly_income), 0)            AS income_p50
    FROM bx
    GROUP BY 1
    ORDER BY n DESC
""")
save(scen_sig, "scenario_signatures.csv", "B. Per-scenario feature signatures")


# %% ── C. Geo giveaway check (fraud_rate across distance deciles) ───────────
geo_dec = q("""
    WITH g AS (
        SELECT is_fraud_i, dist_km,
               ntile(10) OVER (ORDER BY dist_km) AS decile
        FROM bx WHERE dist_km IS NOT NULL
    )
    SELECT decile, count(*) AS n,
           round(min(dist_km), 1) AS lo_km, round(max(dist_km), 1) AS hi_km,
           round(avg(is_fraud_i), 5) AS fraud_rate
    FROM g GROUP BY decile ORDER BY decile
""")
save(geo_dec, "geo_distance_deciles.csv",
     "C. Distance deciles vs fraud (any ~0 or ~1 decile => geo is a giveaway)")


# %% ── D. Round-number / at-cap structuring ─────────────────────────────────
roundness = q("""
    SELECT CASE WHEN is_fraud THEN 'fraud' ELSE 'legit' END AS cls,
           count(*) AS n,
           round(100.0*avg(CASE WHEN amount_uzs > 0 AND amount_uzs % 1000000 = 0 THEN 1 ELSE 0 END), 3) AS pct_multiple_of_1M,
           round(100.0*avg(CASE WHEN abs(amount_uzs -  5000000) <= 50000 THEN 1 ELSE 0 END), 3)         AS pct_near_5M,
           round(100.0*avg(CASE WHEN abs(amount_uzs - 10000000) <= 50000 THEN 1 ELSE 0 END), 3)         AS pct_near_10M,
           round(100.0*avg(CASE WHEN amount_uzs = 0 THEN 1 ELSE 0 END), 3)                              AS pct_zero
    FROM tx_base GROUP BY is_fraud
""")
save(roundness, "amount_roundness.csv", "D1. Round-number / probe amounts by class")

income_cap = q("""
    SELECT CASE WHEN is_fraud THEN 'fraud' ELSE 'legit' END AS cls,
           count(*) AS n,
           round(100.0*avg(CASE WHEN abs(sender_monthly_income - 29500000) <= 1000 THEN 1 ELSE 0 END), 3) AS pct_at_29_5M_cap,
           round(100.0*avg(CASE WHEN sender_monthly_income = 0 THEN 1 ELSE 0 END), 3)                     AS pct_zero_income
    FROM tx_base GROUP BY is_fraud
""")
save(income_cap, "income_cap.csv", "D2. Income at-cap / zero by class")


# %% ── E. Day-of-month timing (pension-date clustering etc.) ────────────────
dom = q("""
    SELECT dom AS day_of_month, count(*) AS n,
           sum(is_fraud_i) AS fraud_n, round(avg(is_fraud_i), 5) AS fraud_rate,
           sum(CASE WHEN fraud_scenario='pensioner_trap' THEN 1 ELSE 0 END) AS pensioner_trap_n
    FROM bx GROUP BY dom ORDER BY dom
""")
save(dom, "fraud_by_day_of_month.csv", "E. Fraud rate by day of month (+ pensioner_trap)")

print("\nDONE. New profiling CSVs written to ml/eda_outputs/ — send them back.")
con.close()
