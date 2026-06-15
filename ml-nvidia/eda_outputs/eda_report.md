# EDA / Data Overview — `fraud_dataset.csv`

_Source: `/home/dilmurod/ml/data/fraud_dataset.csv` (8.13 GB). All stats are over the FULL dataset (DuckDB); plots use bounded samples._

## 1. Size & integrity

- **Rows (transactions):** 22,067,340
- **Columns:** 31 raw (+ derived in the analysis view)

## Distinct entities (approx.)

```
 sender_cards  users  receiver_cards  merchants  devices  distinct_tx_ids
        28472  15022            8365       1170   415526         21807258
```

- **Duplicate tx_id (approx):** 260,082 (WARNING — investigate)

## Time span

```
           first_ts             last_ts  span_days
2024-01-01 02:01:14 2026-05-15 23:59:54        865
```

## Amount sanity (zeros are real — balance-probe fraud)

```
 amount_null  amount_zero  amount_negative  amount_min      amount_max
      0.0000   1,750.0000           0.0000      0.0000 79,082,762.1300
```

## 2. Class balance — is_fraud

```
 is_fraud        n     pct
    False 21291432 96.4839
     True   775908  3.5161
```

- **Fraud:** 775,908  |  **Legit:** 21,291,432
- **Fraud rate:** 3.5161%
- **Imbalance ratio (legit:fraud):** 27 : 1
- _Implication: accuracy is meaningless here; evaluate with PR-AUC / Precision@K / recall at fixed precision. Stratify every split by is_fraud._

## Fraud broken down by scenario

How the (tiny) positive class splits across the 10 attack types. Rare scenarios are the hardest to learn.

```
          scenario      n  pct_of_fraud
 microloan_cashout 360780       46.5000
          smurfing 186238       24.0000
    pensioner_trap 180390       23.2500
social_engineering  34352        4.4300
  account_takeover   3951        0.5100
     remote_access   3533        0.4600
     telegram_scam   3165        0.4100
     salami_attack   1572        0.2000
     holiday_shell   1000        0.1300
   rapid_funneling    927        0.1200
```

## 3. Missing values per column

Nulls here are mostly STRUCTURAL: merchant_* is null for P2P/ATM, receiver_* is null for merchant payments. Their presence is signal — do not blindly impute.

```
                  column   n_null  pct_null
receiver_card_created_at 21546519   97.6400
        receiver_user_id 21546519   97.6400
        receiver_card_id 21546519   97.6400
     receiver_is_virtual 21546519   97.6400
      receiver_card_type 21546519   97.6400
          fraud_scenario 21291432   96.4840
             description 20074097   90.9670
             merchant_id  2186718    9.9090
      merchant_is_online  2186718    9.9090
         merchant_region  2186718    9.9090
            merchant_mcc  2186718    9.9090
        session_duration   435431    1.9730
          sender_user_id        0    0.0000
   sender_monthly_income        0    0.0000
               device_id        0    0.0000
sender_registration_date        0    0.0000
           sender_region        0    0.0000
       sender_birth_date        0    0.0000
           sender_gender        0    0.0000
  sender_card_created_at        0    0.0000
         sender_bank_mfo        0    0.0000
   sender_account_status        0    0.0000
                      ts        0    0.0000
       sender_is_virtual        0    0.0000
        sender_card_type        0    0.0000
          sender_card_id        0    0.0000
                is_fraud        0    0.0000
                lat_long        0    0.0000
           is_new_device        0    0.0000
                  status        0    0.0000
                 channel        0    0.0000
              amount_uzs        0    0.0000
                   tx_id        0    0.0000
```

## 4. Numeric summary (per feature, by class)

Compare 'fraud' vs 'legit' rows. Big skew (skew>>0) and a large gap between p99 and max flag heavy right-tails / outliers. amount_to_income > 1 means a single tx exceeds monthly income.

