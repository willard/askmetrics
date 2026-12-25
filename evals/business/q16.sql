-- Q16. Which categories get the worst reviews?
-- A review covers a whole order, so it counts once for each category in that order.
-- Only categories with at least 100 reviews. Low means one or two stars.
WITH order_categories AS (
    SELECT DISTINCT
        i.order_id,
        coalesce(t.product_category_name_english, p.product_category_name, 'unknown') AS category
    FROM olist.order_items i
    JOIN olist.products p USING (product_id)
    LEFT JOIN olist.category_translation t USING (product_category_name)
)
SELECT
    category,
    count(*) AS reviews,
    round(avg(r.review_score), 2) AS average_score,
    round(100.0 * count(*) FILTER (WHERE r.review_score <= 2) / count(*), 1) AS low_score_pct
FROM order_categories
JOIN olist.order_reviews r USING (order_id)
GROUP BY 1
HAVING count(*) >= 100
ORDER BY avg(r.review_score), category
LIMIT 10;
