# SQL Analysis Findings (Phase 2)

All findings below were produced directly by running the 10 queries in `sql/analysis/` against the loaded PostgreSQL 16 database (`cip_postgres`, 1,550,922 rows). No numbers are estimated or interpolated.

## Shared Metric Definitions

- **Primary revenue:** `SUM(order_items.price)` (merchandise GMV, excluding freight). `freight_value` and `gross_revenue` (`SUM(price + freight_value)`) are shown alongside it.
- **Commercial/retention status filter (Q1, Q2, Q6, Q7, Q8, Q9):** `order_status NOT IN ('canceled', 'unavailable')`.
- **Delivery status filter (Q3, Q4, Q5, Q10):** `order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL`.
- **Late delivery:** `order_delivered_customer_date > order_estimated_delivery_date`.
- **Data totals:** 98,199 non-canceled/non-unavailable orders with items (`R$ 13,494,400.74` revenue, `R$ 2,241,126.29` freight — **freight is 16.61% of merchandise revenue**, or **14.24% of gross revenue** — `R$ 15,735,527.03` gross revenue). 8 qualifying orders have no `order_items` rows (`98,207` total qualifying orders). 96,470 delivered orders span `2016-09-15` to `2018-08-29`, with `7,826` late (**8.11%** overall late-delivery rate).

---

## Q1: Monthly Revenue, Order Count & MoM Growth
File: [01_monthly_revenue_growth.sql](../sql/analysis/01_monthly_revenue_growth.sql)

- **Growth trajectory:** Active monthly orders grew from **787** (`R$ 120,098.27` revenue) in Jan 2017 to a peak of **7,423** (`7,421` with items, **`R$ 1,003,862.14`** revenue, **`R$ 1,172,191.68`** gross revenue, **+52.06% MoM**) in **Nov 2017** (Black Friday).
- **2018 plateau:** From Jan–Aug 2018, monthly orders stayed between **6,145** and **7,187**, and merchandise revenue between **`R$ 837,895.43`** (Feb 2018) and **`R$ 993,592.98`** (Apr 2018).
- **Boundary months:** Sep 2016 (2 orders), Dec 2016 (1 order), and Sep 2018 (1 order) are partial boundary months, so extreme MoM percentages on those rows reflect dataset coverage rather than demand swings.

## Q2: Average Order Value (AOV) & Items per Order Over Time
File: [02_aov_and_items_over_time.sql](../sql/analysis/02_aov_and_items_over_time.sql)

- Across full active months (Jan 2017–Aug 2018), merchandise AOV ranged from **`R$ 124.76`** (Jul 2017) to **`R$ 152.60`** (Jan 2017), and gross AOV (including freight) ranged from **`R$ 146.67`** to **`R$ 174.01`**.
- Average freight per order drifted upward from **`R$ 21.40`** (Jan 2017) to **`R$ 25.95`** (Jul 2018).
- Average items per order remained tightly clustered between **1.114** (Jun 2017) and **1.211** (Jan 2017), indicating most Olist orders contain a single item.

## Q3: Monthly Late-Delivery Rate
File: [03_late_delivery_rate_monthly.sql](../sql/analysis/03_late_delivery_rate_monthly.sql)

- Overall late-delivery rate across 96,470 delivered orders is **8.11%** (7,826 late).
- Late deliveries spiked sharply in three months:
  - **Nov 2017:** **14.31%** (1,043 / 7,288 delivered, avg `-7.40` days vs. estimate)
  - **Feb 2018:** **15.99%** (1,048 / 6,555 delivered, avg `-7.58` days vs. estimate)
  - **Mar 2018:** **21.36%** (1,496 / 7,003 delivered, avg `-5.73` days vs. estimate)
- **Best active month:** **Jun 2018** at **1.36%** (83 / 6,096 delivered, avg `-18.53` days vs. estimate).
- Note for Phase 3 ML: because late rate varies substantially over time (1.36% to 21.36%), a **time-based train/validation/test split** is essential to measure real generalization.

## Q4: 10 Worst Sellers by Late-Delivery Rate (Min 30 Delivered Orders)
File: [04_late_delivery_by_seller_and_state.sql](../sql/analysis/04_late_delivery_by_seller_and_state.sql)

Orders are deduplicated to `(order_id, seller_id)` so multi-item orders count once per seller. Out of **2,970** sellers with delivered orders, **804** have `>= 20`, **627** have `>= 30`, and **425** have `>= 50`.

