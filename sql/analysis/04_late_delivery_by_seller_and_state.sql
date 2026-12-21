-- Question: Who are the 10 worst sellers by late-delivery rate (minimum 30 delivered orders),
--   and how does each compare with their state's overall late-delivery rate?
-- Metric definitions:
--   * Deduplicated to (order_id, seller_id) so multi-item orders from the same seller count once.
--   * is_late = order_delivered_customer_date > order_estimated_delivery_date
--   * seller_late_rate_pct = late_orders / delivered_orders * 100 (sellers with >= 30 orders)
--   * state_late_rate_pct = overall late-delivery rate across all seller-order pairs in that state
-- Filters: order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL.

WITH seller_orders AS (
    SELECT DISTINCT
        o.order_id,
        oi.seller_id,
        s.seller_state,
        (o.order_delivered_customer_date > o.order_estimated_delivery_date) AS is_late
    FROM orders o
    INNER JOIN order_items oi ON oi.order_id = o.order_id
    INNER JOIN sellers s ON s.seller_id = oi.seller_id
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date IS NOT NULL
),
state_stats AS (
    SELECT
        seller_state,
        COUNT(*) AS state_delivered_orders,
        ROUND(
            COUNT(*) FILTER (WHERE is_late)::numeric / NULLIF(COUNT(*), 0) * 100,
            2
        ) AS state_late_rate_pct
    FROM seller_orders
    GROUP BY seller_state
),
seller_stats AS (
    SELECT
        seller_id,
        seller_state,
        COUNT(*) AS delivered_orders,
        COUNT(*) FILTER (WHERE is_late) AS late_orders,
        ROUND(
            COUNT(*) FILTER (WHERE is_late)::numeric / NULLIF(COUNT(*), 0) * 100,
            2
        ) AS seller_late_rate_pct
    FROM seller_orders
    GROUP BY seller_id, seller_state
    HAVING COUNT(*) >= 30
)
SELECT
    ss.seller_id,
    ss.seller_state,
    ss.delivered_orders,
    ss.late_orders,
    ss.seller_late_rate_pct,
    st.state_delivered_orders,
    st.state_late_rate_pct,
    ROUND(ss.seller_late_rate_pct - st.state_late_rate_pct, 2) AS diff_vs_state_pp
FROM seller_stats ss
INNER JOIN state_stats st ON st.seller_state = ss.seller_state
ORDER BY ss.seller_late_rate_pct DESC, ss.delivered_orders DESC, ss.seller_id
LIMIT 10;