```
              feature   cls        n            mean            std          min            p01             p25             p50             p75             p95             p99            p999             max    skew
           amount_uzs   all 22067340    308,666.6901 1,147,045.1295       0.0000     7,227.6517     57,633.6400    101,715.1550    151,809.5675    476,900.2470  6,735,319.1515 10,000,000.0000 79,082,762.1300 10.3178
           amount_uzs fraud   775908  3,429,522.4654 4,052,505.6016       0.0000       100.0000    439,920.5000  1,211,466.6500  5,000,000.0000 10,000,000.0000 10,000,000.0000 39,517,574.9628 79,082,762.1300  3.0166
           amount_uzs legit 21291432    194,935.6380   630,320.3583   5,000.0000     7,406.1262     56,850.3600     98,844.7450    145,797.1700    416,447.5505  5,209,150.3781  6,821,735.4860  6,999,998.6200  8.9788
     session_duration   all 21631909        154.4942        82.5364       1.0000         5.0000         83.0000        152.0000        226.0000        286.0000        298.0000        300.0000        300.0000  0.0541
     session_duration fraud   594209          9.7757         8.3896       1.0000         1.0000          4.0000          7.0000         14.0000         27.0000         30.0000         76.0000         90.0000  2.0047
     session_duration legit 21037700        158.5818        79.9651       5.0000        27.0000         89.0000        156.0000        228.0000        286.0000        298.0000        300.0000        300.0000  0.0768
sender_monthly_income   all 22067340 17,459,529.5886 9,578,838.0249       0.0000 2,755,669.1400  8,697,879.6600 16,395,959.9900 29,140,078.5300 29,500,000.0000 30,570,552.3500 37,795,539.2700 47,486,917.7800  0.0789
sender_monthly_income fraud   775908 28,156,549.2058 3,885,506.3404 354,250.5500 4,422,178.0400 28,926,246.5400 29,500,000.0000 29,500,000.0000 29,500,000.0000 30,516,428.8300 37,036,291.8100 47,486,917.7800 -4.2648
sender_monthly_income legit 21291432 17,069,705.9686 9,498,725.1289       0.0000 2,688,091.6100  8,492,245.8600 15,926,978.3800 28,886,085.2700 29,500,000.0000 30,570,552.3500 37,795,539.2700 47,486,917.7800  0.1451
     amount_to_income   all 22038252          0.0195         0.0851       0.0000         0.0004          0.0034          0.0072          0.0156          0.0394          0.3145          1.0332         24.9754 46.1778
     amount_to_income fraud   775908          0.1374         0.2445       0.0000         0.0000          0.0154          0.0469          0.2373          0.3430          0.9834          2.9035         23.1272 11.2754
     amount_to_income legit 21262344          0.0152         0.0692       0.0001         0.0004          0.0034          0.0069          0.0148          0.0344          0.1920          0.8689         24.9754 68.3497
        card_age_days   all 22067340        367.1483       151.0884       0.0000        51.0000        260.0000        366.0000        474.0000        617.0000        684.0000        944.0000      1,230.0000  0.1086
        card_age_days fraud   775908        371.2808       152.2647       0.0000        51.0000        262.0000        371.0000        481.0000        626.0000        690.0000        721.0000        730.0000 -0.0108
        card_age_days legit 21291432        366.9977       151.0432       0.0000        51.0000        259.0000        366.0000        473.0000        617.0000        683.0000        951.0000      1,230.0000  0.1130
       user_age_years   all 22067340         42.0738        13.6818      18.0000        18.0000         31.0000         41.0000         51.0000         68.0000         74.0000         75.0000         77.0000  0.3899
       user_age_years fraud   775908         41.6670        12.8449      18.0000        18.0000         32.0000         41.0000         49.0000         67.0000         74.0000         75.0000         75.0000  0.4464
       user_age_years legit 21291432         42.0887        13.7111      18.0000        18.0000         31.0000         41.0000         51.0000         69.0000         74.0000         75.0000         77.0000  0.3877
    receiver_age_days   all   520821        380.8041       173.8414       0.0000        54.0000        263.0000        373.0000        485.0000        646.0000        996.0000      1,206.0000      1,230.0000  0.8570
    receiver_age_days legit     8636      1,045.1607       108.6298     865.0000       871.0000        946.0000      1,043.0000      1,141.0000      1,208.0000      1,226.0000      1,230.0000      1,230.0000  0.0446
    receiver_age_days fraud   512185        369.6023       151.5386       0.0000        54.0000        260.0000        370.0000        478.0000        623.0000        689.0000        718.0000        730.0000  0.0028
```

