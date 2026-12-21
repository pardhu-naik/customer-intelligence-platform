-- Question: What is the payment method mix and average installments by payment type?
-- Metric definitions:
--   * payment_rows = number of rows in order_payments for that payment_type
--   * distinct_orders = distinct orders using that payment_type (an order can split payments)
--   * value_share_pct = total_payment_value / grand total payment value * 100
-- Filters: Excludes orders with order_status IN ('canceled', 'unavailable').

SELECT
    op.payment_type,
    COUNT(*) AS payment_rows,
    COUNT(DISTINCT op.order_id) AS distinct_orders,
    ROUND(SUM(op.payment_value), 2) AS total_payment_value,
    ROUND(
        SUM(op.payment_value) / NULLIF(SUM(SUM(op.payment_value)) OVER (), 0) * 100,
        2
    ) AS value_share_pct,
    ROUND(AVG(op.payment_value), 2) AS avg_payment_value,
    ROUND(AVG(op.payment_installments)::numeric, 2) AS avg_installments,
    MAX(op.payment_installments) AS max_installments
FROM order_payments op
INNER JOIN orders o ON o.order_id = op.order_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
GROUP BY op.payment_type
ORDER BY total_payment_value DESC;
