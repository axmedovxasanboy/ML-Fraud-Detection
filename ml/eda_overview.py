"""
ml/eda_overview.py
==================
Memory-safe Exploratory Data Analysis / data overview for the 7.6 GB
fraud-detection extract (ml/data/fraud_dataset.csv).

WHY DuckDB:
    The CSV is far too large to load into pandas. DuckDB reads it out-of-core
    (streams from disk, spills to disk), loads it ONCE into a local columnar
    database file (ml/data/eda.duckdb), then every aggregation runs fast over
    that table. pandas/matplotlib touch only small, bounded SAMPLES for plots.

WHAT IT PRODUCES (all small + shareable — hand these back to me):
    ml/eda_outputs/eda_report.md          <- human-readable report (read this first)
    ml/eda_outputs/*.csv                  <- summary tables
    ml/eda_outputs/figures/*.png          <- charts

HOW TO RUN:
    pip install duckdb            # the only missing dependency
    python ml/eda_overview.py     # run top-to-bottom
    # ...or open in VS Code / PyCharm / Jupyter and run the `# %%` cells.

NOTES:
    * First run loads the CSV into ml/data/eda.duckdb (a few minutes, shows a
      progress bar). Later runs reuse it instantly. Set FORCE_RELOAD = True to
      rebuild (e.g. after re-exporting the CSV).
    * Nothing here decides features or models. It only describes the data:
      size, distributions, skew, outliers, nulls, and class imbalance.
    * `fraud_scenario` is used here ONLY to break fraud down by type. It leaks
      the label and must never become a model feature.
"""

# %% ── 0. Config & dependency check ─────────────────────────────────────────
from __future__ import annotations
import sys
from pathlib import Path

ROOT     = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "ml" / "data"
OUT_DIR  = ROOT / "ml" / "eda_outputs"
FIG_DIR  = OUT_DIR / "figures"
DB_PATH  = DATA_DIR / "eda.duckdb"

# Pick the CSV: prefer fraud_dataset.csv, else the largest *.csv in ml/data/.
_default_csv = DATA_DIR / "fraud_dataset.csv"
if _default_csv.exists():
    CSV_PATH = _default_csv
else:
    csvs = sorted(DATA_DIR.glob("*.csv"), key=lambda p: p.stat().st_size, reverse=True)
    if not csvs:
        sys.exit(f"No CSV found in {DATA_DIR}. Put the export there first.")
    CSV_PATH = csvs[0]

FORCE_RELOAD = False        # True = rebuild eda.duckdb from the CSV
MEMORY_LIMIT = "4GB"        # DuckDB RAM ceiling (it spills to disk beyond this)
PLOT_SAMPLE  = 300_000      # max rows per class pulled into pandas for plots

OUT_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR.mkdir(parents=True, exist_ok=True)

try:
    import duckdb
except ModuleNotFoundError:
    sys.exit("Missing dependency. Run:  pip install duckdb")

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")               # headless — saves PNGs, no display needed
import matplotlib.pyplot as plt

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 60)
pd.set_option("display.float_format", lambda v: f"{v:,.4f}")

# Report accumulator -> written to eda_report.md at the end.
REPORT: list[str] = []
def md(line: str = ""):
    REPORT.append(line)
    print(line)

def emit_table(title: str, df: pd.DataFrame, csv_name: str | None = None, note: str = ""):
    md(f"\n## {title}\n")
    if note:
        md(note + "\n")
    md("```")
    md(df.to_string(index=False))
    md("```")
    if csv_name:
        df.to_csv(OUT_DIR / csv_name, index=False)

def savefig(name: str):
    plt.tight_layout()
    plt.savefig(FIG_DIR / name, dpi=120, bbox_inches="tight")
    plt.close()
    print(f"  [fig] {name}")

print(f"CSV : {CSV_PATH}  ({CSV_PATH.stat().st_size/1e9:.2f} GB)")
print(f"DB  : {DB_PATH}")
print(f"OUT : {OUT_DIR}")


# %% ── 1. Connect & load CSV into DuckDB (once) ──────────────────────────────
con = duckdb.connect(str(DB_PATH))
(OUT_DIR / ".duckdb_tmp").mkdir(exist_ok=True)
con.execute(f"SET memory_limit='{MEMORY_LIMIT}'")
con.execute(f"SET temp_directory='{(OUT_DIR / '.duckdb_tmp')}'")
con.execute("PRAGMA enable_progress_bar=true")

