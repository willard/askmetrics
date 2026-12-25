# Dataset: Olist Brazilian e-commerce

Source: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) on Kaggle.
About 100k real, anonymized orders from 2016 to 2018, in nine CSV files (126 MB).

## Explain it in a minute

> Olist helps small Brazilian shops sell on big online marketplaces. This dataset follows about
> 100,000 of their orders from 2016 to 2018. For each order I can see who bought, what they bought,
> which shop sold it, how they paid, when it was promised, when it arrived, and the review they left.
>
> The main table is orders. Items, payments and reviews attach to an order. Products and sellers
> attach to an item.
>
> So I can ask business questions: what sells, where customers are, how often deliveries are late,
> and whether late deliveries get worse reviews.

## Table map

```mermaid
erDiagram
    customers ||--o{ orders : "customer_id"
    orders ||--o{ order_items : "order_id"
    orders ||--o{ order_payments : "order_id"
    orders ||--o{ order_reviews : "order_id"
    products ||--o{ order_items : "product_id"
    sellers ||--o{ order_items : "seller_id"
    category_translation |o--o{ products : "product_category_name"
```

| Table | CSV file | One row is | Key columns |
|---|---|---|---|
| `orders` | `olist_orders_dataset.csv` | an order | `order_id`, `customer_id`, `order_status`, `order_purchase_timestamp`, `order_delivered_customer_date`, `order_estimated_delivery_date` |
| `order_items` | `olist_order_items_dataset.csv` | an item in an order | `order_id`, `order_item_id`, `product_id`, `seller_id`, `price`, `freight_value` |
| `order_payments` | `olist_order_payments_dataset.csv` | a payment on an order | `order_id`, `payment_sequential`, `payment_type`, `payment_installments`, `payment_value` |
| `order_reviews` | `olist_order_reviews_dataset.csv` | a review of an order | `review_id`, `order_id`, `review_score` |
| `customers` | `olist_customers_dataset.csv` | a customer record used by an order | `customer_id`, `customer_unique_id`, `customer_state` |
| `products` | `olist_products_dataset.csv` | a product | `product_id`, `product_category_name` |
| `sellers` | `olist_sellers_dataset.csv` | a seller | `seller_id`, `seller_state` |
| `category_translation` | `product_category_name_translation.csv` | a category name | `product_category_name`, `product_category_name_english` |
| `geolocation` | `olist_geolocation_dataset.csv` | a point in a zip prefix | `geolocation_zip_code_prefix`, `geolocation_lat`, `geolocation_lng` |

`geolocation` is left out of the diagram. The starter questions do not need it, and a zip prefix can
have many points, so joining on it multiplies rows.

## Metric definitions

Unless a question says otherwise:

- **Delivered order:** `order_status = 'delivered'`.
- **Revenue:** sum of `order_items.price` for delivered orders. Excludes freight.
- **Average order value:** revenue divided by the number of distinct delivered orders.
- **Late order:** a delivered order where the date of `order_delivered_customer_date` is after the
  date of `order_estimated_delivery_date`. Leave out orders with no delivery date.
- **Month:** the month of `order_purchase_timestamp`.
- **Customer:** a distinct `customer_unique_id`.

## Starter questions

| # | Question | What it tests |
|---|---|---|
| 1 | How many orders were delivered? | Filter and count |
| 2 | What was revenue in each month of 2017? | Join and date grouping |
| 3 | What is the average order value? | Dividing by orders, not items |
| 4 | Which 10 product categories, in English, earn the most revenue? | Three joins, missing categories |
| 5 | Which 5 customer states placed the most orders? | Join and ranking |
| 6 | What percentage of delivered orders arrived late? | Date comparison, missing dates |
| 7 | What is the average review score for late and on-time orders? | Combining delivery and reviews |
| 8 | What percentage of customers with a delivered order had more than one? | Choosing the right customer ID |
| 9 | What share of total payment value came from each payment type? | Shares that add up to 100% |
| 10 | Which 10 sellers with at least 50 delivered orders have the highest late rate? | Minimum sample, distinct orders |

For questions in the words of a business user, see [business questions](business-questions.md).

Expected answers to these ten are not recorded yet. Compute them with reviewed SQL, then use them as eval
targets.

## Traps

- **Two customer IDs.** `customer_id` links to an order. `customer_unique_id` identifies the person.
  There are 99,441 customer IDs, one per order, but only 96,096 people. Using `customer_id` for
  question 8 finds no repeat customers at all.
- **Double counting.** 9,803 orders have several items, 2,961 have several payments and 547 have
  several reviews. Joining these tables directly multiplies rows. Aggregate each to one row per
  order first.
- **Review IDs repeat.** `review_id` alone is not unique. The key is `review_id` plus `order_id`.
- **Missing values.** 8 delivered orders have no delivery date, 610 products have no category, and
  13 more have a category with no English name. 775 orders have no items and 768 have no review.
  Report them, do not silently drop them.
- **Partial months.** Only January 2017 to August 2018 has steady volume. 2016 has 329 orders in
  total, with none in November, and September and October 2018 have 20 together.
- **File quirks.** The translation file starts with a byte order mark, so read it as `utf-8-sig`.
  The products file really does spell `product_name_lenght` and `product_description_lenght` that
  way. Load zip prefixes as text to keep leading zeros.

These counts were measured on the Kaggle files dated 2021-10-01, after loading them into Postgres.

## Getting the data

Copy `.env.example` to `.env`, set your Postgres connection URL, and run:

```bash
createdb askmetrics  # once; add -h and -p if your server is not the default
uv run --env-file .env askmetrics-load --download
```

`--download` fetches any missing CSV files from Kaggle (about 45 MB, no account needed) into
`data/raw/`, which Git ignores. Files already there are kept. To use files you downloaded yourself,
unzip them into `data/raw/` and leave the option out.

The tables go in a schema named `olist`. Every run replaces all rows in one transaction, so you can
run it again at any time, and a failed run changes nothing. After editing
[`schema.sql`](../src/askmetrics/schema.sql), drop the `olist` schema before loading again, because
existing tables are not altered. Then run `askmetrics-create-reader` again, because dropping the
schema also removes the read-only user's access.

The license is [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): credit Olist,
non-commercial use only, and share adaptations under the same license. Do not commit the data.
Tests should use a small made-up sample with the same columns.
