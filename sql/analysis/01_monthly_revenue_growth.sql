-- Question: What are monthly revenue, order count, and month-over-month (MoM) revenue growth?
-- Metric definitions:
--   * revenue = SUM(order_items.price) (primary merchandise revenue, excluding freight)
--   * freight_value = SUM(order_items.freight_value)
--   * gross_revenue = SUM(order_items.price + order_items.freight_value)
--   * mom_revenue_growth_pct = (revenue - prev_month_revenue) / prev_month_revenue * 100
-- Filters: Excludes orders with order_status IN ('canceled', 'unavailable').
-- Notes: Order items are aggregated to order_id before joining so order counts are not inflated.

WITH order_totals AS (
    SELECT
        order_id,
        SUM(price) AS order_revenue,
        SUM(freight_value) AS order_freight,
        SUM(price + freight_value) AS order_gross_revenue
    FROM order_items
    GROUP BY order_id
),
monthly AS (
    SELECT
        DATE_TRUNC('month', o.order_purchase_timestamp)::date AS purchase_month,
        COUNT(*) AS order_count,
        COUNT(ot.order_id) AS orders_with_items,
        ROUND(COALESCE(SUM(ot.order_revenue), 0), 2) AS revenue,
        ROUND(COALESCE(SUM(ot.order_freight), 0), 2) AS freight_value,
        ROUND(COALESCE(SUM(ot.order_gross_revenue), 0), 2) AS gross_revenue
    FROM orders o
    LEFT JOIN order_totals ot ON ot.order_id = o.order_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY purchase_month
)
SELECT
    purchase_month,
    order_count,
    orders_with_items,
    revenue,
    freight_value,
    gross_revenue,
    LAG(revenue) OVER (ORDER BY purchase_month) AS prev_month_revenue,
    ROUND(
        (revenue - LAG(revenue) OVER (ORDER BY purchase_month))
        / NULLIF(LAG(revenue) OVER (ORDER BY purchase_month), 0) * 100,
        2
    ) AS mom_revenue_growth_pct
FROM monthly
ORDER BY purchase_month;