## 5. Amount outliers (IQR upper fence = 293,073 UZS)

Fraud is expected to over-represent the high-amount tail (drains) AND the zero tail (balance probes). Both matter.

```
  cls        n  n_above_iqr_fence  pct_above_fence  n_above_10M
legit 21291432     2,445,244.0000          11.4846       0.0000
fraud   775908       647,015.0000          83.3881   6,978.0000
```

## Top-20 largest amounts

```
     amount_uzs channel  status  is_fraud     fraud_scenario
79,082,762.1300     P2P Success      True social_engineering
75,831,125.7300     P2P Success      True social_engineering
75,575,006.3100     P2P Success      True social_engineering
74,568,571.6100     P2P Success      True social_engineering
74,429,932.8400     P2P Success      True social_engineering
74,423,520.6600     P2P Success      True social_engineering
74,375,767.3000     P2P Success      True social_engineering
74,133,102.3100     P2P Success      True social_engineering
73,074,711.2400     P2P Success      True social_engineering
72,719,621.9200     P2P Success      True social_engineering
72,691,609.3700     P2P Success      True social_engineering
72,681,507.0000     P2P Success      True social_engineering
72,655,036.8300     P2P Success      True social_engineering
72,445,229.6300     P2P Success      True social_engineering
72,261,172.0900     P2P Success      True social_engineering
71,639,679.4800     P2P Success      True social_engineering
71,104,262.9200     P2P Success      True social_engineering
70,853,440.0500     P2P Success      True social_engineering
70,834,717.2000     P2P Success      True social_engineering
70,749,184.2800     P2P Success      True social_engineering
```

## 6. Categorical value counts + fraud rate + lift

fraud_rate = fraud / total within that category value. lift_vs_base = how many times the overall fraud rate. High-lift values are where the signal lives.

