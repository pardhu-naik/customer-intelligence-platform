-- Question: How do average order value (AOV) and items per order trend over time?
-- Metric definitions:
--   * aov = AVG(order_revenue) where order_revenue = SUM(order_items.price) per order
--   * gross_aov = AVG(order_gross_revenue) where order_gross_revenue = SUM(price + freight_value)
--   * avg_items_per_order = AVG(item_count) per order
-- Filters: Excludes orders with order_status IN ('canceled', 'unavailable').
--   Only orders with at least one row in order_items are included in AOV averages.

WITH order_totals AS (
    SELECT
        oi.order_id,
        COUNT(*) AS item_count,
        SUM(oi.price) AS order_revenue,
        SUM(oi.freight_value) AS order_freight,
        SUM(oi.price + oi.freight_value) AS order_gross_revenue
    FROM order_items oi
    GROUP BY oi.order_id
)
SELECT
    DATE_TRUNC('month', o.order_purchase_timestamp)::date AS purchase_month,
    COUNT(*) AS order_count,
    ROUND(AVG(ot.order_revenue), 2) AS aov,
    ROUND(AVG(ot.order_gross_revenue), 2) AS gross_aov,
    ROUND(AVG(ot.order_freight), 2) AS avg_freight_per_order,
    ROUND(AVG(ot.item_count), 3) AS avg_items_per_order
FROM orders o
INNER JOIN order_totals ot ON ot.order_id = o.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
GROUP BY purchase_month
ORDER BY purchase_month;
