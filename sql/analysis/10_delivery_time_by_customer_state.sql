-- Question: What is the delivery time distribution (p50, p90) in days by customer state?
-- Metric definitions:
--   * delivery_days = (order_delivered_customer_date - order_purchase_timestamp) in fractional days
--   * p50_delivery_days / p90_delivery_days = continuous 50th and 90th percentiles
--   * late_rate_pct = share of delivered orders arriving after order_estimated_delivery_date
-- Filters: order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL.

SELECT
    c.customer_state,
    COUNT(*) AS delivered_orders,
    ROUND(
        PERCENTILE_CONT(0.50) WITHIN GROUP (
            ORDER BY EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp))
                / 86400.0
        )::numeric,
        2
    ) AS p50_delivery_days,
    ROUND(
        PERCENTILE_CONT(0.90) WITHIN GROUP (
            ORDER BY EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp))
                / 86400.0
        )::numeric,
        2
    ) AS p90_delivery_days,
    ROUND(
        AVG(
            EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp))
            / 86400.0
        )::numeric,
        2
    ) AS avg_delivery_days,
    ROUND(
        COUNT(*) FILTER (
            WHERE o.order_delivered_customer_date > o.order_estimated_delivery_date
        )::numeric / NULLIF(COUNT(*), 0) * 100,
        2
    ) AS late_rate_pct
FROM orders o
INNER JOIN customers c ON c.customer_id = o.customer_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
GROUP BY c.customer_state
ORDER BY p90_delivery_days DESC, c.customer_state;
