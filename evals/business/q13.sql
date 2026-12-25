-- Q13. Where is shipping expensive compared with what people buy?
-- Freight as a share of item price, by customer state.
SELECT
    c.customer_state AS state,
    count(DISTINCT o.order_id) AS orders,
    round(sum(i.freight_value) / count(DISTINCT o.order_id), 2) AS freight_per_order,
    round(100.0 * sum(i.freight_value) / sum(i.price), 1) AS freight_pct_of_price
FROM olist.orders o
JOIN olist.customers c USING (customer_id)
JOIN olist.order_items i USING (order_id)
WHERE o.order_status = 'delivered'
GROUP BY 1
ORDER BY sum(i.freight_value) / sum(i.price) DESC, state
LIMIT 10;
