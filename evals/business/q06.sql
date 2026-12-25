-- Q6. Do our customers come back?
-- Row 1 counts everyone. Row 2 is the fairer test: people whose first order was before
-- 2017-09-01, so each had a full 365 days to return before the data ends.
WITH delivered AS (
    SELECT
        c.customer_unique_id,
        o.order_purchase_timestamp AS bought_at,
        min(o.order_purchase_timestamp) OVER (PARTITION BY c.customer_unique_id) AS first_at,
        row_number() OVER (
            PARTITION BY c.customer_unique_id ORDER BY o.order_purchase_timestamp, o.order_id
        ) AS n
    FROM olist.orders o
    JOIN olist.customers c USING (customer_id)
    WHERE o.order_status = 'delivered'
),
people AS (
    SELECT
        customer_unique_id,
        min(first_at) AS first_at,
        bool_or(n = 2) AS returned,
        coalesce(bool_or(n = 2 AND bought_at < first_at + interval '365 days'), false)
            AS returned_in_a_year
    FROM delivered
    GROUP BY 1
)
SELECT
    'all customers, any time' AS customers_group,
    count(*) AS customers,
    count(*) FILTER (WHERE returned) AS returned,
    round(100.0 * count(*) FILTER (WHERE returned) / count(*), 2) AS returned_pct
FROM people
UNION ALL
SELECT
    'first order before 2017-09-01, within 365 days',
    count(*),
    count(*) FILTER (WHERE returned_in_a_year),
    round(100.0 * count(*) FILTER (WHERE returned_in_a_year) / count(*), 2)
FROM people
WHERE first_at < '2017-09-01'
ORDER BY customers DESC;
