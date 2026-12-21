-- Question: What is the monthly customer cohort retention table?
-- Metric definitions:
--   * cohort_month = month of a customer_unique_id's first qualifying purchase
--   * cohort_index = months elapsed since cohort_month (0 = acquisition month)
--   * retention_rate_pct = active_customers / cohort_size * 100
-- Filters: Excludes orders with order_status IN ('canceled', 'unavailable').

WITH buyer_months AS (
    SELECT DISTINCT
        c.customer_unique_id,
        DATE_TRUNC('month', o.order_purchase_timestamp)::date AS order_month
    FROM orders o
    INNER JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
),
cohorts AS (
    SELECT
        customer_unique_id,
        MIN(order_month) AS cohort_month
    FROM buyer_months
    GROUP BY customer_unique_id
),
cohort_activity AS (
    SELECT
        ch.cohort_month,
        (
            (EXTRACT(YEAR FROM bm.order_month) - EXTRACT(YEAR FROM ch.cohort_month)) * 12
            + (EXTRACT(MONTH FROM bm.order_month) - EXTRACT(MONTH FROM ch.cohort_month))
        )::integer AS cohort_index,
        COUNT(DISTINCT bm.customer_unique_id) AS active_customers
    FROM buyer_months bm
    INNER JOIN cohorts ch ON ch.customer_unique_id = bm.customer_unique_id
    GROUP BY ch.cohort_month, cohort_index
),
cohort_sizes AS (
    SELECT
        cohort_month,
        active_customers AS cohort_size
    FROM cohort_activity
    WHERE cohort_index = 0
)
SELECT
    ca.cohort_month,
    cs.cohort_size,
    ca.cohort_index,
    ca.active_customers,
    ROUND(ca.active_customers::numeric / NULLIF(cs.cohort_size, 0) * 100, 2) AS retention_rate_pct
FROM cohort_activity ca
INNER JOIN cohort_sizes cs ON cs.cohort_month = ca.cohort_month
ORDER BY ca.cohort_month, ca.cohort_index;
