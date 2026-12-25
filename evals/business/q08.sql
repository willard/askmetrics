-- Q8. Do people who pay in installments spend more?
-- One row per delivered order. Order value is everything paid, including freight.
WITH paid AS (
    SELECT
        p.order_id,
        sum(p.payment_value) AS value,
        max(p.payment_installments) > 1 AS installments
    FROM olist.order_payments p
    JOIN olist.orders o USING (order_id)
    WHERE o.order_status = 'delivered'
    GROUP BY 1
)
SELECT
    CASE WHEN installments THEN 'installments' ELSE 'paid at once' END AS payment,
    count(*) AS orders,
    round(avg(value), 2) AS average_paid,
    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY value)::numeric, 2) AS median_paid
FROM paid
GROUP BY installments
ORDER BY installments DESC;
