# Model Card: Late-Delivery Risk Classifier (`v1.0.0`)

## Overview

- **Task:** Binary classification — predict whether a delivered Olist order will arrive **after** its estimated delivery date (`is_late = order_delivered_customer_date > order_estimated_delivery_date`).
- **Intended use:** Portfolio demonstration and pre-dispatch risk flagging (for example, highlighting orders that may warrant proactive customer communication or wider delivery buffers). **Not intended** for automated cancellation, seller penalization, or financial decisions without human review.
- **Selected model:** `logreg_unweighted` (scikit-learn `LogisticRegression(max_iter=1000, random_state=42)` inside a `ColumnTransformer` with median imputation + `StandardScaler` for numeric features and constant imputation + `OneHotEncoder(handle_unknown="ignore")` for categorical features).
- **Selection rule:** Highest **validation PR-AUC** among the 4 trained full-feature candidates (naive baseline excluded). Decision threshold (`0.17185`) selected on **validation** to maximize F1.
- **Reproducibility:** Fixed `random_state=42`, single-threaded XGBoost (`n_jobs=1`), pure deterministic `models/evaluation.json` (SHA-256 `A0E330717CB80D2020AA285970E858BA8A561886B0E634EC34E3F0167DCA170C` matched across two full training runs — **verified only on this machine**, OS, and installed package versions).

---

## Data & Chronological Split

Source: PostgreSQL `cip_postgres` loaded in Phase 1 (`96,470` delivered orders with non-null `order_delivered_customer_date`, overall late rate **8.11%**). Split chronologically by `(order_purchase_timestamp, order_id)` (70% / 15% / 15%):

| Split | Date Range | Rows | Late Count | Late Rate |
|---|---|---:|---:|---:|
| Train (70%) | `2016-09-15` to `2018-04-15` | 67,529 | 6,096 | **9.03%** |
| Validation (15%) | `2018-04-15` to `2018-06-21` | 14,470 | 773 | **5.34%** |
| Test (15%, touched once) | `2018-06-21` to `2018-08-29` | 14,471 | 957 | **6.61%** |

Note the substantial **temporal class-prior shift**: the training window includes the Nov 2017 (14.31%), Feb 2018 (15.99%), and Mar 2018 (21.36%) disruption spikes, while validation includes Jun 2018 (1.36%) and test includes Aug 2018 (10.39%).

---

## Features & Leakage Controls

**22 purchase-time features (allowlist):**
- **Order & cost:** `total_price`, `total_freight`, `freight_ratio`, `num_items`, `num_distinct_products`, `num_sellers`
- **Product (order-level):** `total_weight_g`, `max_weight_g`, `total_volume_cm3`, `avg_photos_qty`, `primary_category` (English via `LEFT JOIN`, `'uncategorized'` fallback)
- **Geography:** `customer_state`, `seller_state`, `same_state`, `seller_customer_distance_km` (Haversine distance between median lat/lng per zip code prefix)
- **Timing:** `purchase_month`, `purchase_dayofweek`, `purchase_hour`, `estimated_delivery_days`
- **Payment:** `primary_payment_type`, `max_installments`, `total_payment_value`

**Explicitly excluded (leakage blocklist, asserted in tests):**
`order_delivered_customer_date`, `order_delivered_carrier_date`, `order_approved_at`, `shipping_limit_date`, `order_status`, `review_score`, `review_comment_title`, `review_comment_message`, `review_creation_date`, `review_answer_timestamp`, `days_late`, `actual_delivery_days`, `is_late`.

All imputation, scaling, and one-hot encoding are fit strictly on the **training split**.

---

## Validation Results: Full Features (With `estimated_delivery_days`)

Threshold per model is tuned on validation to maximize F1. Precision@50% recall reports the highest achievable precision with recall `>= 0.50` on the PR curve.