```
              feature          value        n      fraud_n  fraud_rate  lift_vs_base
              channel            POS 19691551   1,000.0000      0.0001        0.0000
              channel            P2P  1927216 572,565.0000      0.2971        8.4500
              channel            ATM   242270     309.0000      0.0013        0.0400
              channel            Web   206303 202,034.0000      0.9793       27.8500
               status        Success 22066161 774,729.0000      0.0351        1.0000
               status         Failed     1179   1,179.0000      1.0000       28.4400
     sender_card_type           Humo 11289554 487,385.0000      0.0432        1.2300
     sender_card_type         Uzcard 10777786 288,523.0000      0.0268        0.7600
sender_account_status         Active 22067340 775,908.0000      0.0352        1.0000
        sender_gender              M 11995294 360,479.0000      0.0301        0.8500
        sender_gender              F 10072046 415,429.0000      0.0412        1.1700
        sender_region        Jizzakh  1774112  90,639.0000      0.0511        1.4500
        sender_region Karakalpakstan  1740282  57,658.0000      0.0331        0.9400
        sender_region    Kashkadarya  1727199  39,422.0000      0.0228        0.6500
        sender_region          Navoi  1723125  68,326.0000      0.0397        1.1300
        sender_region       Syrdarya  1719484  77,184.0000      0.0449        1.2800
        sender_region      Samarkand  1719115  54,375.0000      0.0316        0.9000
        sender_region        Bukhara  1708192  49,239.0000      0.0288        0.8200
        sender_region        Khorezm  1683823  73,356.0000      0.0436        1.2400
        sender_region       Tashkent  1681207  69,933.0000      0.0416        1.1800
        sender_region       Namangan  1672712  63,216.0000      0.0378        1.0700
        sender_region        Andijan  1654881  53,696.0000      0.0324        0.9200
        sender_region        Fergana  1642754  46,686.0000      0.0284        0.8100
        sender_region   Surkhandarya  1620454  32,178.0000      0.0199        0.5600
      sender_bank_mfo          00444  3955195 300,507.0000      0.0760        2.1600
      sender_bank_mfo          01335  3884715 251,560.0000      0.0648        1.8400
      sender_bank_mfo          00873  3786861 214,468.0000      0.0566        1.6100
      sender_bank_mfo          00932  1526417   1,454.0000      0.0010        0.0300
      sender_bank_mfo          01016  1505177   1,306.0000      0.0009        0.0200
      sender_bank_mfo          01184  1494383   1,144.0000      0.0008        0.0200
      sender_bank_mfo          00922  1484144   1,389.0000      0.0009        0.0300
      sender_bank_mfo          00842  1481914   1,350.0000      0.0009        0.0300
      sender_bank_mfo          00483  1478244   1,611.0000      0.0011        0.0300
      sender_bank_mfo          00758  1470290   1,119.0000      0.0008        0.0200
         merchant_mcc           5812 12026597   9,945.0000      0.0008        0.0200
         merchant_mcc           5411  4006458   9,780.0000      0.0024        0.0700
         merchant_mcc           4111  2188020       0.0000      0.0000        0.0000
         merchant_mcc            NaN  2186718 594,518.0000      0.2719        7.7300
         merchant_mcc           5912  1226595  20,092.0000      0.0164        0.4700
         merchant_mcc           5999   385156  98,006.0000      0.2545        7.2400
         merchant_mcc           5045    27179  26,179.0000      0.9632       27.3900
         merchant_mcc           5947    12447  11,045.0000      0.8874       25.2400
         merchant_mcc           5734     6866   6,343.0000      0.9238       26.2700
         merchant_mcc           5651      655       0.0000      0.0000        0.0000
         merchant_mcc           7011      649       0.0000      0.0000        0.0000
      merchant_region            NaN  2186718 594,518.0000      0.2719        7.7300
      merchant_region    Kashkadarya  1814524      36.0000      0.0000        0.0000
      merchant_region        Khorezm  1640602   9,380.0000      0.0057        0.1600
      merchant_region        Fergana  1579326   3,238.0000      0.0021        0.0600
      merchant_region      Samarkand  1556361      33.0000      0.0000        0.0000
      merchant_region       Tashkent  1536358  14,343.0000      0.0093        0.2700
      merchant_region          Navoi  1532789   9,313.0000      0.0061        0.1700
      merchant_region       Namangan  1528436  13,055.0000      0.0085        0.2400
      merchant_region        Jizzakh  1510484  26,334.0000      0.0174        0.5000
      merchant_region       Syrdarya  1508056  69,509.0000      0.0461        1.3100
      merchant_region        Bukhara  1467332   3,173.0000      0.0022        0.0600
      merchant_region   Surkhandarya  1447017  16,407.0000      0.0113        0.3200
      merchant_region        Andijan  1417477  10,166.0000      0.0072        0.2000
      merchant_region Karakalpakstan  1341860   6,403.0000      0.0048        0.1400
   receiver_card_type            NaN 21546519 263,723.0000      0.0122        0.3500
   receiver_card_type           Humo   262963 258,232.0000      0.9820       27.9300
   receiver_card_type         Uzcard   257858 253,953.0000      0.9849       28.0100
```

## 7. Boolean flag signals (fraud rate when true vs false)

