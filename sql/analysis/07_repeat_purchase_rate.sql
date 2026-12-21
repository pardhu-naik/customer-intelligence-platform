-- Question: What is the customer repeat-purchase rate (using customer_unique_id, not customer_id)?
-- Metric definitions:
--   * Each customer_id is unique per order in Olist; customer_unique_id identifies the buyer.
--   * repeat_customer = buyer with >= 2 qualifying orders
--   * repeat_customer_rate_pct = repeat_customers / total_unique_customers * 100
--   * repeat_order_share_pct = orders_from_repeat_customers / total_orders * 100
-- Filters: Excludes orders with order_status IN ('canceled', 'unavailable').

WITH customer_orders AS (
    SELECT
        c.customer_unique_id,
        COUNT(*) AS orders_per_customer
    FROM orders o
    INNER JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY c.customer_unique_id
)
SELECT
    COUNT(*) AS total_unique_customers,
    COUNT(*) FILTER (WHERE orders_per_customer = 1) AS single_order_customers,
    COUNT(*) FILTER (WHERE orders_per_customer >= 2) AS repeat_customers,
    ROUND(
        COUNT(*) FILTER (WHERE orders_per_customer >= 2)::numeric / NULLIF(COUNT(*), 0) * 100,
        2
    ) AS repeat_customer_rate_pct,
    SUM(orders_per_customer) AS total_orders,
    SUM(orders_per_customer) FILTER (WHERE orders_per_customer >= 2) AS orders_from_repeat_customers,
    ROUND(
        SUM(orders_per_customer) FILTER (WHERE orders_per_customer >= 2)::numeric
        / NULLIF(SUM(orders_per_customer), 0) * 100,
        2
    ) AS repeat_order_share_pct,
    ROUND(AVG(orders_per_customer), 4) AS avg_orders_per_customer,
    MAX(orders_per_customer) AS max_orders_by_customer
FROM customer_orders;