_have_tx = con.execute(
    "SELECT count(*) FROM information_schema.tables WHERE table_name='tx'"
).fetchone()[0]

if FORCE_RELOAD or not _have_tx:
    print("Loading CSV into DuckDB (one-time; progress bar below)...")
    con.execute("DROP TABLE IF EXISTS tx")
    # Read raw with auto types, then normalize: 't'/'f' booleans -> BOOLEAN,
    # strings -> TIMESTAMP/DATE/DOUBLE via TRY_CAST (bad cells become NULL).
    con.execute(f"""
        CREATE TABLE tx AS
        SELECT
            tx_id, sender_card_id, receiver_card_id, merchant_id, device_id,
            sender_user_id, receiver_user_id,
            TRY_CAST(timestamp AS TIMESTAMP)                 AS ts,
            TRY_CAST(amount_uzs AS DOUBLE)                   AS amount_uzs,
            channel, status,
            (lower(CAST(is_new_device AS VARCHAR)) IN ('t','true','1'))    AS is_new_device,
            TRY_CAST(session_duration AS BIGINT)             AS session_duration,
            description, lat_long,
            (lower(CAST(is_fraud AS VARCHAR)) IN ('t','true','1'))         AS is_fraud,
            fraud_scenario,
            sender_card_type,
            (lower(CAST(sender_is_virtual AS VARCHAR)) IN ('t','true','1'))AS sender_is_virtual,
            sender_bank_mfo, sender_account_status,
            TRY_CAST(sender_monthly_income AS DOUBLE)        AS sender_monthly_income,
            TRY_CAST(sender_card_created_at AS TIMESTAMP)    AS sender_card_created_at,
            sender_gender,
            TRY_CAST(sender_birth_date AS DATE)              AS sender_birth_date,
            sender_region,
            TRY_CAST(sender_registration_date AS TIMESTAMP)  AS sender_registration_date,
            TRY_CAST(merchant_mcc AS BIGINT)                 AS merchant_mcc,
            merchant_region,
            (lower(CAST(merchant_is_online AS VARCHAR)) IN ('t','true','1')) AS merchant_is_online,
            receiver_card_type,
            (lower(CAST(receiver_is_virtual AS VARCHAR)) IN ('t','true','1'))AS receiver_is_virtual,
            TRY_CAST(receiver_card_created_at AS TIMESTAMP)  AS receiver_card_created_at
        FROM read_csv_auto('{CSV_PATH.as_posix()}', header=true, sample_size=200000)
    """)
    print("Load complete.")
else:
    print("Reusing existing tx table (set FORCE_RELOAD=True to rebuild).")

# Derived view: time parts, ages, ratios, flags, parsed lat/lon.
con.execute("""
    CREATE OR REPLACE VIEW txd AS
    SELECT *,
        CAST(is_fraud AS INT)                                      AS is_fraud_i,
        hour(ts)                                                   AS hour,
        dayofweek(ts)                                              AS dow,          -- 0=Sun..6=Sat
        (hour(ts) < 5 OR hour(ts) >= 23)                           AS is_night,
        date_diff('day',  sender_card_created_at, ts)              AS card_age_days,
        date_diff('day',  receiver_card_created_at, ts)            AS receiver_age_days,
        date_diff('year', sender_birth_date, ts)                   AS user_age_years,
        amount_uzs / NULLIF(sender_monthly_income, 0)              AS amount_to_income,
        (session_duration IS NOT NULL AND session_duration < 5)    AS short_session,
        (status = 'Failed')                                        AS is_failed,
        (receiver_card_id IS NOT NULL)                             AS has_receiver,
        (merchant_id IS NOT NULL)                                  AS has_merchant,
        (description IS NOT NULL)                                  AS has_description,
        (lower(coalesce(description,'')) LIKE '%qarz%')            AS desc_qarz,
        (lower(coalesce(description,'')) LIKE '%yordam%')          AS desc_yordam,
        TRY_CAST(split_part(lat_long, ',', 1) AS DOUBLE)           AS lat,
        TRY_CAST(split_part(lat_long, ',', 2) AS DOUBLE)           AS lon
    FROM tx
""")

