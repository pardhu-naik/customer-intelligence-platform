-- Question: Which product categories generate the most revenue and have the highest freight-cost
--   share of price?
-- Metric definitions:
--   * revenue = SUM(order_items.price) (primary merchandise revenue)
--   * freight_value = SUM(order_items.freight_value)
--   * gross_revenue = SUM(order_items.price + order_items.freight_value)
--   * freight_share_of_price_pct = SUM(freight_value) / NULLIF(SUM(price), 0) * 100
--   * Category uses LEFT JOIN to product_category_translation so NULL and untranslated
--     categories ('pc_gamer', 'portateis_cozinha_e_preparadores_de_alimentos') are preserved.
-- Filters: Excludes orders with order_status IN ('canceled', 'unavailable').

WITH category_totals AS (
    SELECT
        COALESCE(
            pct.product_category_name_english,
            p.product_category_name,
            'uncategorized'
        ) AS category_name,
        COUNT(DISTINCT oi.order_id) AS order_count,
        COUNT(*) AS items_sold,
        ROUND(SUM(oi.price), 2) AS revenue,
        ROUND(SUM(oi.freight_value), 2) AS freight_value,
        ROUND(SUM(oi.price + oi.freight_value), 2) AS gross_revenue
    FROM order_items oi
    INNER JOIN orders o ON o.order_id = oi.order_id
    LEFT JOIN products p ON p.product_id = oi.product_id
    LEFT JOIN product_category_translation pct
        ON pct.product_category_name = p.product_category_name
    WHERE o.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY category_name
)
SELECT
    category_name,
    order_count,
    items_sold,
    revenue,
    freight_value,
    gross_revenue,
    ROUND(revenue / NULLIF(SUM(revenue) OVER (), 0) * 100, 2) AS revenue_share_pct,
    ROUND(freight_value / NULLIF(revenue, 0) * 100, 2) AS freight_share_of_price_pct
FROM category_totals
ORDER BY revenue DESC
LIMIT 20;
