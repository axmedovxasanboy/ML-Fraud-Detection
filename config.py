"""
config.py
---------
Single source of truth for all generation parameters.
Adjust counts, ratios, and distributions here without touching business logic.
"""

import os
from datetime import date

# ─── Output ──────────────────────────────────────────────────────────────────
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")
RANDOM_SEED = 42

# ─── PostgreSQL ──────────────────────────────────────────────────────────────
POSTGRES = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     int(os.getenv("PGPORT", "5432")),
    "dbname":   os.getenv("PGDATABASE", "transactions"),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", "postgres"),
}

# Bulk-load tuning: rows per COMMIT when inserting transactions.
# Smaller = more visible progress + smaller atomic units (failure of one
# chunk leaves earlier chunks committed). 10_000 is a good default.
TRANSACTION_INSERT_CHUNK_SIZE = 10_000

# ─── Simulation Window ───────────────────────────────────────────────────────
SIM_START_DATE = date(2024, 1, 1)
SIM_END_DATE   = date(2025, 1, 1)   # 12-month window
MARCH_8_YEAR   = 2024               # Which year's March 8 to activate Holiday Shell

# ─── Population Counts ───────────────────────────────────────────────────────
NUM_USERS       = 2_000
NUM_MERCHANTS   = 200
CARDS_PER_USER  = (1, 3)            # (min, max) cards a user can own

# ─── Fraud Mix ───────────────────────────────────────────────────────────────
# Approx number of fraud "incidents" per scenario
FRAUD_COUNTS = {
    "social_engineering":   40,
    "smurfing":             25,
    "remote_access":        40,
    "microloan_cashout":    30,
    "holiday_shell":         1,     # one burst event, 100 txns
    "pensioner_trap":       30,
    "rapid_funneling":      25,
    "salami_attack":        35,
    "account_takeover":     30,
    "telegram_scam":        35,
}

# ─── Geography ───────────────────────────────────────────────────────────────
UZBEKISTAN_REGIONS: dict[str, tuple[float, float]] = {
    "Tashkent":       (41.2995, 69.2401),
    "Samarkand":      (39.6547, 66.9597),
    "Fergana":        (40.3842, 71.7843),
    "Namangan":       (41.0011, 71.6722),
    "Andijan":        (40.7821, 72.3442),
    "Bukhara":        (39.7681, 64.4556),
    "Kashkadarya":    (38.8600, 65.7900),
    "Surkhandarya":   (37.9400, 67.5600),
    "Khorezm":        (41.5222, 60.6166),
    "Navoi":          (40.0840, 65.3792),
    "Syrdarya":       (40.8397, 68.6663),
    "Jizzakh":        (40.1158, 67.8422),
    "Karakalpakstan": (43.7662, 59.6773),
}
REGIONS = list(UZBEKISTAN_REGIONS.keys())

# ─── Banking ─────────────────────────────────────────────────────────────────
BANK_MFOS = ["00444", "00873", "01335", "00758", "00922",
             "01016", "00932", "01184", "00483", "00842"]

# Loan-issuing MFOs used in micro-loan cashout scenario
LOAN_MFO_CODES = ["00444", "00873", "01335"]

CARD_PREFIXES = {"Uzcard": "8600", "Humo": "9860"}

MONTHLY_INCOME_LIMIT = 30_000_000    # 30M UZS regulatory ceiling

# ─── MCC Codes ───────────────────────────────────────────────────────────────
MCC_CODES: dict[int, str] = {
    5411: "Grocery Stores",
    5812: "Eating Places / Restaurants",
    5947: "Gift, Card, Novelty & Souvenir Shops",
    5912: "Drug Stores and Pharmacies",
    4111: "Local & Suburban Transit",
    5999: "Miscellaneous Retail",
    6011: "Automated Cash Disbursements (ATM)",
    7011: "Hotels / Motels",
    5045: "Computers & Peripherals",
    5734: "Computer Software Stores",
    5651: "Family Clothing Stores",
    5641: "Children's / Infants' Wear Stores",
}

