-- Q15. Which sellers were active in early 2018 but have gone quiet since?
-- Active: any order, whatever its status, in January to March 2018.
-- Quiet: no order at all in June to August 2018, the last three complete months.
-- Shows the ten with the most revenue in January to March, and the total number of quiet sellers.
WITH activity AS (
    SELECT
        i.seller_id,
        count(DISTINCT o.order_id) FILTER (
            WHERE o.order_purchase_timestamp >= '2018-01-01'
              AND o.order_purchase_timestamp < '2018-04-01'
        ) AS early_orders,
        coalesce(sum(i.price) FILTER (
            WHERE o.order_status = 'delivered'
              AND o.order_purchase_timestamp >= '2018-01-01'
              AND o.order_purchase_timestamp < '2018-04-01'
        ), 0) AS early_revenue,
        count(*) FILTER (
            WHERE o.order_purchase_timestamp >= '2018-06-01'
              AND o.order_purchase_timestamp < '2018-09-01'
        ) AS recent_items,
        max(o.order_purchase_timestamp)::date AS last_order
    FROM olist.orders o
    JOIN olist.order_items i USING (order_id)
    GROUP BY 1
)
SELECT
    seller_id,
    early_orders,
    early_revenue,
    last_order,
    count(*) OVER () AS quiet_sellers
FROM activity
WHERE early_orders > 0 AND recent_items = 0
ORDER BY early_revenue DESC, seller_id
LIMIT 10;
