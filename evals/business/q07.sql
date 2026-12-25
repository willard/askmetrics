-- Q7. How long does it usually take someone to place a second order?
-- Only customers with at least two delivered orders. Days are exact, not calendar days.
WITH delivered AS (
    SELECT
        c.customer_unique_id,
        o.order_purchase_timestamp AS bought_at,
        row_number() OVER (
            PARTITION BY c.customer_unique_id ORDER BY o.order_purchase_timestamp, o.order_id
        ) AS n
    FROM olist.orders o
    JOIN olist.customers c USING (customer_id)
    WHERE o.order_status = 'delivered'
),
gaps AS (
    SELECT extract(epoch FROM b.bought_at - a.bought_at) / 86400 AS days
    FROM delivered a
    JOIN delivered b USING (customer_unique_id)
    WHERE a.n = 1 AND b.n = 2
)
SELECT
    count(*) AS repeat_customers,
    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY days)::numeric, 1) AS median_days,
    round(avg(days), 1) AS average_days,
    round(100.0 * count(*) FILTER (WHERE days < 1) / count(*), 1) AS within_one_day_pct
FROM gaps;