# Region centroids (for distance-from-home) — from project config.py.
con.execute("DROP TABLE IF EXISTS region_centroid")
con.execute("CREATE TABLE region_centroid(region VARCHAR, hlat DOUBLE, hlon DOUBLE)")
con.execute("""INSERT INTO region_centroid VALUES
    ('Tashkent',41.2995,69.2401),('Samarkand',39.6547,66.9597),('Fergana',40.3842,71.7843),
    ('Namangan',41.0011,71.6722),('Andijan',40.7821,72.3442),('Bukhara',39.7681,64.4556),
    ('Kashkadarya',38.8600,65.7900),('Surkhandarya',37.9400,67.5600),('Khorezm',41.5222,60.6166),
    ('Navoi',40.0840,65.3792),('Syrdarya',40.8397,68.6663),('Jizzakh',40.1158,67.8422),
    ('Karakalpakstan',43.7662,59.6773)""")

def q(sql: str) -> pd.DataFrame:
    return con.execute(sql).df()

md(f"# EDA / Data Overview — `{CSV_PATH.name}`")
md(f"\n_Source: `{CSV_PATH}` ({CSV_PATH.stat().st_size/1e9:.2f} GB). "
   f"All stats are over the FULL dataset (DuckDB); plots use bounded samples._")


# %% ── 2. Shape, keys, integrity ─────────────────────────────────────────────
n_rows = q("SELECT count(*) AS n FROM tx").n.iloc[0]
md(f"\n## 1. Size & integrity\n")
md(f"- **Rows (transactions):** {n_rows:,}")
md(f"- **Columns:** 31 raw (+ derived in the analysis view)")

distinct = q("""
    SELECT
        approx_count_distinct(sender_card_id)   AS sender_cards,
        approx_count_distinct(sender_user_id)   AS users,
        approx_count_distinct(receiver_card_id) AS receiver_cards,
        approx_count_distinct(merchant_id)      AS merchants,
        approx_count_distinct(device_id)        AS devices,
        approx_count_distinct(tx_id)            AS distinct_tx_ids
    FROM tx
""")
emit_table("Distinct entities (approx.)", distinct, "distinct_entities.csv")
dup_tx = n_rows - int(distinct.distinct_tx_ids.iloc[0])
md(f"\n- **Duplicate tx_id (approx):** {dup_tx:,} "
   f"({'OK — unique key' if abs(dup_tx) < n_rows*0.001 else 'WARNING — investigate'})")

span = q("""
    SELECT min(ts) AS first_ts, max(ts) AS last_ts,
           date_diff('day', min(ts), max(ts)) AS span_days
    FROM tx
""")
emit_table("Time span", span, "time_span.csv")

amt_health = q("""
    SELECT
        sum(CASE WHEN amount_uzs IS NULL THEN 1 ELSE 0 END) AS amount_null,
        sum(CASE WHEN amount_uzs = 0    THEN 1 ELSE 0 END)  AS amount_zero,
        sum(CASE WHEN amount_uzs < 0    THEN 1 ELSE 0 END)  AS amount_negative,
        min(amount_uzs) AS amount_min, max(amount_uzs) AS amount_max
    FROM tx
""")
emit_table("Amount sanity (zeros are real — balance-probe fraud)", amt_health, "amount_sanity.csv")


# %% ── 3. Class imbalance (the headline) ─────────────────────────────────────
bal = q("""
    SELECT is_fraud, count(*) AS n,
           round(100.0*count(*)/sum(count(*)) OVER (), 5) AS pct
    FROM tx GROUP BY is_fraud ORDER BY is_fraud
""")
emit_table("2. Class balance — is_fraud", bal, "class_balance.csv")

n_fraud = int(q("SELECT count(*) n FROM tx WHERE is_fraud").n.iloc[0])
n_legit = n_rows - n_fraud
overall_rate = n_fraud / n_rows if n_rows else 0.0
imb = (n_legit / n_fraud) if n_fraud else float("inf")
md(f"\n- **Fraud:** {n_fraud:,}  |  **Legit:** {n_legit:,}")
md(f"- **Fraud rate:** {overall_rate*100:.4f}%")
md(f"- **Imbalance ratio (legit:fraud):** {imb:,.0f} : 1")
md(f"- _Implication: accuracy is meaningless here; evaluate with PR-AUC / "
   f"Precision@K / recall at fixed precision. Stratify every split by is_fraud._")