| Model | ROC-AUC | PR-AUC | Brier | Threshold | Precision | Recall | F1 | Precision@50% Recall (Recall, Thr) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `naive_always_on_time` | 0.5000 | 0.0534 | 0.0534 | 0.5000 | 0.0000 | 0.0000 | 0.0000 | 0.0534 (1.0000, 0.0000) |
| **`logreg_unweighted`** (selected) | **0.7744** | **0.1692** | 0.0488 | 0.1719 | 0.1918 | 0.3855 | **0.2561** | **0.1561** (0.5006, 0.1345) |
| `logreg_weighted` (`balanced`) | 0.7683 | 0.1600 | 0.2059 | 0.6885 | 0.1944 | 0.3351 | 0.2461 | 0.1515 (0.5006, 0.5992) |
| `xgboost_unweighted` | 0.7522 | 0.1497 | **0.0482** | 0.0974 | 0.1717 | 0.3441 | 0.2291 | 0.1385 (0.5006, 0.0687) |
| `xgboost_weighted` (`scale_pos_weight`) | 0.7403 | 0.1522 | 0.1050 | 0.4392 | 0.1580 | 0.4088 | 0.2279 | 0.1348 (0.5045, 0.3831) |

**Key takeaway:** Unweighted Logistic Regression outperformed both class-weighted Logistic Regression and both XGBoost models on validation PR-AUC, ROC-AUC, and F1, while maintaining well-calibrated probabilities (Brier `0.0488` vs. `0.2059` for `logreg_weighted` and `0.1050` for `xgboost_weighted`). Class weighting inflated predicted probabilities without improving ranking performance.

---

## Validation Ablation: Without `estimated_delivery_days`

*(Evaluated on validation only to keep the holdout test set untouched until final evaluation.)*

| Model | ROC-AUC (no est.) | Δ vs. With Est. | PR-AUC (no est.) | Δ vs. With Est. | F1 (no est.) | Precision@50% Recall |
|---|---:|---:|---:|---:|---:|---:|
| `logreg_unweighted` | 0.6396 | **-0.1347** | 0.0888 | **-0.0804** | 0.1681 | 0.0896 |
| `logreg_weighted` | 0.6383 | -0.1300 | 0.0868 | -0.0732 | 0.1658 | 0.0876 |
| `xgboost_unweighted` | 0.6071 | -0.1451 | 0.0912 | -0.0585 | 0.1447 | 0.0800 |
| `xgboost_weighted` | 0.6010 | -0.1393 | 0.0863 | -0.0659 | 0.1387 | 0.0783 |

Removing `estimated_delivery_days` cuts `logreg_unweighted` PR-AUC nearly in half (`0.1692` → `0.0888`) and drops ROC-AUC by `0.1347`. This quantifies what Phase 2 Q10 suggested: whether an order arrives late depends strongly on how tight the promised delivery buffer is, not just weight, price, or distance.

---

## Final Holdout Test Evaluation (Touched Once)

Selected model (`logreg_unweighted`) evaluated **once** on the newest 15% split (`14,471` orders, `957` late = **6.61%**) at the validation-chosen threshold (`0.17185`):

| Metric | `logreg_unweighted` (Test) | `naive_always_on_time` (Test) |
|---|---:|---:|
| ROC-AUC | **0.6686** | 0.5000 |
| PR-AUC | **0.1192** (`1.80x` lift) | 0.0661 |
| Brier Score | 0.0673 | **0.0661** |
| Accuracy | 0.7627 | **0.9339** |
| Precision | **0.0985** | 0.0000 |
| Recall | **0.3177** | 0.0000 |
| F1 | **0.1504** | 0.0000 |
| Precision@50% Recall | **0.1072** (achieved recall `0.6165`, thr `0.1248`) | 0.0661 (1.0000, 0.0000) |

- **Confusion matrix (test, threshold `0.17185`):** `TN = 10,733`, `FP = 2,781`, `FN = 653`, `TP = 304`.
- **Accuracy paradox:** Naive always-on-time achieves **93.39%** accuracy solely because 93.39% of test orders arrived on time, yet catches **0** late orders (`F1 = 0.0`).
- **Validation-threshold base-rate mismatch:** The decision threshold (`0.17185`) was tuned to maximize F1 on the validation split (`5.34%` positive rate) and transfers poorly to the test split (`6.61%` positive rate), shifting predicted-positive rate from `10.74%` on validation to `21.32%` on test and lowering precision (`0.1918` → `0.0985`) and F1 (`0.2561` → `0.1504`).
- **Calibration caveat (test):** Lower predicted-probability bins track actual rates reasonably (`0.060` predicted → `0.029` actual, `n=6,984`; `0.139` → `0.100`, `n=5,202`), while mid bins overpredict (`0.242` → `0.077`, `n=1,475`; `0.340` → `0.106`, `n=557`; `0.441` → `0.191`, `n=173`; `0.542` → `0.311`, `n=61`). Top bins with **`n < 30` are unreliable** (`0.645` `n=13`, `0.767` `n=3`, `0.832` `n=1`, `0.956` `n=2`). Brier score on test (`0.0673`) is slightly worse than the naive constant-zero baseline (`0.0661`), driven by the train (`9.03%`) → test (`6.61%`) base-rate shift and overconfident mid/high probabilities.

