-- Q1. How much did we grow in the first half of 2018 compared with the first half of 2017?
-- Growth is shown for both revenue and delivered orders, by purchase date.
WITH halves AS (
    SELECT
        extract(year FROM o.order_purchase_timestamp)::int AS year,
        count(DISTINCT o.order_id) AS orders,
        sum(i.price) AS revenue
    FROM olist.orders o
    JOIN olist.order_items i USING (order_id)
    WHERE o.order_status = 'delivered'
      AND extract(year FROM o.order_purchase_timestamp) IN (2017, 2018)
      AND extract(month FROM o.order_purchase_timestamp) <= 6
    GROUP BY 1
)
SELECT
    a.orders AS orders_h1_2017,
    b.orders AS orders_h1_2018,
    round(100.0 * (b.orders - a.orders) / a.orders, 1) AS orders_growth_pct,
    a.revenue AS revenue_h1_2017,
    b.revenue AS revenue_h1_2018,
    round(100.0 * (b.revenue - a.revenue) / a.revenue, 1) AS revenue_growth_pct
FROM halves a
JOIN halves b ON a.year = 2017 AND b.year = 2018;