scen = q("""
    SELECT coalesce(fraud_scenario, '(legit)') AS scenario,
           count(*) AS n,
           round(100.0*count(*)/(SELECT count(*) FROM tx WHERE is_fraud), 2) AS pct_of_fraud
    FROM tx WHERE is_fraud GROUP BY 1 ORDER BY n DESC
""")
emit_table("Fraud broken down by scenario", scen, "scenario_balance.csv",
           note="How the (tiny) positive class splits across the 10 attack types. "
                "Rare scenarios are the hardest to learn.")


# %% ── 4. Missing values ─────────────────────────────────────────────────────
raw_cols = [
    "tx_id","sender_card_id","receiver_card_id","merchant_id","device_id",
    "sender_user_id","receiver_user_id","ts","amount_uzs","channel","status",
    "is_new_device","session_duration","description","lat_long","is_fraud",
    "fraud_scenario","sender_card_type","sender_is_virtual","sender_bank_mfo",
    "sender_account_status","sender_monthly_income","sender_card_created_at",
    "sender_gender","sender_birth_date","sender_region","sender_registration_date",
    "merchant_mcc","merchant_region","merchant_is_online","receiver_card_type",
    "receiver_is_virtual","receiver_card_created_at",
]
null_sel = ",\n".join(
    f"  count(*) - count({c}) AS \"{c}\"" for c in raw_cols
)
nulls = q(f"SELECT\n{null_sel}\nFROM tx").T.reset_index()
nulls.columns = ["column", "n_null"]
nulls["pct_null"] = (100.0 * nulls["n_null"] / n_rows).round(3)
nulls = nulls.sort_values("n_null", ascending=False)
emit_table("3. Missing values per column", nulls, "null_summary.csv",
           note="Nulls here are mostly STRUCTURAL: merchant_* is null for P2P/ATM, "
                "receiver_* is null for merchant payments. Their presence is signal — "
                "do not blindly impute.")


# %% ── 5. Numeric distributions (overall + by class) ─────────────────────────
NUMERIC = [
    "amount_uzs", "session_duration", "sender_monthly_income",
    "amount_to_income", "card_age_days", "user_age_years", "receiver_age_days",
]
_stat = lambda c: f"""
    count({c}) AS n, avg({c}) AS mean, stddev_samp({c}) AS std,
    min({c}) AS min, quantile_cont({c},0.01) AS p01, quantile_cont({c},0.25) AS p25,
    median({c}) AS p50, quantile_cont({c},0.75) AS p75, quantile_cont({c},0.95) AS p95,
    quantile_cont({c},0.99) AS p99, quantile_cont({c},0.999) AS p999, max({c}) AS max,
    skewness({c}) AS skew
"""
rows = []
for c in NUMERIC:
    overall = q(f"SELECT 'all' AS cls, {_stat(c)} FROM txd")
    byclass = q(f"""SELECT CASE WHEN is_fraud THEN 'fraud' ELSE 'legit' END AS cls,
                    {_stat(c)} FROM txd GROUP BY is_fraud""")
    part = pd.concat([overall, byclass], ignore_index=True)
    part.insert(0, "feature", c)
    rows.append(part)
numeric_summary = pd.concat(rows, ignore_index=True)
emit_table("4. Numeric summary (per feature, by class)", numeric_summary,
           "numeric_summary.csv",
           note="Compare 'fraud' vs 'legit' rows. Big skew (skew>>0) and a large "
                "gap between p99 and max flag heavy right-tails / outliers. "
                "amount_to_income > 1 means a single tx exceeds monthly income.")