---

## Top Feature Signals (`|coef_|` — Different Feature Scales)

`StandardScaler` is applied **only to numeric features** (`num__*`), so numeric coefficients measure effect **per 1 standard deviation**. One-hot categorical indicators (`cat__*`) are **unscaled `0/1`**, so their coefficients measure effect **per `0→1` indicator flip**. Do not compare numeric and categorical magnitudes directly on the same scale.

Top 10 features by raw `|coef_|` from `logreg_unweighted` (full top 20 in `models/evaluation.json`):
1. `cat__seller_state_MA` (`1.1735`, unscaled binary)
2. `cat__seller_state_PE` (`0.9805`, unscaled binary)
3. `cat__customer_state_AL` (`0.8992`, unscaled binary)
4. `cat__customer_state_RO` (`0.8988`, unscaled binary)
5. `num__estimated_delivery_days` (`0.7489`, per 1 SD)
6. `cat__primary_payment_type_voucher` (`0.6797`, unscaled binary)
7. `cat__primary_category_market_place` (`0.6768`, unscaled binary)
8. `cat__primary_category_computers` (`0.6717`, unscaled binary)
9. `cat__seller_state_GO` (`0.6541`, unscaled binary)
10. `cat__primary_category_christmas_supplies` (`0.6536`, unscaled binary)

*(Note: rare categories can receive sizable coefficients even with modest support. **State features dominate the top coefficients and act as geographic proxies** for distance, regional carrier infrastructure, local fulfillment reliability, and — in MA — a single seller.)*

---

## Limitations, Failure Cases & Geographic Caveats

1. **Significant validation-to-test drop:** ROC-AUC fell from **0.7744** (val) to **0.6686** (test) and PR-AUC from **0.1692** to **0.1192**. *Hypothesis:* unobserved temporal factors — carrier disruptions, weather, regional holidays, and seasonal backlog shocks — dominate late-delivery variance and are absent at purchase time, and base-rate shifts (`9.03%` train → `5.34%` val → `6.61%` test) further degrade threshold transfer. This hypothesis has not yet been tested directly because carrier identity and backlog logs are unavailable in the Olist dataset.
2. **Modest precision:** At the max-F1 validation threshold (`0.17185`), only **9.85%** of flagged test orders were actually late (`2,781` false positives vs. `304` true positives). Any real-world deployment would need low-cost interventions (e.g., proactive ETA messaging), not punitive actions.
3. **Missing operational features:** Real-time seller backlog, carrier identity, warehouse stockout risk, and seller historical rolling late rate (strictly lagged in time) are not included in `v1.0.0`.
4. **Geographic & small-state caveats:** `seller_state_MA` is the top coefficient, yet Phase 2 Q4 showed MA contains a **single seller** (`389` orders), confounding seller and state risk. Similarly, small states (`RR`, `AC`, `AP`) and rare product categories have high variance. Geographic features should be audited before use in any policy that could disadvantage sellers or buyers in remote regions.
5. **Delivered-orders survivorship:** Training uses only delivered orders (`order_status = 'delivered'`), excluding canceled, lost, or still-in-transit orders.
6. **Non-monotonic PR curve:** On test, the highest precision satisfying `recall >= 0.50` occurred at `recall = 0.6165` (`threshold = 0.1248`) rather than right at `0.50`.

---

## Phase 3b Experiment: Causal History, Holidays & Cost Threshold (Negative Result — No Promotion)

**Decision:** **No promotion.** `v1.0.0` (`logreg_unweighted`, 22 purchase-time features) remains the active serving model. Phase 3b artifacts stay isolated under `models/experiments/phase3b/` (gitignored).

