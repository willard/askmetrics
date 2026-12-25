-- Q9. Are we keeping our delivery promises, and is it getting better or worse?
-- By purchase month, for the months with steady volume.
SELECT
    to_char(order_purchase_timestamp, 'YYYY-MM') AS month,
    count(*) AS delivered_orders,
    count(*) FILTER (
        WHERE order_delivered_customer_date::date > order_estimated_delivery_date::date
    ) AS late_orders,
    round(100.0 * count(*) FILTER (
        WHERE order_delivered_customer_date::date > order_estimated_delivery_date::date
    ) / count(*), 1) AS late_pct
FROM olist.orders
WHERE order_status = 'delivered'
  AND order_delivered_customer_date IS NOT NULL
  AND order_purchase_timestamp >= '2017-01-01'
  AND order_purchase_timestamp < '2018-09-01'
GROUP BY 1
ORDER BY 1;
