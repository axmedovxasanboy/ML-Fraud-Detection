"""
utils/exporter.py
-----------------
Writes generated entities to CSV files and optionally to a SQLite database
or a PostgreSQL database. Mirrors the database schema described in the spec.
"""

from __future__ import annotations
import csv
import os
import sqlite3
from typing import Callable, Optional, Sequence

from models.schema import User, Card, Merchant, Transaction


# ─── CSV Export ───────────────────────────────────────────────────────────────

def _write_csv(path: str, rows: list[dict], fieldnames: list[str]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"  ✔  Wrote {len(rows):>8,} rows → {os.path.relpath(path)}")


def export_users(users: Sequence[User], out_dir: str) -> None:
    rows = [
        {
            "user_id":           u.user_id,
            "full_name":         u.full_name,
            "gender":            u.gender,
            "birth_date":        u.birth_date.isoformat(),
            "region":            u.region,
            "registration_date": u.registration_date.isoformat(sep=" "),
        }
        for u in users
    ]
    _write_csv(
        os.path.join(out_dir, "users.csv"),
        rows,
        ["user_id", "full_name", "gender", "birth_date", "region", "registration_date"],
    )


def export_cards(cards: Sequence[Card], out_dir: str) -> None:
    rows = [
        {
            "card_id":            c.card_id,
            "user_id":            c.user_id,
            "card_number":        c.card_number,
            "card_type":          c.card_type,
            "is_virtual":         int(c.is_virtual),
            "bank_mfo":           c.bank_mfo,
            "monthly_income_sum": round(c.monthly_income_sum, 2),
            "account_status":     c.account_status,
            "created_at":         c.created_at.isoformat(sep=" "),
        }
        for c in cards
    ]
    _write_csv(
        os.path.join(out_dir, "cards.csv"),
        rows,
        ["card_id", "user_id", "card_number", "card_type", "is_virtual",
         "bank_mfo", "monthly_income_sum", "account_status", "created_at"],
    )


def export_merchants(merchants: Sequence[Merchant], out_dir: str) -> None:
    rows = [
        {
            "merchant_id":   m.merchant_id,
            "merchant_name": m.merchant_name,
            "mcc_code":      m.mcc_code,
            "region":        m.region,
            "is_online":     int(m.is_online),
        }
        for m in merchants
    ]
    _write_csv(
        os.path.join(out_dir, "merchants.csv"),
        rows,
        ["merchant_id", "merchant_name", "mcc_code", "region", "is_online"],
    )


def export_transactions(transactions: Sequence[Transaction], out_dir: str) -> None:
    fieldnames = [
        "tx_id", "sender_card_id", "receiver_card_id", "merchant_id",
        "amount_uzs", "timestamp", "channel", "device_id",
        "is_new_device", "session_duration", "description",
        "lat_long", "is_fraud", "fraud_scenario", "status",
    ]
    rows = [Transaction.as_dict(tx) for tx in transactions]
    _write_csv(os.path.join(out_dir, "transactions.csv"), rows, fieldnames)


# ─── SQLite Export ────────────────────────────────────────────────────────────