| Seller ID | State | Delivered | Late | Seller Late % | State Late % | Diff vs. State (pp) |
|---|---|---:|---:|---:|---:|---:|
| `ede0c03645598cdfc63ca8237acbe73d` | SP | 43 | 15 | 34.88% | 8.67% | +26.21 |
| `ad781527c93d00d89a11eecd9dcad7c1` | SP | 38 | 12 | 31.58% | 8.67% | +22.91 |
| `835f0f7810c76831d6c7d24c7a646d4d` | SP | 42 | 13 | 30.95% | 8.67% | +22.28 |
| `54965bbe3e4f07ae045b90b0b8541f52` | PR | 73 | 22 | 30.14% | 6.42% | +23.72 |
| `2a1348e9addc1af5aaa619b1a3679d6b` | MG | 48 | 13 | 27.08% | 5.58% | +21.50 |
| `66e0557ecc2b4dbea057e93f215f68d8` | SP | 30 | 8 | 26.67% | 8.67% | +18.00 |
| `a49928bcdf77c55c6d6e05e09a9b4ca5` | SP | 96 | 25 | 26.04% | 8.67% | +17.37 |
| `ef990a83bbea832f36ebe81376335aa8` | SC | 43 | 11 | 25.58% | 5.96% | +19.62 |
| `beadbee30901a7f61d031b6b686095ad` | SP | 64 | 16 | 25.00% | 8.67% | +16.33 |
| `06a2c3af7b3aee5d69171b0e14f0ee87` | MA | 389 | 90 | 23.14% | 23.14% | 0.00 |

- **Key nuance:** 9 of the 10 worst sellers exceed their state's baseline by **+16.33 to +26.21 percentage points**, pointing to seller-specific fulfillment issues. The sole exception is **`06a2c3af7b3aee5d69171b0e14f0ee87` (MA, 389 orders)**, whose `diff_vs_state_pp` is `0.00` because it accounts for **all 389 delivered seller-order pairs in MA** (seller and state effects cannot be separated).

### Threshold Sensitivity: Min 20 vs. Min 30 vs. Min 50 Delivered Orders

- **At `>= 20` orders (804 sellers):** **5 sellers with 20–24 orders enter** the top 10, raising the #1 rate to **37.50%** (two SP sellers tied at 9/24: `821fb029fc6e495ca4f08a35d51e53a5`, `f76a3b1349b6df1ee875d1f3fa4340f0`), alongside `054694fa03fe82cec4b7551487331d74` (SP, 6/20 = 30.00%), `7f152321c60a266edc53af1925ef96c1` (SC, 6/20 = 30.00%), and `4e5725ba188db8252977a4f0227bd462` (SP, 6/21 = 28.57%). The bottom 5 sellers from the `>= 30` list drop out of the top 10.
- **At `>= 50` orders (425 sellers):** All **6 sellers with 30–49 orders drop out**, and **`54965bbe3e4f07ae045b90b0b8541f52` (PR, 22/73 = 30.14%)** becomes #1. Six higher-volume sellers (50–108 orders, 21.21%–22.97%) enter: `cac4c8e7b1ca6252d8f20b2fc1a2e4af` (SP, 17/74 = 22.97%), `1ca7077d890b907f89be8c954a02686a` (SP, 24/108 = 22.22%), `6039e27294dc75811c0d8a39069f52c0` (SP, 14/63 = 22.22%), `712e6ed8aa4aa1fa65dab41fed5737e4` (SC, 17/77 = 22.08%), `ea566164622c6b439516ab18062c42cd` (SP, 11/50 = 22.00%), and `d13e50eaa47b4cbe9eb81465865d8cfc` (SP, 14/66 = 21.21%).

## Q5: Effect of Late Delivery on Review Score
File: [05_late_delivery_review_score.sql](../sql/analysis/05_late_delivery_review_score.sql)

| Delivery Status | Reviewed Orders | Share | Avg Score | Median Score | 1-Star Share | 5-Star Share |
|---|---:|---:|---:|---:|---:|---:|
| `on_time` | 88,163 | 92.01% | **4.294** | **5.00** | 6.55% | 62.38% |
| `late` | 7,661 | 7.99% | **2.567** | **2.00** | **46.12%** | 22.20% |

- Late orders score **1.727 stars lower on average** (median drops from **5** to **2**).
- The 1-star review rate jumps from **6.55%** to **46.12%** (**7.0x higher**), while 5-star reviews drop by more than 40 percentage points.

## Q6: Top Product Categories by Revenue & Freight Share
File: [06_top_categories_revenue_freight.sql](../sql/analysis/06_top_categories_revenue_freight.sql)

