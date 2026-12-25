-- Q5. Which states bring in the most money, and how much does each customer spend there?
-- A customer is a customer_unique_id. The few people who moved state count once in each.
SELECT
    c.customer_state AS state,
    sum(i.price) AS revenue,
    round(100.0 * sum(i.price) / sum(sum(i.price)) OVER (), 1) AS revenue_share_pct,
    count(DISTINCT c.customer_unique_id) AS customers,
    round(sum(i.price) / count(DISTINCT c.customer_unique_id), 2) AS revenue_per_customer
FROM olist.orders o
JOIN olist.customers c USING (customer_id)
JOIN olist.order_items i USING (order_id)
WHERE o.order_status = 'delivered'
GROUP BY 1
ORDER BY revenue DESC, state
LIMIT 10;
