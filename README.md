# Synthetic Banking Fraud Dataset Generator
### Uzbekistan Payment Network — Uzcard / Humo

A production-grade, fully reproducible synthetic data generator for training
and evaluating ML fraud-detection models on Uzbek payment infrastructure.

---

## Architecture Overview

```
synthetic_fraud_data/
├── config.py                    ← Single source of truth for ALL parameters
├── main.py                      ← Orchestrator & CLI entry point
│
├── models/
│   └── schema.py                ← Dataclasses mirroring DB schema (User, Card, Merchant, Transaction)
│
├── generators/
│   └── entity_generators.py     ← Factories: generate_users(), generate_cards(), generate_merchants()
│
├── legitimate/
│   ├── agent.py                 ← UserAgent + FinancialProfile + Stochastic State Machine
│   └── engine.py                ← Runs all agents in sequence, returns flat Transaction list
│
├── fraud/
│   ├── base.py                  ← BaseFraudScenario with shared helpers
│   └── scenarios.py             ← All 10 fraud scenario implementations
│
└── utils/
    ├── helpers.py               ← Geo, time, statistics utilities
    └── exporter.py              ← CSV + SQLite export with correct DDL
```

---

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Generate default dataset (2,000 users, 12-month window)
python main.py

# Custom run
python main.py --users 5000 --merchants 300 --seed 99

# Skip legitimate simulation (fraud transactions only)
python main.py --no-legit

# Generate a single scenario for debugging
python main.py --scenario smurfing --no-legit

# Skip SQLite export (CSV only, much faster for large runs)
python main.py --no-db

# Specify output directory
python main.py --out /data/banking_dataset
```

---

## Legitimate Transaction Model (Agent-Based)

Each card is wrapped in a `UserAgent` with a `FinancialProfile`:

| Component | Implementation |
|---|---|
| **Income buckets** | 5 weighted tiers from 1M → 29M UZS/month |
| **Daily budget gate** | `daily_spent ≤ income/22 × 1.20` |
| **Breakfast** | 30% probability, Gaussian(50K, 10K) UZS |
| **Lunch** | 95% probability, Uniform(50K–150K) UZS |
| **Grocery** | 60% probability, biased to evenings |
| **Family Burst** | Once per 30-day cycle at a random anchor day, 1M UZS at MCC 5812 |
| **P2P transfers** | 25% daily probability for friend/family payments |
| **Rural Outlier** | When balance > 15M: 5% chance of 5–7M UZS ATM withdrawal + 48–72h blackout |
| **Salary credit** | On the 10th of each month |
| **Geo-fidelity** | Transactions geolocated near merchant's region with Gaussian jitter |
| **Device fidelity** | 85% primary device, 15% known secondary; new device flagged |

---

## Fraud Scenarios

| # | Scenario | Key Signals | Config Key |
|---|---|---|---|
| 1 | **Social Engineering** | New device + tx < 60s after login, 80-90% drain, cross-network P2P | `social_engineering` |
| 2 | **Smurfing / 30M Stealth** | 20-30 senders in 6h window, each 500K–2M, total ≤ 29.5M | `smurfing` |
| 3 | **Remote Access APK** | 02:00-04:00, session < 5s, geo mismatch on victim's own device | `remote_access` |
| 4 | **Micro-Loan Cash-Out** | Loan inbound → identical amount out within 30s, virtual card receiver | `microloan_cashout` |
| 5 | **Holiday Shell Merchant** | MCC 5947 burst × 100 txns/hr on March 8, all senders from outside merchant region | `holiday_shell` |
| 6 | **Pensioner Trap** | Humo card, user born < 1960, first Web transaction at high value | `pensioner_trap` |
| 7 | **Rapid Funneling (Chain)** | A→B within 5min, B→C within 5min, C→ATM within 10min | `rapid_funneling` |
| 8 | **Salami Attack** | 3-5 Failed probes (10M, 5M, 3M) then 1 Success (1-2M) | `salami_attack` |
| 9 | **Account Takeover (ATO)** | New device + 10-15 probe txns (0/100 UZS) then max-limit P2P | `account_takeover` |
| 10 | **Telegram Scam** | Description = "Qarz", receiver is virtual or < 48h old, no prior history | `telegram_scam` |

---

## Output Files

| File | Description |
|---|---|
| `output/users.csv` | User demographics |
| `output/cards.csv` | Card inventory (Uzcard + Humo) |
| `output/merchants.csv` | Merchant registry with MCC codes |
| `output/transactions.csv` | All transactions — **primary ML training data** |
| `output/fraud_dataset.db` | SQLite with indexes on sender, timestamp, is_fraud |

### Key ML Columns in `transactions.csv`

| Column | ML Relevance |
|---|---|
| `is_fraud` | Binary label (0/1) |
| `fraud_scenario` | Multi-class label for scenario-specific models |
| `is_new_device` | Strong feature for ATO, social engineering |
| `session_duration` | Bot detection (< 5s = suspicious) |
| `lat_long` | Geo-velocity, impossible travel |
| `channel` | Behavioural anomaly for pensioner/ATO |
| `status` | Failed tx sequences = Salami signal |

---

## Configuration

All parameters live in `config.py` — no code changes needed for tuning:

```python
NUM_USERS           = 2_000      # Scale up freely
NUM_MERCHANTS       = 200
SIM_START_DATE      = date(2024, 1, 1)
SIM_END_DATE        = date(2025, 1, 1)

FRAUD_COUNTS = {
    "social_engineering": 40,    # incidents (not transactions)
    "smurfing": 25,
    # ... etc.
}

INCOME_BUCKETS = [
    (1_000_000,  3_000_000, 0.20),   # Low
    # ... etc.
]
```

---

## Reproducibility

Every run with the same `--seed` produces byte-identical output.
The RNG is threaded through all generators — no global state.

```bash
python main.py --seed 42   # Always produces the same dataset
python main.py --seed 42   # ✓ Identical
```

---

## Extending with New Fraud Scenarios

1. Create a class in `fraud/scenarios.py` extending `BaseFraudScenario`
2. Set `SCENARIO_NAME = "my_scenario"`
3. Implement `generate(self, n, sim_start, sim_end) -> list[Transaction]`
4. Add it to `ALL_SCENARIOS` list at the bottom of the file
5. Add a count to `config.FRAUD_COUNTS`

```python
class MyNewScenario(BaseFraudScenario):
    SCENARIO_NAME = "my_new_scenario"

    def generate(self, n, sim_start, sim_end):
        txns = []
        for _ in range(n):
            victim = self._random_victim(min_balance=1_000_000)
            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=500_000,
                timestamp=self._random_dt(sim_start, sim_end),
                channel="Web",
                device_id=make_device_id(),
                is_new_device=True,
            ))
        return txns
```

---

## Dataset Statistics (Default Run)

```
Users              :   2,000
Cards              :   ~3,900
Merchants          :     200
Total transactions : ~2,600,000
  Legitimate       :   99.94%
  Fraud            :    0.06%   (realistic class imbalance for AML)
Elapsed            :   ~3 min
```

Fraud rate is intentionally low to mirror real-world AML datasets.
Use SMOTE, class weights, or focal loss when training classifiers.
