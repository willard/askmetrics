-- Q10. Where in the country do customers wait longest?
-- Days from purchase to delivery, by customer state.
WITH waits AS (
    SELECT
        c.customer_state AS state,
        extract(epoch FROM o.order_delivered_customer_date - o.order_purchase_timestamp) / 86400
            AS days
    FROM olist.orders o
    JOIN olist.customers c USING (customer_id)
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date IS NOT NULL
)
SELECT
    state,
    count(*) AS orders,
    round(avg(days), 1) AS average_days,
    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY days)::numeric, 1) AS median_days
FROM waits
GROUP BY state
ORDER BY avg(days) DESC, state
LIMIT 10;
