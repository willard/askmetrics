-- Q2. How big was Black Friday 2017 compared with a normal Friday?
-- Black Friday was 2017-11-24. "Normal" is the average of the eight Fridays before it.
WITH fridays AS (
    SELECT
        o.order_purchase_timestamp::date AS day,
        count(DISTINCT o.order_id) AS orders,
        sum(i.price) AS revenue
    FROM olist.orders o
    JOIN olist.order_items i USING (order_id)
    WHERE o.order_status = 'delivered'
      AND o.order_purchase_timestamp >= '2017-09-29'
      AND o.order_purchase_timestamp < '2017-11-25'
      AND extract(isodow FROM o.order_purchase_timestamp) = 5
    GROUP BY 1
),
summary AS (
    SELECT
        max(orders) FILTER (WHERE day = '2017-11-24') AS bf_orders,
        avg(orders) FILTER (WHERE day < '2017-11-24') AS normal_orders,
        max(revenue) FILTER (WHERE day = '2017-11-24') AS bf_revenue,
        avg(revenue) FILTER (WHERE day < '2017-11-24') AS normal_revenue
    FROM fridays
)
SELECT
    bf_orders AS black_friday_orders,
    round(normal_orders, 1) AS normal_friday_orders,
    round(bf_orders / normal_orders, 1) AS orders_ratio,
    bf_revenue AS black_friday_revenue,
    round(normal_revenue, 2) AS normal_friday_revenue,
    round(bf_revenue / normal_revenue, 1) AS revenue_ratio
FROM summary;
