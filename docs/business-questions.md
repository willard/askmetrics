# Business questions

Twenty questions in the words a business user might use. They are written for this project, not
collected from real users. Terms such as revenue and late are defined in the
[dataset guide](dataset.md#metric-definitions).

SQL and expected answers for the first 17 are in [`evals/`](../evals/README.md). The test set there
has these 20 and 30 more.

The wording is loose on purpose. The notes say what the agent has to work out or state in its answer.

## Sales

| # | Question | Asked by | What the agent must handle |
|---|---|---|---|
| 1 | How much did we grow in the first half of 2018 compared with the first half of 2017? | CEO | "Grow" could mean revenue or orders. State which |
| 2 | How big was Black Friday 2017 compared with a normal Friday? | Marketing | Know the date, 24 November, and define "normal" |
| 3 | Which product categories are growing fastest in 2018? | Category manager | Compare the same months in both years. Set a minimum size |
| 4 | Are people spending more per order than they were a year ago? | Finance | Divide by orders, not items. Pick complete months |
| 5 | Which states bring in the most money, and how much does each customer spend there? | Sales | Use `customer_unique_id` to count people |

## Customers

| # | Question | Asked by | What the agent must handle |
|---|---|---|---|
| 6 | Do our customers come back? | CEO | Use `customer_unique_id`. Recent buyers have had less time to return |
| 7 | How long does it usually take someone to place a second order? | Marketing | Only repeat customers count. Median, not only average |
| 8 | Do people who pay in installments spend more? | Finance | An order can have several payments. A link is not a cause |

## Delivery

| # | Question | Asked by | What the agent must handle |
|---|---|---|---|
| 9 | Are we keeping our delivery promises, and is it getting better or worse? | Operations | Late rate by month, leaving out missing delivery dates |
| 10 | Where in the country do customers wait longest? | Operations | Show order counts, because some states are small |
| 11 | When an order is late, is it the seller or the carrier? | Operations | Compare the carrier handover with `shipping_limit_date` |
| 12 | How much faster is delivery when the seller is in the same state as the customer? | Logistics | An order can have several sellers |
| 13 | Where is shipping expensive compared with what people buy? | Logistics | Freight as a share of item price, not only the amount |

## Sellers and quality

| # | Question | Asked by | What the agent must handle |
|---|---|---|---|
| 14 | How much do we depend on our biggest sellers? | CEO | Define "biggest", for example the top 10% by revenue |
| 15 | Which sellers were active in early 2018 but have gone quiet since? | Seller support | State the dates used for "active" and "quiet" |
| 16 | Which categories get the worst reviews? | Category manager | Set a minimum number of reviews. A review covers the whole order |
| 17 | Does a late delivery really hurt our reviews? | Customer support | Compare late with on-time orders. A link is not a cause |

## Questions the data cannot answer

A good answer says so, explains what is missing and offers the closest thing available.

| # | Question | Asked by | What is missing | Closest answer |
|---|---|---|---|---|
| 18 | Which categories make us the most profit? | Finance | Costs and commission | Revenue by category |
| 19 | How many orders were returned, and why? | Customer support | Returns and reasons | Canceled orders and low reviews |
| 20 | Which ad campaigns bring in our best customers? | Marketing | Campaign or traffic source | Customer spend by state |