# %% ── 6. Outliers (amount focus) ───────────────────────────────────────────
fences = q("""
    WITH s AS (SELECT quantile_cont(amount_uzs,0.25) q1,
                      quantile_cont(amount_uzs,0.75) q3 FROM txd WHERE amount_uzs IS NOT NULL)
    SELECT q1, q3, (q3-q1) AS iqr, q3 + 1.5*(q3-q1) AS upper_fence FROM s
""")
uf = float(fences.upper_fence.iloc[0])
out = q(f"""
    SELECT CASE WHEN is_fraud THEN 'fraud' ELSE 'legit' END AS cls,
           count(*) AS n,
           sum(CASE WHEN amount_uzs > {uf} THEN 1 ELSE 0 END) AS n_above_iqr_fence,
           round(100.0*avg(CASE WHEN amount_uzs > {uf} THEN 1 ELSE 0 END), 4) AS pct_above_fence,
           sum(CASE WHEN amount_uzs > 10000000 THEN 1 ELSE 0 END) AS n_above_10M
    FROM txd GROUP BY is_fraud
""")
emit_table("5. Amount outliers (IQR upper fence = {:,.0f} UZS)".format(uf), out,
           "amount_outliers.csv",
           note="Fraud is expected to over-represent the high-amount tail (drains) AND "
                "the zero tail (balance probes). Both matter.")
top_amounts = q("""
    SELECT amount_uzs, channel, status, is_fraud, fraud_scenario
    FROM txd ORDER BY amount_uzs DESC LIMIT 20
""")
emit_table("Top-20 largest amounts", top_amounts, "top_amounts.csv")


# %% ── 7. Categorical breakdowns + fraud rate (signal preview) ──────────────
CATEGORICAL = [
    "channel", "status", "sender_card_type", "sender_account_status",
    "sender_gender", "sender_region", "sender_bank_mfo",
    "merchant_mcc", "merchant_region", "receiver_card_type",
]
cat_rows = []
for c in CATEGORICAL:
    d = q(f"""
        SELECT '{c}' AS feature, CAST({c} AS VARCHAR) AS value,
               count(*) AS n, sum(is_fraud_i) AS fraud_n,
               avg(is_fraud_i) AS fraud_rate
        FROM txd GROUP BY {c} ORDER BY n DESC LIMIT 25
    """)
    cat_rows.append(d)
cat = pd.concat(cat_rows, ignore_index=True)
cat["lift_vs_base"] = (cat["fraud_rate"] / overall_rate).round(2) if overall_rate else np.nan
emit_table("6. Categorical value counts + fraud rate + lift", cat,
           "categorical_fraud_rates.csv",
           note="fraud_rate = fraud / total within that category value. "
                "lift_vs_base = how many times the overall fraud rate. "
                "High-lift values are where the signal lives.")


# %% ── 8. Boolean / flag signals ────────────────────────────────────────────
FLAGS = [
    "is_new_device", "sender_is_virtual", "receiver_is_virtual",
    "merchant_is_online", "is_night", "short_session", "is_failed",
    "has_receiver", "has_merchant", "has_description", "desc_qarz", "desc_yordam",
]
flag_rows = []
for f in FLAGS:
    d = q(f"""
        SELECT '{f}' AS flag, CAST({f} AS VARCHAR) AS value,
               count(*) AS n, sum(is_fraud_i) AS fraud_n, avg(is_fraud_i) AS fraud_rate
        FROM txd GROUP BY {f} ORDER BY {f}
    """)
    flag_rows.append(d)
flags = pd.concat(flag_rows, ignore_index=True)
flags["lift_vs_base"] = (flags["fraud_rate"] / overall_rate).round(2) if overall_rate else np.nan
emit_table("7. Boolean flag signals (fraud rate when true vs false)", flags,
           "boolean_signals.csv")


# %% ── 9. Geo distance from home region ─────────────────────────────────────
geo = q("""
    WITH g AS (
        SELECT t.is_fraud_i,
               6371.0 * 2 * asin(sqrt(
                   power(sin(radians((rc.hlat - t.lat)/2)), 2) +
                   cos(radians(t.lat)) * cos(radians(rc.hlat)) *
                   power(sin(radians((rc.hlon - t.lon)/2)), 2)
               )) AS dist_km
        FROM txd t LEFT JOIN region_centroid rc ON rc.region = t.sender_region
        WHERE t.lat IS NOT NULL AND t.lon IS NOT NULL AND rc.hlat IS NOT NULL
    )
    SELECT CASE WHEN is_fraud_i=1 THEN 'fraud' ELSE 'legit' END AS cls,
           count(*) AS n, avg(dist_km) AS mean_km, median(dist_km) AS p50_km,
           quantile_cont(dist_km,0.95) AS p95_km, quantile_cont(dist_km,0.99) AS p99_km,
           max(dist_km) AS max_km,
           round(100.0*avg(CASE WHEN dist_km > 100 THEN 1 ELSE 0 END), 3) AS pct_over_100km
    FROM g GROUP BY is_fraud_i
""")
emit_table("8. Distance from home region (km)", geo, "geo_distance.csv",
           note="Transaction geolocated vs the cardholder's home-region centroid. "
                "Impossible-travel / far-from-home is a classic fraud signal.")


