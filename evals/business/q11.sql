-- Q11. When an order is late, is it the seller or the carrier?
-- The seller missed the deadline if the carrier got the order after shipping_limit_date.
-- For orders with several deadlines, the latest one counts.
WITH deadlines AS (
    SELECT order_id, max(shipping_limit_date) AS ship_by
    FROM olist.order_items
    GROUP BY 1
),
late AS (
    SELECT
        CASE
            WHEN o.order_delivered_carrier_date IS NULL THEN 'handover date missing'
            WHEN o.order_delivered_carrier_date > d.ship_by THEN 'seller shipped after deadline'
            ELSE 'seller shipped on time'
        END AS what_happened
    FROM olist.orders o
    JOIN deadlines d USING (order_id)
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date::date > o.order_estimated_delivery_date::date
)
SELECT
    what_happened,
    count(*) AS late_orders,
    round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS share_pct
FROM late
GROUP BY 1
ORDER BY late_orders DESC;
