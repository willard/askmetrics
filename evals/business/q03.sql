-- Q3. Which product categories are growing fastest in 2018?
-- Revenue in January to August 2018 against the same months of 2017.
-- Only categories with at least R$10,000 in the 2017 period, so tiny ones do not win.
WITH sales AS (
    SELECT
        coalesce(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
        extract(year FROM o.order_purchase_timestamp) AS year,
        i.price
    FROM olist.orders o
    JOIN olist.order_items i USING (order_id)
    JOIN olist.products p USING (product_id)
    LEFT JOIN olist.category_translation t USING (product_category_name)
    WHERE o.order_status = 'delivered'
      AND extract(year FROM o.order_purchase_timestamp) IN (2017, 2018)
      AND extract(month FROM o.order_purchase_timestamp) <= 8
),
totals AS (
    SELECT
        category,
        coalesce(sum(price) FILTER (WHERE year = 2017), 0) AS revenue_2017,
        coalesce(sum(price) FILTER (WHERE year = 2018), 0) AS revenue_2018
    FROM sales
    GROUP BY category
)
SELECT
    category,
    revenue_2017,
    revenue_2018,
    round(100.0 * (revenue_2018 - revenue_2017) / revenue_2017, 1) AS growth_pct
FROM totals
WHERE revenue_2017 >= 10000
ORDER BY growth_pct DESC, category
LIMIT 10;
