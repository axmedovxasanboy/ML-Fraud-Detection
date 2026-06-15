"""
backend/init_data.py
--------------------
On first startup, seed the `configurations` table from the project's
top-level `config.py`. Idempotent — only inserts rows whose keys do not
already exist, so user edits via the API are never overwritten.
"""

from __future__ import annotations
import os
import sys
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from .models import Configuration

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import config as project_config  # noqa: E402


def _jsonable(value: Any) -> Any:
    """Convert config-module values into JSON-serialisable shapes."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


# (key, attr_name_on_config_module, human description)
_DEFAULT_KEYS: list[tuple[str, str, str]] = [
    ("output_dir",            "OUTPUT_DIR",        "Directory for CSV/SQLite exports"),
    ("random_seed",           "RANDOM_SEED",       "RNG seed for reproducible runs"),
    ("sim_start_date",        "SIM_START_DATE",    "Simulation window start (inclusive)"),
    ("sim_end_date",          "SIM_END_DATE",      "Simulation window end (exclusive)"),
    ("march_8_year",          "MARCH_8_YEAR",      "Year used by the Holiday-Shell scenario"),
    ("num_users",             "NUM_USERS",         "Number of users to generate"),
    ("num_merchants",         "NUM_MERCHANTS",     "Number of merchants to generate"),
    ("cards_per_user",        "CARDS_PER_USER",    "(min, max) cards per user"),
    ("fraud_counts",          "FRAUD_COUNTS",      "Incidents per fraud scenario"),
    ("uzbekistan_regions",    "UZBEKISTAN_REGIONS","Region → (lat, lon) lookup"),
    ("bank_mfos",             "BANK_MFOS",         "Allowed bank MFO codes"),
    ("loan_mfo_codes",        "LOAN_MFO_CODES",    "MFOs used by micro-loan cashout fraud"),
    ("card_prefixes",         "CARD_PREFIXES",     "Uzcard / Humo BIN prefixes"),
    ("monthly_income_limit",  "MONTHLY_INCOME_LIMIT", "30M UZS regulatory ceiling"),
    ("mcc_codes",             "MCC_CODES",         "MCC code → category description"),
    ("merchant_names_by_mcc", "MERCHANT_NAMES_BY_MCC", "Merchant name pool by MCC"),
    ("channels",              "CHANNELS",          "Allowed transaction channels"),
    ("common_descriptions",   "COMMON_DESCRIPTIONS", "Sample free-text descriptions"),
    ("breakfast_prob",        "BREAKFAST_PROB",    "Daily breakfast probability"),
    ("breakfast_mean_uzs",    "BREAKFAST_MEAN_UZS", "Breakfast spend mean (UZS)"),
    ("breakfast_std_uzs",     "BREAKFAST_STD_UZS", "Breakfast spend stdev (UZS)"),
    ("lunch_prob",            "LUNCH_PROB",        "Daily lunch probability"),
    ("lunch_min_uzs",         "LUNCH_MIN_UZS",     "Lunch spend lower bound"),
    ("lunch_max_uzs",         "LUNCH_MAX_UZS",     "Lunch spend upper bound"),
    ("family_burst_amount",   "FAMILY_BURST_AMOUNT", "Once-per-month family dinner UZS"),
    ("family_burst_mcc",      "FAMILY_BURST_MCC",  "MCC for family burst transactions"),
    ("rural_balance_trigger", "RURAL_BALANCE_TRIGGER", "Balance that triggers rural cashout"),
    ("rural_atm_min",         "RURAL_ATM_MIN",     "Min UZS for rural ATM cashout"),
    ("rural_atm_max",         "RURAL_ATM_MAX",     "Max UZS for rural ATM cashout"),
    ("rural_blackout_min_h",  "RURAL_BLACKOUT_MIN_H", "Min blackout window after cashout (hrs)"),
    ("rural_blackout_max_h",  "RURAL_BLACKOUT_MAX_H", "Max blackout window after cashout (hrs)"),
    ("rural_trigger_prob",    "RURAL_TRIGGER_PROB", "P(rural cashout | balance threshold)"),
    ("income_buckets",        "INCOME_BUCKETS",    "(min, max, weight) monthly-income tiers"),
    ("smurfing_mule_count_range", "SMURFING_MULE_COUNT_RANGE", "Smurfing: # of mules range"),
    ("smurfing_amount_range", "SMURFING_AMOUNT_RANGE", "Per-mule transfer range"),
    ("smurfing_target_income","SMURFING_TARGET_INCOME", "Target monthly inflow (just under 30M)"),
    ("smurfing_window_hours", "SMURFING_WINDOW_HOURS", "Total smurfing burst window (hrs)"),
    ("microloan_amounts",     "MICROLOAN_AMOUNTS",     "Loan amounts considered"),
    ("microloan_cashout_seconds", "MICROLOAN_CASHOUT_SECONDS", "Seconds before cashout"),
    ("social_eng_drain_ratio_range", "SOCIAL_ENG_DRAIN_RATIO_RANGE", "Drain ratio of balance"),
    ("social_eng_max_seconds","SOCIAL_ENG_MAX_SECONDS", "Seconds after login the drain happens"),
    ("remote_access_hour_range","REMOTE_ACCESS_HOUR_RANGE", "Hour range for APK fraud"),
    ("remote_access_session_max","REMOTE_ACCESS_SESSION_MAX", "Bot session cap (s)"),
    ("holiday_shell_burst_count","HOLIDAY_SHELL_BURST_COUNT", "Tx in holiday burst"),
    ("holiday_shell_burst_hours","HOLIDAY_SHELL_BURST_HOURS", "Burst window length (hrs)"),
    ("chain_a_to_b_minutes",  "CHAIN_A_TO_B_MINUTES", "Funneling A→B max window (min)"),
    ("chain_b_to_c_minutes",  "CHAIN_B_TO_C_MINUTES", "Funneling B→C max window (min)"),
    ("salami_fail_amounts",   "SALAMI_FAIL_AMOUNTS", "Probe amounts for salami attack"),
    ("salami_success_range",  "SALAMI_SUCCESS_RANGE", "Eventual successful tx range"),
    ("ato_probe_count_range", "ATO_PROBE_COUNT_RANGE", "ATO: probe transaction count"),
    ("ato_probe_amounts",     "ATO_PROBE_AMOUNTS",   "Probe amounts for ATO"),
    ("telegram_scam_descriptions", "TELEGRAM_SCAM_DESCRIPTIONS", "Common scam descriptions"),
    ("transaction_insert_chunk_size", "TRANSACTION_INSERT_CHUNK_SIZE",
     "Rows per COMMIT when inserting transactions. Smaller = more visible progress + smaller atomic units."),
]


def seed_default_configurations(db: Session) -> int:
    """
    Insert any default keys that are missing in the configurations table.
    Returns the number of rows inserted.
    """
    existing = {c.key for c in db.query(Configuration.key).all()}
    inserted = 0

    for key, attr, desc in _DEFAULT_KEYS:
        if key in existing:
            continue
        if not hasattr(project_config, attr):
            continue
        value = _jsonable(getattr(project_config, attr))
        db.add(Configuration(key=key, value=value, description=desc))
        inserted += 1

    if inserted:
        db.commit()
    return inserted