# ─── Merchant Names by MCC ───────────────────────────────────────────────────
MERCHANT_NAMES_BY_MCC: dict[int, list[str]] = {
    5411: ["Korzinka", "Makro", "Havas", "Next", "Baraka Market", "Smart", "Anhor Market"],
    5812: ["Evos", "Burger House", "Non Stop", "Plov Center", "Cafe Samarkand",
           "Diyor Restaurant", "Lagman House", "Shashlik Club"],
    5947: ["Humo Flowers", "Rose Garden", "Gift World", "Gullar Dunyosi",
           "Sovg'a Shop", "Bahor Flowers"],
    5912: ["Dori Darmon", "Pharmexim", "Med Pharma", "Narxoz Dorixona"],
    4111: ["Yandex Go", "Uzbus", "Metro Tashkent", "City Taxi"],
    5999: ["Texnomart", "MediaPark", "Olcha", "UCell Shop"],
    7011: ["Intercontinental Tashkent", "Wyndham Tashkent", "Samarkand Hotel",
           "Registan Plaza", "Bukhara Palace"],
    5045: ["Texnomart Online", "iSpace Uzbekistan", "Xiaomi Store"],
    5734: ["1C Uzbekistan", "SoftPro", "TechStore"],
    5651: ["Zara Tashkent", "H&M Uzbekistan", "LC Waikiki", "Adidas Store"],
    5641: ["Mothercare UZ", "Kids Brand", "Chicco Store"],
    6011: ["ATM Uzcard", "ATM Humo"],
}

# ─── Channels & Devices ──────────────────────────────────────────────────────
CHANNELS = ["P2P", "POS", "ATM", "Web"]

COMMON_DESCRIPTIONS = [
    "Qarz", "Yordam", "Osh uchun", "Sovg'a", "Oziq-ovqat",
    "Transport", "Dori", "Kommunal to'lov", "Uy ijarasi",
    "Bolalar uchun", "Telefon to'ldirish", "Internet to'lov",
    None, None, None,      # higher probability of no description
]

# ─── Legitimate Behavior Parameters ──────────────────────────────────────────
# Breakfast
BREAKFAST_PROB       = 0.30
BREAKFAST_MEAN_UZS   = 50_000
BREAKFAST_STD_UZS    = 10_000

# Lunch
LUNCH_PROB           = 0.95
LUNCH_MIN_UZS        = 50_000
LUNCH_MAX_UZS        = 150_000

# Family Dinner burst (once per 30-day cycle)
FAMILY_BURST_AMOUNT  = 1_000_000
FAMILY_BURST_MCC     = 5812

# Rural cash-out trigger
RURAL_BALANCE_TRIGGER   = 15_000_000
RURAL_ATM_MIN           = 5_000_000
RURAL_ATM_MAX           = 7_000_000
RURAL_BLACKOUT_MIN_H    = 48
RURAL_BLACKOUT_MAX_H    = 72
RURAL_TRIGGER_PROB      = 0.05

# Income buckets (monthly, UZS) — weights are population probabilities
INCOME_BUCKETS = [
    (1_000_000,  3_000_000, 0.20),   # Low
    (3_000_000,  7_000_000, 0.35),   # Lower-mid
    (7_000_000, 15_000_000, 0.30),   # Middle
    (15_000_000,25_000_000, 0.10),   # Upper-mid
    (25_000_000,29_000_000, 0.05),   # High (just below limit)
]

# ─── Fraud Scenario Parameters ────────────────────────────────────────────────
SMURFING_MULE_COUNT_RANGE    = (20, 30)
SMURFING_AMOUNT_RANGE        = (500_000, 2_000_000)
SMURFING_TARGET_INCOME       = 29_500_000   # just below 30M limit
SMURFING_WINDOW_HOURS        = 6

MICROLOAN_AMOUNTS            = [3_000_000, 5_000_000, 7_000_000, 10_000_000]
MICROLOAN_CASHOUT_SECONDS    = 30

SOCIAL_ENG_DRAIN_RATIO_RANGE = (0.80, 0.90)
SOCIAL_ENG_MAX_SECONDS       = 60

REMOTE_ACCESS_HOUR_RANGE     = (2, 4)     # 02:00 – 04:00
REMOTE_ACCESS_SESSION_MAX    = 5          # seconds

HOLIDAY_SHELL_BURST_COUNT    = 100
HOLIDAY_SHELL_BURST_HOURS    = 1

CHAIN_A_TO_B_MINUTES         = 5
CHAIN_B_TO_C_MINUTES         = 10

SALAMI_FAIL_AMOUNTS          = [10_000_000, 5_000_000, 3_000_000]
SALAMI_SUCCESS_RANGE         = (1_000_000, 2_000_000)

ATO_PROBE_COUNT_RANGE        = (10, 15)
ATO_PROBE_AMOUNTS            = [0, 100]

TELEGRAM_SCAM_DESCRIPTIONS   = ["Qarz", "Yordam", "Qarz berib tur", "Qarz kerak edi"]