_DDL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS users (
    user_id           TEXT PRIMARY KEY,
    full_name         TEXT NOT NULL,
    gender            TEXT CHECK(gender IN ('M','F')),
    birth_date        TEXT NOT NULL,
    region            TEXT NOT NULL,
    registration_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cards (
    card_id            TEXT PRIMARY KEY,
    user_id            TEXT NOT NULL REFERENCES users(user_id),
    card_number        TEXT UNIQUE NOT NULL,
    card_type          TEXT CHECK(card_type IN ('Uzcard','Humo')),
    is_virtual         INTEGER DEFAULT 0,
    bank_mfo           TEXT NOT NULL,
    monthly_income_sum REAL DEFAULT 0,
    account_status     TEXT CHECK(account_status IN ('Active','Blocked')),
    created_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS merchants (
    merchant_id   TEXT PRIMARY KEY,
    merchant_name TEXT NOT NULL,
    mcc_code      INTEGER NOT NULL,
    region        TEXT NOT NULL,
    is_online     INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS transactions (
    tx_id            TEXT PRIMARY KEY,
    sender_card_id   TEXT NOT NULL REFERENCES cards(card_id),
    receiver_card_id TEXT REFERENCES cards(card_id),
    merchant_id      TEXT REFERENCES merchants(merchant_id),
    amount_uzs       REAL NOT NULL,
    timestamp        TEXT NOT NULL,
    channel          TEXT CHECK(channel IN ('P2P','POS','ATM','Web')),
    device_id        TEXT NOT NULL,
    is_new_device    INTEGER DEFAULT 0,
    session_duration INTEGER,
    description      TEXT,
    lat_long         TEXT,
    is_fraud         INTEGER DEFAULT 0,
    fraud_scenario   TEXT,
    status           TEXT DEFAULT 'Success'
);

CREATE INDEX IF NOT EXISTS idx_tx_sender   ON transactions(sender_card_id);
CREATE INDEX IF NOT EXISTS idx_tx_ts       ON transactions(timestamp);
CREATE INDEX IF NOT EXISTS idx_tx_fraud    ON transactions(is_fraud);
"""


def export_sqlite(
    users: Sequence[User],
    cards: Sequence[Card],
    merchants: Sequence[Merchant],
    transactions: Sequence[Transaction],
    out_dir: str,
) -> None:
    db_path = os.path.join(out_dir, "fraud_dataset.db")
    os.makedirs(out_dir, exist_ok=True)

    con = sqlite3.connect(db_path)
    con.executescript(_DDL)

    con.executemany(
        "INSERT OR IGNORE INTO users VALUES (?,?,?,?,?,?)",
        [(u.user_id, u.full_name, u.gender,
          u.birth_date.isoformat(), u.region,
          u.registration_date.isoformat(sep=" ")) for u in users],
    )
    con.executemany(
        "INSERT OR IGNORE INTO cards VALUES (?,?,?,?,?,?,?,?,?)",
        [(c.card_id, c.user_id, c.card_number, c.card_type,
          int(c.is_virtual), c.bank_mfo, round(c.monthly_income_sum, 2),
          c.account_status, c.created_at.isoformat(sep=" ")) for c in cards],
    )
    con.executemany(
        "INSERT OR IGNORE INTO merchants VALUES (?,?,?,?,?)",
        [(m.merchant_id, m.merchant_name, m.mcc_code,
          m.region, int(m.is_online)) for m in merchants],
    )
    tx_rows = [Transaction.as_dict(tx) for tx in transactions]
    con.executemany(
        """INSERT OR IGNORE INTO transactions VALUES
           (:tx_id,:sender_card_id,:receiver_card_id,:merchant_id,
            :amount_uzs,:timestamp,:channel,:device_id,:is_new_device,
            :session_duration,:description,:lat_long,:is_fraud,
            :fraud_scenario,:status)""",
        tx_rows,
    )
    con.commit()
    con.close()

    size_mb = os.path.getsize(db_path) / 1_048_576
    print(f"  ✔  SQLite DB ({size_mb:.1f} MB) → {os.path.relpath(db_path)}")


# ─── PostgreSQL Export ────────────────────────────────────────────────────────

_PG_DDL = """
CREATE TABLE IF NOT EXISTS users (
    user_id           TEXT PRIMARY KEY,
    full_name         TEXT NOT NULL,
    gender            TEXT CHECK (gender IN ('M','F')),
    birth_date        DATE NOT NULL,
    region            TEXT NOT NULL,
    registration_date TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS cards (
    card_id            TEXT PRIMARY KEY,
    user_id            TEXT NOT NULL REFERENCES users(user_id),
    card_number        TEXT UNIQUE NOT NULL,
    card_type          TEXT CHECK (card_type IN ('Uzcard','Humo')),
    is_virtual         BOOLEAN DEFAULT FALSE,
    bank_mfo           TEXT NOT NULL,
    monthly_income_sum NUMERIC(14,2) DEFAULT 0,
    account_status     TEXT CHECK (account_status IN ('Active','Blocked')),
    created_at         TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS merchants (
    merchant_id   TEXT PRIMARY KEY,
    merchant_name TEXT NOT NULL,
    mcc_code      INTEGER NOT NULL,
    region        TEXT NOT NULL,
    is_online     BOOLEAN DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS transactions (
    tx_id            TEXT PRIMARY KEY,
    sender_card_id   TEXT NOT NULL REFERENCES cards(card_id),
    receiver_card_id TEXT REFERENCES cards(card_id),
    merchant_id      TEXT REFERENCES merchants(merchant_id),
    amount_uzs       NUMERIC(16,2) NOT NULL,
    timestamp        TIMESTAMP NOT NULL,
    channel          TEXT CHECK (channel IN ('P2P','POS','ATM','Web')),
    device_id        TEXT NOT NULL,
    is_new_device    BOOLEAN DEFAULT FALSE,
    session_duration INTEGER,
    description      TEXT,
    lat_long         TEXT,
    is_fraud         BOOLEAN DEFAULT FALSE,
    fraud_scenario   TEXT,
    status           TEXT DEFAULT 'Success'
);

CREATE INDEX IF NOT EXISTS idx_tx_sender ON transactions(sender_card_id);
CREATE INDEX IF NOT EXISTS idx_tx_ts     ON transactions(timestamp);
CREATE INDEX IF NOT EXISTS idx_tx_fraud  ON transactions(is_fraud);
"""


def export_postgres(
    users: Sequence[User],
    cards: Sequence[Card],
    merchants: Sequence[Merchant],
    transactions: Sequence[Transaction],
    dsn: dict,
    tx_chunk_size: int = 10_000,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> dict:
    """
    Bulk-load all entities into PostgreSQL.

    Strategy
    --------
    * Users / cards / merchants are small (≤ low thousands) — each goes in
      as a single committed transaction.
    * Transactions can be millions of rows. They are inserted in batches
      of ``tx_chunk_size`` rows, **each with its own commit**, so:
        - progress is visible chunk-by-chunk (via ``progress_callback``);
        - if anything fails partway, the previously-committed chunks stay
          in the database (a re-run with a fresh seed picks up where the
          first run left off);
        - peak Postgres-side transaction state is bounded.

    Existing rows are skipped via ``ON CONFLICT DO NOTHING``. The return
    value reports both attempted and actually-inserted counts using
    ``RETURNING 1`` so you can detect silent collisions:

        {
          "attempted": {"users": …, "cards": …, "merchants": …, "transactions": …},
          "inserted":  {"users": …, "cards": …, "merchants": …, "transactions": …},
        }

    ``progress_callback(processed, total)`` is invoked once per chunk with
    the running ``processed`` row count and the total transaction count.
    """
    try:
        import psycopg2
        from psycopg2.extras import execute_values
    except ImportError as e:
        raise ImportError(
            "psycopg2 is required for PostgreSQL export. "
            "Install it with: pip install psycopg2-binary"
        ) from e

    print(f"  …  Connecting to postgres://{dsn['user']}@{dsn['host']}:{dsn['port']}/{dsn['dbname']}")

    attempted = {
        "users":        len(users),
        "cards":        len(cards),
        "merchants":    len(merchants),
        "transactions": len(transactions),
    }
    inserted = {"users": 0, "cards": 0, "merchants": 0, "transactions": 0}

    conn = psycopg2.connect(**dsn)
    conn.autocommit = False

    def _bulk(cur, sql: str, rows: list, page_size: int = 5_000) -> int:
        """execute_values + RETURNING 1 + fetch=True → exact inserted count."""
        if not rows:
            return 0
        result = execute_values(cur, sql, rows, page_size=page_size, fetch=True)
        return len(result)

    try:
        # ── Schema (no-op if already created) ─────────────────────────
        with conn.cursor() as cur:
            cur.execute(_PG_DDL)
        conn.commit()

        # ── Users ─────────────────────────────────────────────────────
        with conn.cursor() as cur:
            user_rows = [
                (u.user_id, u.full_name, u.gender,
                 u.birth_date, u.region, u.registration_date)
                for u in users
            ]
            inserted["users"] = _bulk(
                cur,
                """INSERT INTO users
                   (user_id, full_name, gender, birth_date, region, registration_date)
                   VALUES %s ON CONFLICT (user_id) DO NOTHING RETURNING 1""",
                user_rows,
            )
        conn.commit()
        print(f"  ✔  users        attempted {attempted['users']:>9,} · "
              f"inserted {inserted['users']:>9,}")

        # ── Cards ─────────────────────────────────────────────────────
        with conn.cursor() as cur:
            card_rows = [
                (c.card_id, c.user_id, c.card_number, c.card_type,
                 bool(c.is_virtual), c.bank_mfo, round(c.monthly_income_sum, 2),
                 c.account_status, c.created_at)
                for c in cards
            ]
            inserted["cards"] = _bulk(
                cur,
                """INSERT INTO cards
                   (card_id, user_id, card_number, card_type, is_virtual,
                    bank_mfo, monthly_income_sum, account_status, created_at)
                   VALUES %s ON CONFLICT (card_id) DO NOTHING RETURNING 1""",
                card_rows,
            )
        conn.commit()
        print(f"  ✔  cards        attempted {attempted['cards']:>9,} · "
              f"inserted {inserted['cards']:>9,}")

        # ── Merchants ─────────────────────────────────────────────────
        with conn.cursor() as cur:
            merchant_rows = [
                (m.merchant_id, m.merchant_name, m.mcc_code,
                 m.region, bool(m.is_online))
                for m in merchants
            ]
            inserted["merchants"] = _bulk(
                cur,
                """INSERT INTO merchants
                   (merchant_id, merchant_name, mcc_code, region, is_online)
                   VALUES %s ON CONFLICT (merchant_id) DO NOTHING RETURNING 1""",
                merchant_rows,
            )
        conn.commit()
        print(f"  ✔  merchants    attempted {attempted['merchants']:>9,} · "
              f"inserted {inserted['merchants']:>9,}")

        # ── Transactions: chunked, per-chunk commit ───────────────────
        total_tx = attempted["transactions"]
        chunk_size = max(1, int(tx_chunk_size))
        num_chunks = (total_tx + chunk_size - 1) // chunk_size if total_tx else 0
        print(
            f"  …  Loading {total_tx:,} transactions "
            f"in {num_chunks} chunk{'' if num_chunks == 1 else 's'} "
            f"of up to {chunk_size:,}"
        )

        tx_sql = """INSERT INTO transactions
                    (tx_id, sender_card_id, receiver_card_id, merchant_id,
                     amount_uzs, timestamp, channel, device_id, is_new_device,
                     session_duration, description, lat_long, is_fraud,
                     fraud_scenario, status)
                    VALUES %s ON CONFLICT (tx_id) DO NOTHING RETURNING 1"""

        for chunk_idx, start in enumerate(range(0, total_tx, chunk_size), 1):
            end = min(start + chunk_size, total_tx)
            chunk_rows = [
                (tx.tx_id, tx.sender_card_id, tx.receiver_card_id, tx.merchant_id,
                 round(tx.amount_uzs, 2), tx.timestamp, tx.channel, tx.device_id,
                 bool(tx.is_new_device), tx.session_duration, tx.description,
                 tx.lat_long, bool(tx.is_fraud), tx.fraud_scenario, tx.status)
                for tx in transactions[start:end]
            ]
            with conn.cursor() as cur:
                inserted["transactions"] += _bulk(
                    cur, tx_sql, chunk_rows, page_size=chunk_size,
                )
            conn.commit()

            if progress_callback is not None:
                try:
                    progress_callback(end, total_tx)
                except Exception:                                     # noqa: BLE001
                    pass

        print(
            f"  ✔  transactions attempted {attempted['transactions']:>9,} · "
            f"inserted {inserted['transactions']:>9,}"
            + (f"  ({num_chunks} chunks × {chunk_size:,})" if num_chunks > 1 else "")
        )
        for t in ("users", "cards", "merchants", "transactions"):
            skipped = attempted[t] - inserted[t]
            if skipped > 0:
                print(f"     ↳ {t}: {skipped:,} row(s) skipped — already in DB")

        return {"attempted": attempted, "inserted": inserted}

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
