"""
ml/make_realistic.py
====================
Rewrite the synthetic dataset so fraud is NO LONGER near-deterministically
separable (HANDOFF.md §4): every former giveaway becomes a weak, overlapping,
probabilistic signal — the way real fraud data behaves. Reads `tx_base`,
writes `tx_real` (same schema, same rows, same tx_id/split/label) into
ml/data/eda.duckdb. The raw CSV and tx_base are never modified.

WHAT CHANGES (all stochastic, seeded, internally coherent per row):
  channel    legit POS is partially reassigned to P2P (~30% of legit) and Web
             (~12%) — Web stops being fraud-only; ~45% of fraud Web moves to
             POS (card-present fraud). Merchant/receiver/session/description
             follow the channel's structural convention.
  receiver   EVERY P2P row gets a receiver (legit had none — pure artifact).
             Legit receivers come from a per-sender stable counterparty pool
             (friends/family, reused across txs); fraud keeps its mule
             receivers (fan-in is realistic signal, no longer class-exclusive).
  device     ~6% of legit rows become new devices (phone upgrades, reinstalls);
             ~43% of fraud keeps a new device, the rest is demoted to the
             victim card's usual device (malware/ATO). Kept-new fraud devices
             collapse into shared "ring" devices (reuse, not 1-use burners).
  session    fraud sessions are mostly redrawn from the legit distribution
             (careful fraudsters); a slice of legit becomes short (quick taps).
  status     legit fails ~2.2% (declines), fraud fails ~8% — weak signal.
  income     re-drawn per card from a lognormal fit of legit non-cap income —
             consistent across all of a card's rows; the 29.5M pin disappears.
  amount     fraud: ~80% of amounts redrawn from the per-channel legit lognormal
             so amount no longer separates fraud (median was ~12x legit); the
             un-redrawn ~20% keep the genuine large cashout tail.
             legit P2P ~60% round (people send round sums), POS ~6%, Web ~12%,
             ATM always round (cash); ~50% of round fraud amounts are jittered.
             0.3% of legit gets a heavy tail above the artificial 7M cap.
  hour       all rows remapped to a shared realistic diurnal curve (fraud gets
             a mild night bump) by shifting each card-day en bloc — intra-day
             burst structure (velocity signal) survives; date & split survive.
  description POS/Web become description-free for BOTH classes; legit P2P gets
             descriptions incl. the formerly fraud-only qarz/yordam words.
  merchant   ~50% of fraud Web/POS merchants resampled from the general pool —
             risky-MCC concentration drops to a realistic lift.
  geo        ~25% of fraud pulled near home, ~2% of legit pushed far (travel).

DETERMINISM: every random choice is hash(tx_id/card/… || SEED) — re-running
with the same --seed reproduces the table bit-for-bit; no setseed()/random().
DuckDB §5 NOTE: no `SELECT * EXCLUDE` over computed columns anywhere.

RUN:    python ml/make_realistic.py            (~ a few minutes on the GB10)
THEN:   python ml/prepare_features.py --source tx_real   (after it grows --source)
"""

# %% ── 0. Config ─────────────────────────────────────────────────────────────
from __future__ import annotations
import argparse
import sys
import time
from pathlib import Path

ROOT     = Path(__file__).resolve().parent.parent
DB_PATH  = ROOT / "ml" / "data" / "eda.duckdb"
OUT_DIR  = ROOT / "ml" / "eda_outputs"

# Realism targets (tunable; values are industry-plausible assumptions, not data)
P = dict(
    legit_pos_to_p2p   = 0.256,  # -> legit mix ~ P2P 30%, Web 12%, POS 57%, ATM 1%
    legit_pos_to_web   = 0.130,
    fraud_web_to_pos   = 0.45,   # card-present fraud exists
    legit_newdev       = dict(POS=0.04, P2P=0.07, Web=0.15, ATM=0.0),
    fraud_keep_newdev  = 0.55,   # 0.79 * 0.55 ~= 43% of fraud on a new device
    n_ring_devices     = 40_000, # kept-new fraud devices collapse into rings
    legit_fail         = 0.022,
    fraud_fail         = 0.08,
    legit_short_sess   = 0.06,
    fraud_sess_redraw  = 0.70,   # fraction of fraud sessions redrawn legit-like
    legit_round        = dict(P2P=0.60, POS=0.06, Web=0.12),  # ATM: always
    fraud_unround      = 0.50,   # jitter half of the round fraud amounts
    fraud_amt_redraw   = 0.80,   # share of fraud amounts redrawn from the
                                 # per-channel legit dist (kills the amount giveaway)
    legit_heavy_tail   = 0.003,  # legit amounts above the artificial 7M cap
    fraud_merch_resample = 0.50,
    legit_far_geo      = 0.02,
    fraud_near_geo     = 0.25,
    fraud_night_mix    = 0.15,   # extra night mass for fraud hours
    legit_p2p_desc     = 0.70,   # converted legit P2P rows that get a description
    legit_desc_qarz    = 0.12,   # legit P2P descriptions using qarz/yordam words
    fraud_desc_null    = 0.30,
    income_clamp       = (1_500_000.0, 60_000_000.0),
    counterparty_slots = 8,
)