- **Top 5 by revenue (merchandise `SUM(price)`):**
  1. `health_beauty`: **`R$ 1,255,695.13`** (9.31% share, 14.49% freight share)
  2. `watches_gifts`: **`R$ 1,198,185.21`** (8.88% share, 8.35% freight share)
  3. `bed_bath_table`: **`R$ 1,035,964.06`** (7.68% share, 19.73% freight share)
  4. `sports_leisure`: **`R$ 979,740.92`** (7.26% share, 17.10% freight share)
  5. `computers_accessories`: **`R$ 904,322.02`** (6.70% share, 16.21% freight share)
- **Freight share among top 20 revenue categories:** highest in **`office_furniture`** (**25.04%**) and **`furniture_decor`** (**23.67%**); lowest in **`computers`** (**4.41%**) and **`watches_gifts`** (**8.35%**).
- **Highest freight share across all categories with `>= 50` items:** `christmas_supplies` (**36.66%**, 152 items), `signaling_and_security` (**30.26%**, 199 items), `food_drink` (**29.69%**, 276 items), and `electronics` (**29.50%**, 2,755 items).

## Q7: Customer Repeat-Purchase Rate (`customer_unique_id`)
File: [07_repeat_purchase_rate.sql](../sql/analysis/07_repeat_purchase_rate.sql)

- Total unique customers: **94,990** (across **98,207** qualifying orders).
- Single-order customers: **92,102**; repeat customers (`>= 2` orders): **2,888** (**3.04%** repeat-purchase rate).
- Repeat customers account for **6,105** orders (**6.22%** of all qualifying orders).
- Average orders per customer: **1.0339** (maximum: **16** orders by a single customer).

## Q8: Monthly Cohort Retention
File: [08_monthly_cohort_retention.sql](../sql/analysis/08_monthly_cohort_retention.sql)

Output contains **220** `(cohort_month, cohort_index)` rows across observed cohorts. Weighted retention across cohorts with at least 100 initial customers confirms very low repeat engagement:

| Months Since First Purchase | Cohorts (`size >= 100`) | Weighted Retention | Min Cohort % | Max Cohort % |
|---:|---:|---:|---:|---:|
| Month +1 | 20 | **0.45%** | 0.02% | 0.71% |
| Month +2 | 18 | **0.34%** | 0.22% | 0.54% |
| Month +3 | 17 | **0.26%** | 0.09% | 0.40% |
| Month +6 | 15 | **0.23%** | 0.11% | 0.42% |
| Month +12 | 8 | **0.18%** | 0.09% | 0.66% |

## Q9: Payment Method Mix & Average Installments
File: [09_payment_method_mix.sql](../sql/analysis/09_payment_method_mix.sql)

| Payment Type | Payment Rows | Distinct Orders | Total Value | Value Share | Avg Value | Avg Installments | Max Installments |
|---|---:|---:|---:|---:|---:|---:|---:|
| `credit_card` | 75,905 | 75,618 | `R$ 12,350,042.56` | **78.47%** | `R$ 162.70` | **3.51** | 24 |
| `boleto` | 19,539 | 19,539 | `R$ 2,826,802.30` | **17.96%** | `R$ 144.67` | 1.00 | 1 |
| `voucher` | 5,613 | 3,745 | `R$ 349,874.40` | **2.22%** | `R$ 62.33` | 1.00 | 1 |
| `debit_card` | 1,516 | 1,515 | `R$ 212,417.75` | **1.35%** | `R$ 140.12` | 1.00 | 1 |

Note: `voucher` averages ~1.50 rows per order (`5,613 / 3,745`), reflecting orders split across multiple vouchers or voucher + card.

## Q10: Delivery Time Distribution (p50, p90) by Customer State
File: [10_delivery_time_by_customer_state.sql](../sql/analysis/10_delivery_time_by_customer_state.sql)

- **Fastest major states:** **SP** (40,494 orders, p50 **7.21 d**, p90 **15.77 d**, late **5.89%**), **PR** (4,923 orders, p50 **10.43 d**, p90 **20.12 d**, late **5.00%**), and **MG** (11,354 orders, p50 **10.31 d**, p90 **20.20 d**, late **5.61%**).
- **Slowest p90 states:** **RR** (41 orders, p50 **25.01 d**, p90 **53.19 d**, late **12.20%**), **AL** (397 orders, p50 **22.33 d**, p90 **39.45 d**, late **23.93%** — highest late rate), **PA** (946 orders, p50 **21.08 d**, p90 **39.23 d**, late **12.37%**), and **AM** (145 orders, p50 **25.88 d**, p90 **39.13 d**, late **4.14%**).
- **Estimation buffer effect:** Remote North states like **AM** (4.14% late) and **AP** (4.48% late) have slow deliveries yet low late rates, whereas **RJ** (12,350 orders, p50 **12.04 d**, p90 **29.09 d**) suffers a **13.47%** late rate — showing that lateness depends on **estimated delivery slack**, not raw distance alone.
