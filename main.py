"""
main.py
-------
Top-level orchestrator for the Synthetic Banking Fraud Dataset Generator.

Pipeline:
  1. Seed RNG for full reproducibility
  2. Generate Users, Cards, Merchants
  3. Run Agent-Based legitimate simulation (12 months)
  4. Inject all 10 fraud scenarios
  5. Sort all transactions by timestamp
  6. Export to CSV + SQLite

Usage:
    python main.py                    # default settings from config.py
    python main.py --users 5000       # override user count
    python main.py --no-db            # skip SQLite export
    python main.py --seed 123         # reproducible run with custom seed
"""

from __future__ import annotations
import argparse
import os
import random
import sys
import time
from datetime import date

# ── make the project root importable ──────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))

import config
from generators import generate_users, generate_cards, generate_merchants
from legitimate.engine import run_legitimate_simulation
from fraud import ALL_SCENARIOS, SCENARIO_MAP
from utils import (
    export_users, export_cards, export_merchants,
    export_transactions, export_sqlite, export_postgres,
)
from models.schema import Transaction


# ─── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Synthetic Banking Fraud Data Generator"
    )
    p.add_argument("--users",   type=int, default=config.NUM_USERS,
                   help="Number of users to generate")
    p.add_argument("--merchants", type=int, default=config.NUM_MERCHANTS,
                   help="Number of merchants to generate")
    p.add_argument("--seed",    type=int, default=config.RANDOM_SEED,
                   help="Random seed for reproducibility")
    p.add_argument("--no-db",   action="store_true",
                   help="Skip SQLite export (CSV only)")
    p.add_argument("--no-legit", action="store_true",
                   help="Skip legitimate transaction simulation (fraud only)")
    p.add_argument("--scenario", type=str, default=None,
                   choices=list(SCENARIO_MAP.keys()),
                   help="Generate a single fraud scenario only")
    p.add_argument("--out",     type=str, default=config.OUTPUT_DIR,
                   help="Output directory")

    # ── PostgreSQL options ────────────────────────────────────────────────
    p.add_argument("--postgres", action="store_true",
                   help="Also load the dataset into PostgreSQL")
    p.add_argument("--pg-host",     type=str, default=config.POSTGRES["host"])
    p.add_argument("--pg-port",     type=int, default=config.POSTGRES["port"])
    p.add_argument("--pg-db",       type=str, default=config.POSTGRES["dbname"])
    p.add_argument("--pg-user",     type=str, default=config.POSTGRES["user"])
    p.add_argument("--pg-password", type=str, default=config.POSTGRES["password"])
    return p.parse_args()


# ─── Main Pipeline ────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()
    t0   = time.time()

    rng = random.Random(args.seed)
    os.makedirs(args.out, exist_ok=True)

    sim_start = config.SIM_START_DATE
    sim_end   = config.SIM_END_DATE

    print("=" * 65)
    print("  Synthetic Banking Fraud Dataset Generator")
    print(f"  Seed={args.seed}  |  Window: {sim_start} → {sim_end}")
    print("=" * 65)

    # ── Step 1: Generate entities ─────────────────────────────────────────────
    print("\n[1/4] Generating users, cards, merchants …")

    users = generate_users(
        n=args.users, rng=rng, sim_start=sim_start, sim_end=sim_end
    )
    cards = generate_cards(
        users=users, rng=rng, sim_start=sim_start,
        cards_per_user_range=config.CARDS_PER_USER,
    )
    merchants = generate_merchants(n=args.merchants, rng=rng)

    print(f"    Users    : {len(users):>8,}")
    print(f"    Cards    : {len(cards):>8,}")
    print(f"    Merchants: {len(merchants):>8,}")

    # ── Step 2: Legitimate simulation ─────────────────────────────────────────
    all_transactions: list[Transaction] = []

    if not args.no_legit:
        print("\n[2/4] Running Agent-Based legitimate simulation …")
        legit_txns = run_legitimate_simulation(
            users=users, cards=cards, merchants=merchants,
            sim_start=sim_start, sim_end=sim_end, rng=rng,
        )
        all_transactions.extend(legit_txns)
    else:
        print("\n[2/4] Skipping legitimate simulation (--no-legit).")

    # ── Step 3: Fraud scenarios ───────────────────────────────────────────────
    print("\n[3/4] Generating fraud scenarios …")

    scenarios_to_run = (
        [SCENARIO_MAP[args.scenario]] if args.scenario
        else ALL_SCENARIOS
    )

    fraud_summary: dict[str, int] = {}

    for ScenarioCls in scenarios_to_run:
        name = ScenarioCls.SCENARIO_NAME
        n    = config.FRAUD_COUNTS.get(name, 20)

        scenario = ScenarioCls(
            users=users, cards=cards, merchants=merchants, rng=rng
        )
        fraud_txns = scenario.generate(n=n, sim_start=sim_start, sim_end=sim_end)
        all_transactions.extend(fraud_txns)
        fraud_summary[name] = len(fraud_txns)
        print(f"    {name:<30} → {len(fraud_txns):>5,} transactions")

    total_fraud = sum(fraud_summary.values())
    total_legit = len(all_transactions) - total_fraud

    # ── Sort by timestamp ─────────────────────────────────────────────────────
    all_transactions.sort(key=lambda tx: tx.timestamp)

    # ── Step 4: Export ────────────────────────────────────────────────────────
    print(f"\n[4/4] Exporting dataset to: {args.out}/")

    export_users(users, args.out)
    export_cards(cards, args.out)
    export_merchants(merchants, args.out)
    export_transactions(all_transactions, args.out)

    if not args.no_db:
        export_sqlite(users, cards, merchants, all_transactions, args.out)

    if args.postgres:
        dsn = {
            "host":     args.pg_host,
            "port":     args.pg_port,
            "dbname":   args.pg_db,
            "user":     args.pg_user,
            "password": args.pg_password,
        }
        export_postgres(users, cards, merchants, all_transactions, dsn)

    # ── Summary ───────────────────────────────────────────────────────────────
    elapsed = time.time() - t0
    fraud_rate = total_fraud / max(len(all_transactions), 1) * 100

    print("\n" + "=" * 65)
    print("  DATASET SUMMARY")
    print("=" * 65)
    print(f"  Total transactions : {len(all_transactions):>10,}")
    print(f"  Legitimate         : {total_legit:>10,}  ({100 - fraud_rate:.2f}%)")
    print(f"  Fraud              : {total_fraud:>10,}  ({fraud_rate:.2f}%)")
    print(f"  Elapsed            : {elapsed:>10.1f}s")
    print("\n  Fraud by scenario:")
    for name, count in fraud_summary.items():
        bar = "█" * min(count // 5, 30)
        print(f"    {name:<30} {count:>5,}  {bar}")
    print("=" * 65)
    print(f"\n  Output: {os.path.abspath(args.out)}/")
    print("  Files: users.csv, cards.csv, merchants.csv, transactions.csv"
          + (", fraud_dataset.db" if not args.no_db else ""))
    print()


if __name__ == "__main__":
    main()
