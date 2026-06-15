"""
scripts/generate_daily_batch.py
--------------------------------
Generates ~10 000 total records per run — users, cards, merchants, AND
transactions — and inserts them all into PostgreSQL.

Target split (adjustable via CLI):
    --users      100   →  ~100  user rows
    --merchants   50   →  ~50   merchant rows
    cards are derived automatically (1–2 per user ≈ ~150 card rows)
    transactions fill the remainder up to --total  (default 10 000)

All inserts use ON CONFLICT DO NOTHING, so the script is idempotent and
safe to re-run or backfill.

Usage:
    python generate_daily_batch.py
    python generate_daily_batch.py --total 10000 --users 100 --merchants 50
    python generate_daily_batch.py --date 2026-05-14   # backfill a day
    python generate_daily_batch.py --seed 99           # reproducible run
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import uuid
from datetime import date, datetime, timedelta
from typing import Optional

import psycopg2
import psycopg2.extras

# ── Make the project root importable ─────────────────────────────────────────
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import config                                           # noqa: E402
from generators import generate_users, generate_cards, generate_merchants  # noqa: E402
from models.schema import Transaction                   # noqa: E402

# ─── Constants ────────────────────────────────────────────────────────────────

CHANNELS        = ["P2P", "POS", "ATM", "Web"]
CHANNEL_WEIGHTS = [0.30,  0.40,  0.15,  0.15]

REGIONS      = list(config.UZBEKISTAN_REGIONS.keys())
REGION_COORD = config.UZBEKISTAN_REGIONS   # {region: (lat, lon)}

INSERT_CHUNK = 1_000   # rows per executemany call


# ─── DB helpers ───────────────────────────────────────────────────────────────

def _dsn() -> dict:
    pg = config.POSTGRES
    return {"host": pg["host"], "port": pg["port"], "dbname": pg["dbname"],
            "user": pg["user"], "password": pg["password"]}


# ─── Transaction factory ──────────────────────────────────────────────────────

def _random_amount(rng: random.Random) -> float:
    base   = rng.choice([50_000, 100_000, 200_000, 500_000, 1_000_000])
    spread = rng.uniform(0.5, 1.5)
    return round(base * spread, 2)


def _random_ts(rng: random.Random, day: date) -> datetime:
    """Random second within the given calendar day."""
    return datetime(day.year, day.month, day.day) + timedelta(seconds=rng.randint(0, 86_399))


def _random_latlong(rng: random.Random) -> str:
    region    = rng.choice(REGIONS)
    lat, lon  = REGION_COORD[region]
    return f"{lat + rng.uniform(-0.5, 0.5):.6f},{lon + rng.uniform(-0.5, 0.5):.6f}"


def _build_transactions(
    card_ids: list[str],
    merchant_ids: list[str],
    count: int,
    day: date,
    rng: random.Random,
) -> list[Transaction]:
    """Generate `count` synthetic transactions referencing the given entity IDs."""
    txns: list[Transaction] = []
    descriptions = config.COMMON_DESCRIPTIONS

    for _ in range(count):
        channel  = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
        sender   = rng.choice(card_ids)
        amount   = _random_amount(rng)
        ts       = _random_ts(rng, day)
        device   = f"dev-{rng.randint(100_000, 999_999)}"
        desc     = rng.choice(descriptions)
        latlong  = _random_latlong(rng)
        session  = rng.randint(5, 300) if channel in ("P2P", "Web") else None

        if channel == "P2P":
            receiver = rng.choice(card_ids)
            while receiver == sender and len(card_ids) > 1:
                receiver = rng.choice(card_ids)
            merchant = None
        else:
            receiver = None
            merchant = rng.choice(merchant_ids)

        txns.append(Transaction(
            tx_id            = str(uuid.uuid4()),
            sender_card_id   = sender,
            receiver_card_id = receiver,
            merchant_id      = merchant,
            amount_uzs       = amount,
            timestamp        = ts,
            channel          = channel,
            device_id        = device,
            is_new_device    = False,
            session_duration = session,
            description      = desc,
            lat_long         = latlong,
            is_fraud         = False,
            fraud_scenario   = None,
            status           = "Success",
        ))
    return txns


# ─── Postgres insertion (all entity types) ────────────────────────────────────

_SQL = {
    "users": """
        INSERT INTO users (user_id, full_name, gender, birth_date, region, registration_date)
        VALUES %s ON CONFLICT (user_id) DO NOTHING
    """,
    "cards": """
        INSERT INTO cards (card_id, user_id, card_number, card_type, is_virtual,
                           bank_mfo, monthly_income_sum, account_status, created_at)
        VALUES %s ON CONFLICT (card_id) DO NOTHING
    """,
    "merchants": """
        INSERT INTO merchants (merchant_id, merchant_name, mcc_code, region, is_online)
        VALUES %s ON CONFLICT (merchant_id) DO NOTHING
    """,
    "transactions": """
        INSERT INTO transactions (
            tx_id, sender_card_id, receiver_card_id, merchant_id,
            amount_uzs, timestamp, channel, device_id,
            is_new_device, session_duration, description, lat_long,
            is_fraud, fraud_scenario, status
        ) VALUES %s ON CONFLICT (tx_id) DO NOTHING
    """,
}


def _insert_all(conn, users, cards, merchants, txns) -> dict[str, int]:
    counts: dict[str, int] = {}

    with conn.cursor() as cur:
        # users
        user_rows = [
            (u.user_id, u.full_name, u.gender, u.birth_date,
             u.region, u.registration_date)
            for u in users
        ]
        psycopg2.extras.execute_values(cur, _SQL["users"], user_rows)
        counts["users"] = cur.rowcount if cur.rowcount >= 0 else len(user_rows)

        # cards
        card_rows = [
            (c.card_id, c.user_id, c.card_number, c.card_type,
             c.is_virtual, c.bank_mfo, round(c.monthly_income_sum, 2),
             c.account_status, c.created_at)
            for c in cards
        ]
        psycopg2.extras.execute_values(cur, _SQL["cards"], card_rows)
        counts["cards"] = cur.rowcount if cur.rowcount >= 0 else len(card_rows)

        # merchants
        merchant_rows = [
            (m.merchant_id, m.merchant_name, m.mcc_code, m.region, m.is_online)
            for m in merchants
        ]
        psycopg2.extras.execute_values(cur, _SQL["merchants"], merchant_rows)
        counts["merchants"] = cur.rowcount if cur.rowcount >= 0 else len(merchant_rows)

    conn.commit()

    # transactions — chunked so progress is visible and failures are bounded
    tx_inserted = 0
    tx_rows_all = [
        (t.tx_id, t.sender_card_id, t.receiver_card_id, t.merchant_id,
         t.amount_uzs, t.timestamp, t.channel, t.device_id,
         t.is_new_device, t.session_duration, t.description, t.lat_long,
         t.is_fraud, t.fraud_scenario, t.status)
        for t in txns
    ]
    for i in range(0, len(tx_rows_all), INSERT_CHUNK):
        chunk = tx_rows_all[i : i + INSERT_CHUNK]
        with conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, _SQL["transactions"], chunk)
            tx_inserted += cur.rowcount if cur.rowcount >= 0 else len(chunk)
        conn.commit()

    counts["transactions"] = tx_inserted
    return counts


# ─── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Daily synthetic dataset batch generator")
    p.add_argument("--total",     type=int, default=10_000,
                   help="Target total records across all tables (default: 10 000)")
    p.add_argument("--users",     type=int, default=100,
                   help="Number of new users to generate (default: 100)")
    p.add_argument("--merchants", type=int, default=50,
                   help="Number of new merchants to generate (default: 50)")
    p.add_argument("--date",      type=str, default=None,
                   help="Transaction date YYYY-MM-DD (default: today)")
    p.add_argument("--seed",      type=int, default=None,
                   help="RNG seed (default: random)")
    return p.parse_args()


def main() -> None:
    args      = parse_args()
    day       = date.fromisoformat(args.date) if args.date else date.today()
    seed      = args.seed if args.seed is not None else int.from_bytes(os.urandom(4), "big")
    rng       = random.Random(seed)

    n_users     = args.users
    n_merchants = args.merchants

    print(f"[batch] date={day}  seed={seed}  target_total={args.total:,}")
    print(f"[batch] users={n_users}  merchants={n_merchants}")

    # ── Step 1: generate entity objects ───────────────────────────────────────
    sim_start = config.SIM_START_DATE
    sim_end   = config.SIM_END_DATE

    users     = generate_users(n=n_users, rng=rng, sim_start=sim_start, sim_end=sim_end)
    cards     = generate_cards(users=users, rng=rng, sim_start=sim_start,
                               cards_per_user_range=(1, 2))
    merchants = generate_merchants(n=n_merchants, rng=rng)

    n_cards = len(cards)
    # Remaining budget goes to transactions
    n_txns  = max(0, args.total - n_users - n_cards - n_merchants)

    print(f"[batch] cards={n_cards}  transactions={n_txns:,}  "
          f"(total≈{n_users + n_cards + n_merchants + n_txns:,})")

    # ── Step 2: generate transactions referencing the new entities ─────────────
    card_ids     = [c.card_id     for c in cards     if c.account_status == "Active"]
    merchant_ids = [m.merchant_id for m in merchants]

    # Fall back to all cards if none are active
    if not card_ids:
        card_ids = [c.card_id for c in cards]

    txns = _build_transactions(card_ids, merchant_ids, n_txns, day, rng)

    # ── Step 3: insert everything ──────────────────────────────────────────────
    conn = psycopg2.connect(**_dsn())
    conn.autocommit = False
    try:
        counts = _insert_all(conn, users, cards, merchants, txns)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    total_inserted = sum(counts.values())
    print(f"[batch] inserted → users={counts['users']}  cards={counts['cards']}  "
          f"merchants={counts['merchants']}  transactions={counts['transactions']}")
    print(f"[batch] total inserted: {total_inserted:,} records  (duplicates skipped via ON CONFLICT)")


if __name__ == "__main__":
    main()