# Shared diurnal curve (hour -> probability mass); fraud adds a night mixture.
DIURNAL = [.010, .007, .005, .004, .004, .006, .015, .030, .045, .055, .060,
           .065, .070, .068, .065, .062, .060, .062, .065, .062, .055, .048,
           .042, .035]
assert abs(sum(DIURNAL) - 1.0) < 1e-9

QARZ_DESCS = ["qarz", "qarz qaytarish", "yordam", "yordam uchun",
              "qarzga rahmat", "moddiy yordam"]


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Rewrite tx_base into realistic tx_real.")
    p.add_argument("--seed", default="v1", help="salt for all hash-based randomness")
    p.add_argument("--src", default="tx_base")
    p.add_argument("--out", default="tx_real")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if not DB_PATH.exists():
        sys.exit(f"{DB_PATH} not found — run ml/prepare_base.py first.")
    import duckdb
    con = duckdb.connect(str(DB_PATH))
    (OUT_DIR / ".duckdb_tmp").mkdir(parents=True, exist_ok=True)
    con.execute("SET memory_limit='32GB'")
    con.execute(f"SET temp_directory='{(OUT_DIR / '.duckdb_tmp')}'")
    con.execute("PRAGMA enable_progress_bar=true")
    SRC, OUT, SEED = args.src, args.out, args.seed
    t0 = time.perf_counter()

    # u(key): deterministic uniform in [0,1) — hash-based, seeded, re-run safe.
    con.execute(f"""CREATE OR REPLACE MACRO u(key) AS
        (hash(key || ':{SEED}') % 1000003) / 1000003.0""")
    # standard normal from two uniforms (Box-Muller)
    con.execute("""CREATE OR REPLACE MACRO z(u1, u2) AS
        sqrt(-2.0 * ln(greatest(u1, 1e-12))) * cos(2.0 * pi() * u2)""")

    # %% ── 1. Dimension tables ────────────────────────────────────────────────
    print("1/4 dimension tables (cards, merchants, devices, hours, income)...")

    # Card pool: one row per sender card with its attributes (for receiver lookup).
    con.execute(f"""CREATE OR REPLACE TEMP TABLE card_pool AS
        SELECT row_number() OVER (ORDER BY sender_card_id) AS rn,
               sender_card_id AS card_id,
               any_value(sender_user_id)         AS user_id,
               any_value(sender_card_type)       AS card_type,
               any_value(sender_is_virtual)      AS is_virtual,
               any_value(sender_card_created_at) AS created_at
        FROM {SRC} GROUP BY sender_card_id""")
    n_cards = con.execute("SELECT count(*) FROM card_pool").fetchone()[0]

    # Stable counterparty pool per sender: slots 0..K-1, slot 0/1 most used.
    # Self-matches fall through to the next card in the pool (c2, wraps around).
    K = P["counterparty_slots"]
    con.execute(f"""CREATE OR REPLACE TEMP TABLE counterparty AS
        WITH pick AS (
            SELECT s.card_id AS sender_card_id, k.slot,
                   1 + CAST(floor(u(s.card_id || '/cp/' || k.slot)
                                  * {n_cards}) AS BIGINT) AS rn1
            FROM card_pool s
            CROSS JOIN (SELECT unnest(range({K})) AS slot) k)
        SELECT p.sender_card_id, p.slot,
               CASE WHEN c1.card_id = p.sender_card_id
                    THEN c2.card_id    ELSE c1.card_id    END AS r_card_id,
               CASE WHEN c1.card_id = p.sender_card_id
                    THEN c2.user_id    ELSE c1.user_id    END AS r_user_id,
               CASE WHEN c1.card_id = p.sender_card_id
                    THEN c2.card_type  ELSE c1.card_type  END AS r_card_type,
               CASE WHEN c1.card_id = p.sender_card_id
                    THEN c2.is_virtual ELSE c1.is_virtual END AS r_is_virtual,
               CASE WHEN c1.card_id = p.sender_card_id
                    THEN c2.created_at ELSE c1.created_at END AS r_created_at
        FROM pick p
        JOIN card_pool c1 ON c1.rn = p.rn1
        JOIN card_pool c2 ON c2.rn = 1 + p.rn1 % {n_cards}""")

    # Existing fraud receivers (mule ring), rn-ordered for skewed fan-in sampling.
    con.execute(f"""CREATE OR REPLACE TEMP TABLE mule_pool AS
        SELECT row_number() OVER (ORDER BY receiver_card_id) AS rn,
               receiver_card_id AS r_card_id,
               any_value(receiver_user_id)          AS r_user_id,
               any_value(receiver_card_type)        AS r_card_type,
               any_value(receiver_is_virtual)       AS r_is_virtual,
               any_value(receiver_card_created_at)  AS r_created_at
        FROM {SRC} WHERE receiver_card_id IS NOT NULL GROUP BY receiver_card_id""")
    n_mules = con.execute("SELECT count(*) FROM mule_pool").fetchone()[0]

    # Merchant pools for resampling (offline = POS-style, online = Web-style).
    for name, cond in [("merch_pos", "NOT merchant_is_online"),
                       ("merch_web", "merchant_is_online")]:
        con.execute(f"""CREATE OR REPLACE TEMP TABLE {name} AS
            SELECT row_number() OVER (ORDER BY merchant_id) AS rn,
                   merchant_id, any_value(merchant_mcc) AS merchant_mcc,
                   any_value(merchant_region) AS merchant_region
            FROM {SRC} WHERE merchant_id IS NOT NULL AND {cond}
            GROUP BY merchant_id""")
    n_mpos = con.execute("SELECT count(*) FROM merch_pos").fetchone()[0]
    n_mweb = con.execute("SELECT count(*) FROM merch_web").fetchone()[0]

    # Victim card's usual (modal legit) device, for demoted fraud rows.
    con.execute(f"""CREATE OR REPLACE TEMP TABLE card_home_device AS
        SELECT sender_card_id, device_id AS home_device FROM (
            SELECT sender_card_id, device_id, count(*) AS n,
                   row_number() OVER (PARTITION BY sender_card_id
                                      ORDER BY count(*) DESC, device_id) AS r
            FROM {SRC} WHERE NOT is_fraud GROUP BY 1, 2)
        WHERE r = 1""")

    # Per-card income redrawn from a lognormal fit of legit, non-pinned income.
    mu, sg = con.execute(f"""
        SELECT avg(ln(sender_monthly_income)), stddev(ln(sender_monthly_income))
        FROM {SRC}
        WHERE NOT is_fraud AND sender_monthly_income > 0
          AND abs(sender_monthly_income - 29500000) > 1000""").fetchone()
    lo, hi = P["income_clamp"]
    con.execute(f"""CREATE OR REPLACE TEMP TABLE card_income AS
        SELECT card_id,
               least({hi}, greatest({lo},
                   round(exp({mu} + {sg} * z(u(card_id || '/inc1'),
                                             u(card_id || '/inc2'))) / 100000)
                   * 100000)) AS income
        FROM card_pool""")

    # Per-channel legit amount fit (lognormal) — fraud amounts are redrawn from
    # this so amount stops being a near-perfect separator. Web has no legit rows,
    # so it borrows the POS fit (card-not-present ~ card-present scale).
    con.execute(f"""CREATE OR REPLACE TEMP TABLE legit_amt AS
        SELECT channel AS lch, avg(ln(amount_uzs)) AS mu,
               coalesce(stddev(ln(amount_uzs)), 0.5) AS sg
        FROM {SRC} WHERE NOT is_fraud AND amount_uzs > 0 GROUP BY channel""")
    con.execute("""INSERT INTO legit_amt
        SELECT 'Web', mu, sg FROM legit_amt WHERE lch = 'POS'
          AND NOT EXISTS (SELECT 1 FROM legit_amt WHERE lch = 'Web')""")

    # Diurnal inverse-CDF tables (shared curve; fraud adds a night mixture).
    cum, rows = 0.0, []
    for h, w in enumerate(DIURNAL):
        rows.append(f"({h}, {cum:.6f}, {cum + w:.6f})")
        cum += w
    con.execute("CREATE OR REPLACE TEMP TABLE diurnal(h INT, lo DOUBLE, hi DOUBLE)")
    con.execute(f"INSERT INTO diurnal VALUES {', '.join(rows)}")

    # One time-shift per (card, date, class): keeps a day's burst together.
    night_mix = P["fraud_night_mix"]
    con.execute(f"""CREATE OR REPLACE TEMP TABLE day_shift AS
        WITH cd AS (
            SELECT sender_card_id, CAST(ts AS DATE) AS d, is_fraud,
                   min(hour(ts)) AS h0,
                   u(sender_card_id || '/' || CAST(ts AS DATE) || '/' || is_fraud
                     || '/hr') AS uh,
                   u(sender_card_id || '/' || CAST(ts AS DATE) || '/' || is_fraud
                     || '/hm') AS um
            FROM {SRC} GROUP BY 1, 2, 3)
        SELECT cd.sender_card_id, cd.d, cd.is_fraud,
               CASE WHEN cd.is_fraud AND cd.um < {night_mix}
                    THEN CAST(floor(cd.uh * 6) AS INT)        -- night bump 0..5
                    ELSE dd.h END
               - cd.h0 AS shift_h
        FROM cd JOIN diurnal dd ON cd.uh >= dd.lo AND cd.uh < dd.hi""")

    # Description pool from real legit P2P descriptions.
    con.execute(f"""CREATE OR REPLACE TEMP TABLE desc_pool AS
        SELECT row_number() OVER (ORDER BY description) AS rn, description
        FROM (SELECT DISTINCT description FROM {SRC}
              WHERE channel = 'P2P' AND NOT is_fraud AND description IS NOT NULL)""")
    n_desc = max(con.execute("SELECT count(*) FROM desc_pool").fetchone()[0], 1)
    qarz_vals = ", ".join(f"({i + 1}, '{d}')" for i, d in enumerate(QARZ_DESCS))
    con.execute("CREATE OR REPLACE TEMP TABLE qarz_pool(rn INT, description VARCHAR)")
    con.execute(f"INSERT INTO qarz_pool VALUES {qarz_vals}")

    # %% ── 2. The rewrite ──────────────────────────────────────────────────────
    print("2/4 rewriting rows (channel/receiver/device/session/amount/hour/geo)...")
    lp2p, lweb = P["legit_pos_to_p2p"], P["legit_pos_to_web"]
    fpos = P["fraud_web_to_pos"]
    nd = P["legit_newdev"]
    rnd = P["legit_round"]

    con.execute(f"DROP TABLE IF EXISTS {OUT}")
    con.execute(f"""
CREATE TABLE {OUT} AS
WITH s1 AS (    -- new channel
    SELECT t.*, rc.hlat, rc.hlon,
        CASE
          WHEN NOT t.is_fraud AND t.channel = 'POS'
               AND u(t.tx_id || '/ch') < {lp2p}                THEN 'P2P'
          WHEN NOT t.is_fraud AND t.channel = 'POS'
               AND u(t.tx_id || '/ch') < {lp2p} + {lweb}       THEN 'Web'
          WHEN t.is_fraud AND t.channel = 'Web'
               AND u(t.tx_id || '/ch') < {fpos}                THEN 'POS'
          ELSE t.channel
        END AS ch
    FROM {SRC} t
    LEFT JOIN region_centroid rc ON rc.region = t.sender_region
),
s2 AS (         -- everything that depends on the channel + class
    SELECT s1.*,
        -- device -------------------------------------------------------------
        CASE
          WHEN NOT is_fraud THEN
               u(tx_id || '/nd') < CASE ch WHEN 'POS' THEN {nd['POS']}
                                           WHEN 'P2P' THEN {nd['P2P']}
                                           WHEN 'Web' THEN {nd['Web']}
                                           ELSE {nd['ATM']} END
          WHEN is_new_device THEN u(tx_id || '/fd') < {P['fraud_keep_newdev']}
          ELSE FALSE
        END AS new_dev,
        -- session ------------------------------------------------------------
        CASE
          WHEN ch = 'ATM' THEN NULL
          WHEN NOT is_fraud THEN
            CASE WHEN u(tx_id || '/ss') < {P['legit_short_sess']}
                 THEN CAST(2 + u(tx_id || '/ssv') * 13 AS BIGINT)
                 ELSE coalesce(session_duration,
                               CAST(10 + u(tx_id || '/sf') * 290 AS BIGINT)) END
          ELSE  -- fraud: mostly browse like normal users
            CASE WHEN u(tx_id || '/fs') < {P['fraud_sess_redraw']}
                 THEN CAST(10 + u(tx_id || '/fsv') * 290 AS BIGINT)
                 ELSE coalesce(session_duration,
                               CAST(1 + u(tx_id || '/fsn') * 9 AS BIGINT)) END
        END AS sess,
        -- status ---------------------------------------------------------
        CASE WHEN NOT is_fraud THEN
                  CASE WHEN u(tx_id || '/st') < {P['legit_fail']}
                       THEN 'Failed' ELSE 'Success' END
             ELSE CASE WHEN u(tx_id || '/st') < {P['fraud_fail']}
                       THEN 'Failed' ELSE 'Success' END
        END AS stat,
        -- amount -----------------------------------------------------------
        CASE
          WHEN ch = 'ATM' THEN greatest(10000, round(amount_uzs / 10000) * 10000)
          WHEN is_fraud AND u(tx_id || '/ar') < {P['fraud_amt_redraw']}
               THEN least(30000000.0, greatest(1000.0,
                      round(exp(la.mu + la.sg
                            * z(u(tx_id || '/az1'), u(tx_id || '/az2'))) / 1000) * 1000))
          WHEN NOT is_fraud AND u(tx_id || '/ht') < {P['legit_heavy_tail']}
               THEN round(7000000 + u(tx_id || '/htv') * 23000000, -3)
          WHEN NOT is_fraud AND u(tx_id || '/ra') <
                   CASE ch WHEN 'P2P' THEN {rnd['P2P']}
                           WHEN 'Web' THEN {rnd['Web']} ELSE {rnd['POS']} END
               THEN greatest(
                      CASE WHEN amount_uzs < 200000 THEN 10000
                           WHEN amount_uzs < 2000000 THEN 100000
                           WHEN amount_uzs < 10000000 THEN 500000
                           ELSE 1000000 END,
                      round(amount_uzs /
                        CASE WHEN amount_uzs < 200000 THEN 10000
                             WHEN amount_uzs < 2000000 THEN 100000
                             WHEN amount_uzs < 10000000 THEN 500000
                             ELSE 1000000 END) *
                        CASE WHEN amount_uzs < 200000 THEN 10000
                             WHEN amount_uzs < 2000000 THEN 100000
                             WHEN amount_uzs < 10000000 THEN 500000
                             ELSE 1000000 END)
          WHEN is_fraud AND amount_uzs > 0
               AND CAST(amount_uzs AS BIGINT) % 100000 = 0
               AND u(tx_id || '/uj') < {P['fraud_unround']}
               THEN greatest(1000.0, round(amount_uzs
                        * (1 + (u(tx_id || '/ujv') - 0.5) * 0.06), -3))
          ELSE amount_uzs
        END AS amt,
        -- geo ----------------------------------------------------------------
        CASE
          WHEN hlat IS NULL THEN lat_long
          WHEN NOT is_fraud AND u(tx_id || '/gf') < {P['legit_far_geo']}
               THEN printf('%.6f,%.6f',
                    hlat + ((100 + u(tx_id || '/gd') * 500) / 111.32)
                         * cos(2 * pi() * u(tx_id || '/gb')),
                    hlon + ((100 + u(tx_id || '/gd') * 500)
                            / (111.32 * cos(radians(hlat))))
                         * sin(2 * pi() * u(tx_id || '/gb')))
          WHEN is_fraud AND u(tx_id || '/gn') < {P['fraud_near_geo']}
               THEN printf('%.6f,%.6f',
                    hlat + ((1 + u(tx_id || '/gd') * 49) / 111.32)
                         * cos(2 * pi() * u(tx_id || '/gb')),
                    hlon + ((1 + u(tx_id || '/gd') * 49)
                            / (111.32 * cos(radians(hlat))))
                         * sin(2 * pi() * u(tx_id || '/gb')))
          ELSE lat_long
        END AS geo,
        -- merchant: draw from the NEW channel's pool when the channel was
        -- reassigned (keeps online/offline + MCC coherent so the cross-channel
        -- rows don't become separable by MCC), when a fraud row is resampled to
        -- dilute risky-MCC concentration, or when a Web row lacks a merchant.
        ch IN ('Web', 'POS')
            AND ( ch <> channel
                  OR (is_fraud AND u(tx_id || '/mr') < {P['fraud_merch_resample']})
                  OR merchant_id IS NULL )                  AS use_pool_merch,
        CAST(floor(power(u(tx_id || '/cps'), 2.0) * {K}) AS INT) AS cp_slot,
        1 + CAST(floor(power(u(tx_id || '/mu'), 3.0) * {n_mules}) AS BIGINT)
            AS mule_rn,
        1 + CAST(floor(u(tx_id || '/m1') * {n_mpos}) AS BIGINT) AS mpos_rn,
        1 + CAST(floor(u(tx_id || '/m2') * {n_mweb}) AS BIGINT) AS mweb_rn,
        1 + CAST(floor(u(tx_id || '/dp') * {n_desc}) AS BIGINT) AS desc_rn,
        1 + CAST(floor(u(tx_id || '/dq') * {len(QARZ_DESCS)}) AS INT) AS qarz_rn
    FROM s1
    LEFT JOIN legit_amt la ON la.lch = s1.ch
)
SELECT
    s2.tx_id,
    s2.sender_card_id,
    -- receiver: every P2P row has one; nothing else does -----------------------
    CASE WHEN s2.ch <> 'P2P' THEN NULL
         WHEN NOT s2.is_fraud THEN cp.r_card_id
         WHEN s2.receiver_card_id <> s2.sender_card_id THEN s2.receiver_card_id
         WHEN mu.r_card_id <> s2.sender_card_id THEN mu.r_card_id
         ELSE cp.r_card_id END                                AS receiver_card_id,
    CASE WHEN s2.ch = 'P2P' THEN NULL
         WHEN s2.use_pool_merch AND s2.ch = 'POS' THEN mp.merchant_id
         WHEN s2.use_pool_merch AND s2.ch = 'Web' THEN mw.merchant_id
         ELSE s2.merchant_id END                              AS merchant_id,
    CASE WHEN s2.new_dev AND s2.is_fraud
              THEN 'ring_' || (hash(s2.device_id || '/{SEED}')
                               % {P['n_ring_devices']})
         WHEN s2.new_dev THEN 'rdev_' || hash(s2.tx_id || '/{SEED}')
         WHEN s2.is_fraud THEN coalesce(hd.home_device,
                                        'fdev_' || hash(s2.sender_card_id
                                                        || '/{SEED}'))
         ELSE s2.device_id END                                AS device_id,
    s2.sender_user_id,
    CASE WHEN s2.ch <> 'P2P' THEN NULL
         WHEN NOT s2.is_fraud THEN cp.r_user_id
         WHEN s2.receiver_card_id <> s2.sender_card_id THEN s2.receiver_user_id
         WHEN mu.r_card_id <> s2.sender_card_id THEN mu.r_user_id
         ELSE cp.r_user_id END                                AS receiver_user_id,
    CAST(s2.ts AS DATE)
        + to_hours(((hour(s2.ts) + ds.shift_h) % 24 + 24) % 24)
        + to_minutes(minute(s2.ts)) + to_seconds(second(s2.ts)) AS ts,
    s2.amt                                                    AS amount_uzs,
    s2.ch                                                     AS channel,
    s2.stat                                                   AS status,
    s2.new_dev                                                AS is_new_device,
    s2.sess                                                   AS session_duration,
    CASE
      WHEN s2.ch IN ('POS', 'Web') THEN NULL
      WHEN s2.ch = 'ATM' THEN s2.description
      -- P2P:
      WHEN s2.is_fraud THEN
           CASE WHEN u(s2.tx_id || '/dn') < {P['fraud_desc_null']} THEN NULL
                ELSE coalesce(s2.description, dp.description) END
      WHEN u(s2.tx_id || '/dl') < {P['legit_desc_qarz']} THEN qz.description
      WHEN s2.description IS NOT NULL THEN s2.description
      WHEN u(s2.tx_id || '/dh') < {P['legit_p2p_desc']} THEN dp.description
      ELSE NULL END                                           AS description,
    s2.geo                                                    AS lat_long,
    s2.is_fraud,
    s2.fraud_scenario,
    s2.sender_card_type,
    s2.sender_is_virtual,
    s2.sender_bank_mfo,
    s2.sender_account_status,
    ci.income                                                 AS sender_monthly_income,
    s2.sender_card_created_at,
    s2.sender_gender,
    s2.sender_birth_date,
    s2.sender_region,
    s2.sender_registration_date,
    CASE WHEN s2.ch = 'P2P' THEN NULL
         WHEN s2.use_pool_merch AND s2.ch = 'POS' THEN mp.merchant_mcc
         WHEN s2.use_pool_merch AND s2.ch = 'Web' THEN mw.merchant_mcc
         ELSE s2.merchant_mcc END                             AS merchant_mcc,
    CASE WHEN s2.ch = 'P2P' THEN NULL
         WHEN s2.use_pool_merch AND s2.ch = 'POS' THEN mp.merchant_region
         WHEN s2.use_pool_merch AND s2.ch = 'Web' THEN mw.merchant_region
         ELSE s2.merchant_region END                          AS merchant_region,
    CASE WHEN s2.ch = 'P2P' THEN NULL
         WHEN s2.ch = 'Web' THEN TRUE
         WHEN s2.ch = 'ATM' THEN s2.merchant_is_online
         ELSE FALSE END                                       AS merchant_is_online,
    CASE WHEN s2.ch <> 'P2P' THEN NULL
         WHEN NOT s2.is_fraud THEN cp.r_card_type
         WHEN s2.receiver_card_id <> s2.sender_card_id THEN s2.receiver_card_type
         WHEN mu.r_card_id <> s2.sender_card_id THEN mu.r_card_type
         ELSE cp.r_card_type END                              AS receiver_card_type,
    CASE WHEN s2.ch <> 'P2P' THEN NULL
         WHEN NOT s2.is_fraud THEN cp.r_is_virtual
         WHEN s2.receiver_card_id <> s2.sender_card_id THEN s2.receiver_is_virtual
         WHEN mu.r_card_id <> s2.sender_card_id THEN mu.r_is_virtual
         ELSE cp.r_is_virtual END                             AS receiver_is_virtual,
    CASE WHEN s2.ch <> 'P2P' THEN NULL
         WHEN NOT s2.is_fraud THEN cp.r_created_at
         WHEN s2.receiver_card_id <> s2.sender_card_id THEN s2.receiver_card_created_at
         WHEN mu.r_card_id <> s2.sender_card_id THEN mu.r_created_at
         ELSE cp.r_created_at END                             AS receiver_card_created_at,
    s2.split
FROM s2
LEFT JOIN day_shift ds ON ds.sender_card_id = s2.sender_card_id
                      AND ds.d = CAST(s2.ts AS DATE) AND ds.is_fraud = s2.is_fraud
LEFT JOIN counterparty cp ON cp.sender_card_id = s2.sender_card_id
                         AND cp.slot = s2.cp_slot
LEFT JOIN mule_pool mu  ON mu.rn = s2.mule_rn
LEFT JOIN merch_pos mp  ON mp.rn = s2.mpos_rn
LEFT JOIN merch_web mw  ON mw.rn = s2.mweb_rn
LEFT JOIN card_home_device hd ON hd.sender_card_id = s2.sender_card_id
LEFT JOIN card_income ci ON ci.card_id = s2.sender_card_id
LEFT JOIN desc_pool dp  ON dp.rn = s2.desc_rn
LEFT JOIN qarz_pool qz  ON qz.rn = s2.qarz_rn
""")
    n = con.execute(f"SELECT count(*) FROM {OUT}").fetchone()[0]
    n_src = con.execute(f"SELECT count(*) FROM {SRC}").fetchone()[0]
    assert n == n_src, f"row count changed: {n_src:,} -> {n:,}"
    print(f"  {OUT} built: {n:,} rows ({time.perf_counter()-t0:.0f}s)")

    # %% ── 3. Integrity asserts ──────────────────────────────────────────────
    print("3/4 integrity checks...")
    checks = {
        "P2P rows without receiver":
            f"SELECT count(*) FROM {OUT} WHERE channel='P2P' AND receiver_card_id IS NULL",
        "non-P2P rows with receiver":
            f"SELECT count(*) FROM {OUT} WHERE channel<>'P2P' AND receiver_card_id IS NOT NULL",
        "P2P rows with merchant":
            f"SELECT count(*) FROM {OUT} WHERE channel='P2P' AND merchant_id IS NOT NULL",
        "POS/Web rows without merchant":
            f"SELECT count(*) FROM {OUT} WHERE channel IN ('POS','Web') AND merchant_id IS NULL",
        "ATM rows with session":
            f"SELECT count(*) FROM {OUT} WHERE channel='ATM' AND session_duration IS NOT NULL",
        "non-ATM rows without session":
            f"SELECT count(*) FROM {OUT} WHERE channel<>'ATM' AND session_duration IS NULL",
        "rows whose date or split changed":
            f"""SELECT count(*) FROM {OUT} o JOIN {SRC} s USING (tx_id)
                WHERE CAST(o.ts AS DATE) <> CAST(s.ts AS DATE) OR o.split <> s.split""",
        "label or scenario changed":
            f"""SELECT count(*) FROM {OUT} o JOIN {SRC} s USING (tx_id)
                WHERE o.is_fraud <> s.is_fraud
                   OR coalesce(o.fraud_scenario,'') <> coalesce(s.fraud_scenario,'')""",
        "self-transfers (sender = receiver)":
            f"SELECT count(*) FROM {OUT} WHERE receiver_card_id = sender_card_id",
        "null/negative amounts":
            f"SELECT count(*) FROM {OUT} WHERE amount_uzs IS NULL OR amount_uzs < 0",
    }
    bad = False
    for name, q in checks.items():
        c = con.execute(q).fetchone()[0]
        flag = "OK " if c == 0 else "FAIL"
        if c:
            bad = True
        print(f"  [{flag}] {name}: {c:,}")
    if bad:
        con.close()
        sys.exit("ABORT: integrity checks failed — tx_real is incoherent.")

    # %% ── 4. Separability report (the point of the exercise) ────────────────
    print("4/4 separability: former giveaways, before -> after")
    rep = con.execute(f"""
        WITH a AS (SELECT * FROM {SRC}), b AS (SELECT * FROM {OUT})
        SELECT * FROM (
          SELECT 'fraud_rate | is_new_device' AS signal,
                 (SELECT avg(CAST(is_fraud AS INT)) FROM a WHERE is_new_device) AS before,
                 (SELECT avg(CAST(is_fraud AS INT)) FROM b WHERE is_new_device) AS after
          UNION ALL SELECT 'fraud_rate | session<5s',
                 (SELECT avg(CAST(is_fraud AS INT)) FROM a WHERE session_duration < 5),
                 (SELECT avg(CAST(is_fraud AS INT)) FROM b WHERE session_duration < 5)
          UNION ALL SELECT 'fraud_rate | status=Failed',
                 (SELECT avg(CAST(is_fraud AS INT)) FROM a WHERE status = 'Failed'),
                 (SELECT avg(CAST(is_fraud AS INT)) FROM b WHERE status = 'Failed')
          UNION ALL SELECT 'fraud_rate | channel=Web',
                 (SELECT avg(CAST(is_fraud AS INT)) FROM a WHERE channel = 'Web'),
                 (SELECT avg(CAST(is_fraud AS INT)) FROM b WHERE channel = 'Web')
          UNION ALL SELECT 'fraud_rate | has_receiver',
                 (SELECT avg(CAST(is_fraud AS INT)) FROM a WHERE receiver_card_id IS NOT NULL),
                 (SELECT avg(CAST(is_fraud AS INT)) FROM b WHERE receiver_card_id IS NOT NULL)
          UNION ALL SELECT 'fraud_rate | amount round 1M',
                 (SELECT avg(CAST(is_fraud AS INT)) FROM a
                   WHERE amount_uzs > 0 AND CAST(amount_uzs AS BIGINT) % 1000000 = 0),
                 (SELECT avg(CAST(is_fraud AS INT)) FROM b
                   WHERE amount_uzs > 0 AND CAST(amount_uzs AS BIGINT) % 1000000 = 0)
          UNION ALL SELECT 'fraud_rate | income at 29.5M cap',
                 (SELECT avg(CAST(is_fraud AS INT)) FROM a
                   WHERE abs(sender_monthly_income - 29500000) <= 1000),
                 (SELECT avg(CAST(is_fraud AS INT)) FROM b
                   WHERE abs(sender_monthly_income - 29500000) <= 1000)
          UNION ALL SELECT 'corr(is_fraud, is_new_device)',
                 (SELECT corr(CAST(is_fraud AS INT), CAST(is_new_device AS INT)) FROM a),
                 (SELECT corr(CAST(is_fraud AS INT), CAST(is_new_device AS INT)) FROM b)
          UNION ALL SELECT 'corr(is_fraud, session_duration)',
                 (SELECT corr(CAST(is_fraud AS INT), session_duration) FROM a),
                 (SELECT corr(CAST(is_fraud AS INT), session_duration) FROM b)
          UNION ALL SELECT 'corr(is_fraud, has_receiver)',
                 (SELECT corr(CAST(is_fraud AS INT),
                              CAST(receiver_card_id IS NOT NULL AS INT)) FROM a),
                 (SELECT corr(CAST(is_fraud AS INT),
                              CAST(receiver_card_id IS NOT NULL AS INT)) FROM b)
          UNION ALL SELECT 'corr(is_fraud, income)',
                 (SELECT corr(CAST(is_fraud AS INT), sender_monthly_income) FROM a),
                 (SELECT corr(CAST(is_fraud AS INT), sender_monthly_income) FROM b)
          UNION ALL SELECT 'corr(is_fraud, ln(amount))',
                 (SELECT corr(CAST(is_fraud AS INT), ln(greatest(amount_uzs, 1))) FROM a),
                 (SELECT corr(CAST(is_fraud AS INT), ln(greatest(amount_uzs, 1))) FROM b)
          UNION ALL SELECT 'median amount | fraud',
                 (SELECT median(amount_uzs) FROM a WHERE is_fraud),
                 (SELECT median(amount_uzs) FROM b WHERE is_fraud)
          UNION ALL SELECT 'fraud hours with 0 fraud (of 24)',
                 (SELECT 24 - count(DISTINCT hour(ts)) FROM a WHERE is_fraud),
                 (SELECT 24 - count(DISTINCT hour(ts)) FROM b WHERE is_fraud)
        ) ORDER BY signal
    """).df()
    import pandas as pd
    pd.set_option("display.width", 160)
    print(rep.to_string(index=False, float_format=lambda v: f"{v:,.4f}"))

    # The §8.3 trivial baseline: OR of the 5 former giveaways.
    base = con.execute(f"""
        SELECT
          sum(CASE WHEN flag = 1 AND is_fraud THEN 1 ELSE 0 END) AS tp,
          sum(CASE WHEN flag = 1 AND NOT is_fraud THEN 1 ELSE 0 END) AS fp,
          sum(CASE WHEN flag = 0 AND is_fraud THEN 1 ELSE 0 END) AS fn
        FROM (SELECT is_fraud,
                     CAST(is_new_device OR coalesce(session_duration, 999) < 5
                          OR status = 'Failed' OR receiver_card_id IS NOT NULL
                          OR channel = 'Web' AS INT) AS flag
              FROM {OUT})""").fetchone()
    tp, fp, fn = base
    print(f"\nOR-of-5-flags rule on {OUT}: "
          f"precision={tp/max(tp+fp,1):.4f}  recall={tp/max(tp+fn,1):.4f} "
          f"(was 1.0000 / 1.0000 on {SRC})")
    print(f"\nDONE in {time.perf_counter()-t0:.0f}s. Table `{OUT}` is ready; "
          f"next: prepare_features --source {OUT}, then retrain.")
    con.close()


if __name__ == "__main__":
    main()
