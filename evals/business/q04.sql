-- Q4. Are people spending more per order than they were a year ago?
-- June to August 2018, the last three complete months, against June to August 2017.
WITH order_values AS (
    SELECT
        extract(year FROM o.order_purchase_timestamp)::int AS year,
        o.order_id,
        sum(i.price) AS value
    FROM olist.orders o
    JOIN olist.order_items i USING (order_id)
    WHERE o.order_status = 'delivered'
      AND extract(year FROM o.order_purchase_timestamp) IN (2017, 2018)
      AND extract(month FROM o.order_purchase_timestamp) BETWEEN 6 AND 8
    GROUP BY 1, 2
)
SELECT
    year,
    count(*) AS orders,
    round(avg(value), 2) AS average_order_value,
    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY value)::numeric, 2) AS median_order_value
FROM order_values
GROUP BY year
ORDER BY year;