# %% ── 10. Temporal patterns ────────────────────────────────────────────────
by_month = q("""
    SELECT date_trunc('month', ts) AS month, count(*) AS n,
           sum(is_fraud_i) AS fraud_n, avg(is_fraud_i) AS fraud_rate
    FROM txd GROUP BY 1 ORDER BY 1
""")
by_month.to_csv(OUT_DIR / "time_by_month.csv", index=False)
by_hour = q("""
    SELECT hour, count(*) AS n, sum(is_fraud_i) AS fraud_n, avg(is_fraud_i) AS fraud_rate
    FROM txd GROUP BY hour ORDER BY hour
""")
by_hour.to_csv(OUT_DIR / "time_by_hour.csv", index=False)
by_dow = q("""
    SELECT dow, count(*) AS n, sum(is_fraud_i) AS fraud_n, avg(is_fraud_i) AS fraud_rate
    FROM txd GROUP BY dow ORDER BY dow
""")
by_dow.to_csv(OUT_DIR / "time_by_dow.csv", index=False)
emit_table("9. Fraud rate by hour of day", by_hour, note="Night hours often spike.")


# %% ── 11. Plots (bounded samples + SQL aggregates) ─────────────────────────
print("Rendering figures...")

# 11a. Class balance (log scale).
ax = bal.assign(label=bal.is_fraud.map({False: "legit", True: "fraud"})).plot(
    x="label", y="n", kind="bar", legend=False, color=["#4C72B0", "#C44E52"])
ax.set_yscale("log"); ax.set_ylabel("rows (log)"); ax.set_title("Class balance")
savefig("01_class_balance.png")

# 11b. Fraud by scenario.
ax = scen[scen.scenario != "(legit)"].plot(x="scenario", y="n", kind="barh",
                                            legend=False, color="#C44E52")
ax.set_xlabel("fraud transactions"); ax.set_title("Fraud count by scenario")
savefig("02_fraud_by_scenario.png")

# 11c. Amount distribution by order of magnitude (full data, exact).
decade = q("""
    SELECT floor(log10(amount_uzs)) AS log10_amount, is_fraud,
           count(*) AS n
    FROM txd WHERE amount_uzs > 0 GROUP BY 1,2 ORDER BY 1
""")
piv = decade.pivot_table(index="log10_amount", columns="is_fraud", values="n", fill_value=0)
piv = piv.reindex(columns=[c for c in (False, True) if c in piv.columns])
_colors = ["#4C72B0" if c is False else "#C44E52" for c in piv.columns]
piv.plot(kind="bar", logy=True, color=_colors)
plt.xlabel("log10(amount_uzs)"); plt.ylabel("count (log)")
plt.title("Amount distribution by magnitude (full data)")
plt.legend(["legit" if c is False else "fraud" for c in piv.columns])
savefig("03_amount_magnitude.png")

# 11d. Fraud rate by hour.
ax = by_hour.plot(x="hour", y="fraud_rate", kind="line", marker="o",
                  legend=False, color="#C44E52")
ax.set_ylabel("fraud rate"); ax.set_title("Fraud rate by hour of day")
savefig("04_fraud_rate_by_hour.png")

# 11e. Monthly volume + fraud rate (dual axis).
fig, ax1 = plt.subplots()
ax1.bar(range(len(by_month)), by_month.n, color="#4C72B0", alpha=0.6)
ax1.set_ylabel("transactions", color="#4C72B0")
ax1.set_xticks(range(len(by_month)))
ax1.set_xticklabels([d.strftime("%Y-%m") for d in by_month.month], rotation=90)
ax2 = ax1.twinx()
ax2.plot(range(len(by_month)), by_month.fraud_rate, color="#C44E52", marker="o")
ax2.set_ylabel("fraud rate", color="#C44E52")
plt.title("Monthly volume & fraud rate")
savefig("05_monthly_volume_fraud_rate.png")

