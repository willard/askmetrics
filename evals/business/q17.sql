-- Q17. Does a late delivery really hurt our reviews?
-- Delivered orders with a delivery date and a review. Low means one or two stars.
SELECT
    CASE
        WHEN o.order_delivered_customer_date::date > o.order_estimated_delivery_date::date
        THEN 'late' ELSE 'on time'
    END AS delivery,
    count(*) AS reviews,
    round(avg(r.review_score), 2) AS average_score,
    round(100.0 * count(*) FILTER (WHERE r.review_score <= 2) / count(*), 1) AS low_score_pct
FROM olist.orders o
JOIN olist.order_reviews r USING (order_id)
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
GROUP BY 1
ORDER BY 1;
