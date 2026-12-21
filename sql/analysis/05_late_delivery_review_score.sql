-- Question: How does late delivery affect customer review scores?
-- Metric definitions:
--   * is_late = order_delivered_customer_date > order_estimated_delivery_date
--   * Reviews are aggregated to order_id (mean score, min score flag for 1-star, max for 5-star)
--     so orders with multiple review entries are not double-counted.
-- Filters: order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL.

WITH order_review_summary AS (
    SELECT
        order_id,
        AVG(review_score)::numeric AS avg_order_review_score,
        COUNT(*) AS review_count
    FROM order_reviews
    GROUP BY order_id
),
delivered_with_reviews AS (
    SELECT
        o.order_id,
        CASE
            WHEN o.order_delivered_customer_date > o.order_estimated_delivery_date THEN 'late'
            ELSE 'on_time'
        END AS delivery_status,
        ors.avg_order_review_score
    FROM orders o
    INNER JOIN order_review_summary ors ON ors.order_id = o.order_id
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date IS NOT NULL
)
SELECT
    delivery_status,
    COUNT(*) AS reviewed_orders,
    ROUND(COUNT(*)::numeric / NULLIF(SUM(COUNT(*)) OVER (), 0) * 100, 2) AS order_share_pct,
    ROUND(AVG(avg_order_review_score), 3) AS avg_review_score,
    ROUND(
        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY avg_order_review_score)::numeric,
        2
    ) AS median_review_score,
    ROUND(
        COUNT(*) FILTER (WHERE avg_order_review_score <= 1.0)::numeric / NULLIF(COUNT(*), 0) * 100,
        2
    ) AS share_1_star_pct,
    ROUND(
        COUNT(*) FILTER (WHERE avg_order_review_score >= 5.0)::numeric / NULLIF(COUNT(*), 0) * 100,
        2
    ) AS share_5_star_pct
FROM delivered_with_reviews
GROUP BY delivery_status
ORDER BY delivery_status;