```
               flag value        n      fraud_n  fraud_rate  lift_vs_base
      is_new_device false 21451754 160,322.0000      0.0075        0.2100
      is_new_device  true   615586 615,586.0000      1.0000       28.4400
  sender_is_virtual false 20295538 731,924.0000      0.0361        1.0300
  sender_is_virtual  true  1771802  43,984.0000      0.0248        0.7100
receiver_is_virtual false   367297 359,386.0000      0.9785       27.8300
receiver_is_virtual  true   153524 152,799.0000      0.9953       28.3100
receiver_is_virtual   NaN 21546519 263,723.0000      0.0122        0.3500
 merchant_is_online false 19578819  61,000.0000      0.0031        0.0900
 merchant_is_online  true   301803 120,390.0000      0.3989       11.3500
 merchant_is_online   NaN  2186718 594,518.0000      0.2719        7.7300
           is_night false 22038519 772,332.0000      0.0350        1.0000
           is_night  true    28821   3,576.0000      0.1241        3.5300
      short_session false 21873582 582,150.0000      0.0266        0.7600
      short_session  true   193758 193,758.0000      1.0000       28.4400
          is_failed false 22066161 774,729.0000      0.0351        1.0000
          is_failed  true     1179   1,179.0000      1.0000       28.4400
       has_receiver false 21546519 263,723.0000      0.0122        0.3500
       has_receiver  true   520821 512,185.0000      0.9834       27.9700
       has_merchant false  2186718 594,518.0000      0.2719        7.7300
       has_merchant  true 19880622 181,390.0000      0.0091        0.2600
    has_description false 20074097  68,105.0000      0.0034        0.1000
    has_description  true  1993243 707,803.0000      0.3551       10.1000
          desc_qarz false 21664428 711,525.0000      0.0328        0.9300
          desc_qarz  true   402912  64,383.0000      0.1598        4.5400
        desc_yordam false 21728629 775,128.0000      0.0357        1.0100
        desc_yordam  true   338711     780.0000      0.0023        0.0700
```

## 8. Distance from home region (km)

Transaction geolocated vs the cardholder's home-region centroid. Impossible-travel / far-from-home is a classic fraud signal.

```
  cls        n  mean_km   p50_km   p95_km     p99_km     max_km  pct_over_100km
fraud   775908 323.1420 263.3970 929.7710 1,070.8056 1,153.0938         67.0860
legit 21291432  61.9856  19.0871 381.5085   827.6656 1,155.6615          8.9250
```

## 9. Fraud rate by hour of day

Night hours often spike.

```
 hour       n     fraud_n  fraud_rate
    0    1260      0.0000      0.0000
    1    1216      0.0000      0.0000
    2    2383  1,189.0000      0.4990
    3    2498  1,130.0000      0.4524
    4    9139  1,214.0000      0.1328
    5  110659      0.0000      0.0000
    6  694202      0.0000      0.0000
    7 1744079      0.0000      0.0000
    8 1760802 15,136.0000      0.0086
    9  780903 47,819.0000      0.0612
   10  390513 53,085.0000      0.1359
   11 1347743 56,594.0000      0.0420
   12 3263239 60,692.0000      0.0186
   13 3372156 65,615.0000      0.0195
   14 1589208 69,958.0000      0.0440
   15  756021 71,771.0000      0.0949
   16 1274845 68,608.0000      0.0538
   17 2075715 64,244.0000      0.0310
   18 1793431 60,429.0000      0.0337
   19  759736 55,746.0000      0.0734
   20  222791 51,047.0000      0.2291
   21   66808 16,958.0000      0.2538
   22   35668 14,630.0000      0.4102
   23   12325     43.0000      0.0035
```

## 10. Figures

- `figures/01_class_balance.png`
- `figures/02_fraud_by_scenario.png`
- `figures/03_amount_magnitude.png`
- `figures/04_fraud_rate_by_hour.png`
- `figures/05_monthly_volume_fraud_rate.png`
- `figures/06_missing_values.png`
- `figures/07_amount_hist_by_class.png`
- `figures/08_correlation_heatmap.png`

## Headline takeaways (auto-generated)

- 22,067,340 transactions over 865 days.
- Severe imbalance: 27:1 (fraud = 3.5161%). Use PR-AUC / Precision@K, stratified + TEMPORAL splits, and class weighting.
- Fraud splits across 10 scenario buckets; rare ones will be hardest.
- Inspect `categorical_fraud_rates.csv` & `boolean_signals.csv` for the highest-lift signals — these preview which raw columns carry predictive power.
- Heavy right-tail in amount (see skew in numeric_summary.csv) → expect to need log transforms / robust scaling later.