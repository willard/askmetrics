-- Q12. How much faster is delivery when the seller is in the same state as the customer?
-- Only orders with one seller, so every order belongs to exactly one group.
WITH single_seller AS (
    SELECT order_id, min(seller_id) AS seller_id
    FROM olist.order_items
    GROUP BY 1
    HAVING count(DISTINCT seller_id) = 1
),
waits AS (
    SELECT
        c.customer_state = s.seller_state AS same_state,
        extract(epoch FROM o.order_delivered_customer_date - o.order_purchase_timestamp) / 86400
            AS days
    FROM olist.orders o
    JOIN single_seller USING (order_id)
    JOIN olist.sellers s USING (seller_id)
    JOIN olist.customers c USING (customer_id)
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date IS NOT NULL
)
SELECT
    CASE WHEN same_state THEN 'same state' ELSE 'different state' END AS seller_location,
    count(*) AS orders,
    round(avg(days), 1) AS average_days,
    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY days)::numeric, 1) AS median_days
FROM waits
GROUP BY same_state
ORDER BY same_state DESC;