# 11f. Null percentage bar.
nz = nulls[nulls.pct_null > 0]
if len(nz):
    ax = nz.plot(x="column", y="pct_null", kind="barh", legend=False, color="#8172B2")
    ax.set_xlabel("% null"); ax.set_title("Missing values by column")
    savefig("06_missing_values.png")

# --- Bounded sample for distribution/correlation plots ---
sample = q(f"""
    SELECT * FROM (SELECT * FROM txd WHERE is_fraud)          USING SAMPLE {PLOT_SAMPLE} ROWS
    UNION ALL
    SELECT * FROM (SELECT * FROM txd WHERE NOT is_fraud)      USING SAMPLE {PLOT_SAMPLE} ROWS
""")
print(f"  plot sample: {len(sample):,} rows "
      f"({int(sample.is_fraud.sum()):,} fraud / {int((~sample.is_fraud).sum()):,} legit)")

# 11g. log1p(amount) histogram fraud vs legit (sample).
plt.figure()
for val, color, lab in [(False, "#4C72B0", "legit"), (True, "#C44E52", "fraud")]:
    s = sample.loc[sample.is_fraud == val, "amount_uzs"].clip(lower=0)
    plt.hist(np.log1p(s), bins=60, alpha=0.5, density=True, color=color, label=lab)
plt.xlabel("log1p(amount_uzs)"); plt.ylabel("density")
plt.title("Amount shape: fraud vs legit (sample)"); plt.legend()
savefig("07_amount_hist_by_class.png")

# 11h. Correlation heatmap of numeric+flag features (sample).
corr_cols = ["amount_uzs", "log1p_amount", "session_duration", "sender_monthly_income",
             "amount_to_income", "card_age_days", "user_age_years",
             "is_new_device", "is_night", "short_session", "is_failed",
             "sender_is_virtual", "receiver_is_virtual", "has_receiver",
             "desc_qarz", "desc_yordam", "is_fraud_i"]
samp = sample.copy()
samp["log1p_amount"] = np.log1p(samp["amount_uzs"].clip(lower=0))
for b in ["is_new_device","is_night","short_session","is_failed","sender_is_virtual",
          "receiver_is_virtual","has_receiver","desc_qarz","desc_yordam"]:
    samp[b] = samp[b].astype(float)
cm = samp[[c for c in corr_cols if c in samp.columns]].corr(numeric_only=True)
plt.figure(figsize=(10, 8))
plt.imshow(cm, cmap="coolwarm", vmin=-1, vmax=1)
plt.colorbar(fraction=0.046)
plt.xticks(range(len(cm)), cm.columns, rotation=90, fontsize=7)
plt.yticks(range(len(cm)), cm.columns, fontsize=7)
plt.title("Correlation (sample) — last row/col = is_fraud")
savefig("08_correlation_heatmap.png")
cm.to_csv(OUT_DIR / "correlation_sample.csv")


# %% ── 12. Write report ─────────────────────────────────────────────────────
md("\n## 10. Figures\n")
for p in sorted(FIG_DIR.glob("*.png")):
    md(f"- `figures/{p.name}`")

md("\n## Headline takeaways (auto-generated)\n")
md(f"- {n_rows:,} transactions over {int(span.span_days.iloc[0])} days.")
md(f"- Severe imbalance: {imb:,.0f}:1 (fraud = {overall_rate*100:.4f}%). "
   f"Use PR-AUC / Precision@K, stratified + TEMPORAL splits, and class weighting.")
md(f"- Fraud splits across {len(scen)-0} scenario buckets; rare ones will be hardest.")
md("- Inspect `categorical_fraud_rates.csv` & `boolean_signals.csv` for the highest-lift "
   "signals — these preview which raw columns carry predictive power.")
md("- Heavy right-tail in amount (see skew in numeric_summary.csv) → expect to need "
   "log transforms / robust scaling later.")

report_path = OUT_DIR / "eda_report.md"
report_path.write_text("\n".join(REPORT), encoding="utf-8")
print(f"\nDONE. Report -> {report_path}")
print(f"Summary CSVs + figures -> {OUT_DIR}")
con.close()
