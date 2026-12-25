-- Q14. How much do we depend on our biggest sellers?
-- Sellers ranked by all-time revenue. The top 10% is rounded up to a whole seller.
WITH sellers AS (
    SELECT i.seller_id, sum(i.price) AS revenue
    FROM olist.orders o
    JOIN olist.order_items i USING (order_id)
    WHERE o.order_status = 'delivered'
    GROUP BY 1
),
ranked AS (
    SELECT
        revenue,
        row_number() OVER (ORDER BY revenue DESC, seller_id) AS place,
        count(*) OVER () AS total_sellers,
        sum(revenue) OVER () AS total_revenue
    FROM sellers
),
cutoffs AS (
    SELECT 'top 1' AS sellers_group, 1 AS last_place
    UNION ALL SELECT 'top 10', 10
    UNION ALL SELECT 'top 10%', ceil(count(*) * 0.1)::int FROM sellers
)
SELECT
    sellers_group,
    last_place AS sellers,
    sum(revenue) AS revenue,
    round(100.0 * sum(revenue) / max(total_revenue), 1) AS revenue_share_pct,
    max(total_sellers) AS total_sellers
FROM cutoffs
JOIN ranked ON place <= last_place
GROUP BY 1, 2
ORDER BY sellers;
