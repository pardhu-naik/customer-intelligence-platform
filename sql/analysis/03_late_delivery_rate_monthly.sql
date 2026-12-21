-- Question: What is the monthly late-delivery rate (actual vs. estimated delivery date)?
-- Metric definitions:
--   * is_late = order_delivered_customer_date > order_estimated_delivery_date
--   * late_rate_pct = late_orders / delivered_orders * 100
-- Filters: order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL.
-- Notes: Uses the same late-delivery target definition as Phase 3 ML modeling.

SELECT
    DATE_TRUNC('month', order_purchase_timestamp)::date AS purchase_month,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (
        WHERE order_delivered_customer_date > order_estimated_delivery_date
    ) AS late_orders,
    ROUND(
        COUNT(*) FILTER (
            WHERE order_delivered_customer_date > order_estimated_delivery_date
        )::numeric / NULLIF(COUNT(*), 0) * 100,
        2
    ) AS late_rate_pct,
    ROUND(
        AVG(
            EXTRACT(EPOCH FROM (order_delivered_customer_date - order_estimated_delivery_date))
            / 86400.0
        )::numeric,
        2
    ) AS avg_days_vs_estimate
FROM orders
WHERE order_status = 'delivered'
  AND order_delivered_customer_date IS NOT NULL
GROUP BY purchase_month
ORDER BY purchase_month;