### Features & Anti-Leakage Design
Added 13 features (`35` total) using a two-pointer causal event sweep (`src/ml/phase3b_features.py`) guaranteeing every historical feature for order `i` uses **only** orders delivered strictly **before** `i.order_purchase_timestamp` (`j.order_delivered_customer_date < i.order_purchase_timestamp`), proven by 6 unit tests in `tests/test_phase3b_features.py`:
- Seller smoothed late rate (`m=10`), seller cumulative delivered count, seller recent deliveries (`30d`), seller exact expanding median delivery days, `est_slack_vs_seller_typical`.
- Route (`seller_state → customer_state`) smoothed late rate (`m=20`) and cumulative delivered count.
- Purchase week (ISO + `sin`/`cos` cyclical encoding) and Brazilian holiday proximity (`days_to_nearest_holiday`, `days_to_black_friday`, `is_holiday_window_7d`).
- Evaluated both **`train_only`** (historical pool strictly limited to training orders) and **`causal_expanding`** (online simulation, still strictly `delivered < t_purchase`).

### Validation Comparison (`14,470` rows, `5.34%` late, assumed `FP=1 : FN=5` cost ratio)

| Experiment | Features | ROC-AUC | PR-AUC | Brier | Val Cost (`1:5`) |
|---|---|---:|---:|---:|---:|
| `naive_always_on_time` | none | 0.5000 | 0.0534 | 0.0534 | `3,865.0` |
| **`baseline_logreg_unweighted`** *(kept)* | `phase3_base` (22) | **0.7744** | **0.1692** | 0.0488 | **`3,529.0`** |
| `baseline_xgboost_unweighted` | `phase3_base` (22) | 0.7522 | 0.1497 | 0.0482 | `3,714.0` |
| `p3b_train_only_logreg_unweighted` | `train_only` (35) | 0.7426 | 0.1466 | 0.0495 | `3,676.0` |
| `p3b_train_only_logreg_weighted` | `train_only` (35) | 0.7441 | 0.1464 | 0.1598 | `3,651.0` |
| `p3b_train_only_xgboost_unweighted` | `train_only` (35) | 0.7520 | 0.1665 | **0.0478** | `3,609.0` |
| `p3b_train_only_xgboost_weighted` | `train_only` (35) | 0.7316 | 0.1433 | 0.0977 | `3,717.0` |
| `p3b_expanding_logreg_unweighted` | `expanding` (35) | 0.7323 | 0.1390 | 0.0494 | `3,716.0` |
| `p3b_expanding_xgboost_unweighted` | `expanding` (35) | 0.7439 | 0.1640 | 0.0479 | `3,596.0` |

### Uncertainty of the XGBoost Gain (Validation-Only Paired Bootstrap, 1,000 Resamples)
The XGBoost PR-AUC gain from Phase 3b features is **small and uncertain**:
- `p3b_train_only_xgboost_unweighted − baseline_xgboost_unweighted`: point **`+0.0168`**, 95% CI **`[+0.0014, +0.0321]`** (barely above zero).
- `p3b_train_only_xgboost_unweighted − baseline_logreg_unweighted`: point **`-0.0027`**, 95% CI **`[-0.0158, +0.0109]`** (straddles zero — no reliable gain over `v1.0.0`).

### Cost-Ratio Evaluation on Holdout Test (`FP=1,264`, `FN=781`, `TP=176`; Naive `FN=957`)
*The `1:5` (`FP=1 : FN=5`) ratio is an **assumption**, not a measured dollar cost. No new test-set evaluations were run for model selection — the table below applies pure arithmetic to the single Phase 3b test confusion matrix at threshold `0.244764`.*

At the assumed **`1:5`** ratio, the model **costs more than the naive baseline (`5,169` vs. `4,785`, `+384` worse)**. Break-even occurs at `r = FP / TP = 1,264 / 176 =` **`7.18` (~7.2×)**: the model beats doing nothing **only if a missed late delivery costs more than ~7.2× a false alarm** at that threshold.

| Cost Ratio (`FP : FN`) | Model Total Cost (`cost units/order`) | Naive Total Cost (`cost units/order`) | Diff (Model − Naive) | Better? |
|---|---:|---:|---:|:---:|
| **`1 : 2`** | `2,826` (`0.1953`) | `1,914` (`0.1323`) | `+912` | No (Naive wins) |
| **`1 : 5`** *(assumed)* | **`5,169`** (`0.3572`) | **`4,785`** (`0.3307`) | **`+384`** | No (Naive wins) |
| **`1 : 10`** | `9,074` (`0.6270`) | `9,570` (`0.6613`) | `-496` | Yes (Model wins) |
