# Expected answers

Expected answers to the 17 [business questions](../docs/business-questions.md) that the data can
answer. Each has a SQL file and its saved result in [`business/`](business), such as `q01.sql` and
`q01.csv`. The comment at the top of each SQL file states the choices behind the number.

Terms follow the [metric definitions](../docs/dataset.md#metric-definitions). Unless noted, figures
cover delivered orders only. Money is in Brazilian reais (R$), and revenue excludes freight.

| # | Question | Expected answer |
|---|---|---|
| 1 | How much did we grow in the first half of 2018 compared with the first half of 2017? | Revenue grew 181.6%, from R$1.96 million to R$5.51 million. Delivered orders grew 189.0%, from 13,933 to 40,273. |
| 2 | How big was Black Friday 2017 compared with a normal Friday? | About 8 times the orders (1,147 against 139) and 7 times the revenue. "Normal" is the average of the eight Fridays before. |
| 3 | Which product categories are growing fastest in 2018? | `home_appliances_2` (+730%), `home_appliances` (+311%) and `baby` (+269%), for January to August against the same months of 2017. The first two started small. Only categories with at least R$10,000 in the 2017 period count. |
| 4 | Are people spending more per order than they were a year ago? | Slightly. The average order rose 5.8%, from R$130.20 to R$137.71, for June to August. The median rose from R$79.99 to R$85.90. |
| 5 | Which states bring in the most money, and how much does each customer spend there? | SP brings in 38.3% of revenue, at R$129 per customer. RJ is next with 13.3% (R$148), then MG with 11.7% (R$141). SP leads on number of customers, not on spend per customer. |
| 6 | Do our customers come back? | Rarely. 3.0% of all customers ordered more than once. Among those with a full year to return, 4.5% did so within the year. |
| 7 | How long does it usually take someone to place a second order? | The median is 29 days and the average is 81, for the 2,801 customers who came back. 30.5% of them ordered again within one day, which pulls the median down. |
| 8 | Do people who pay in installments spend more? | Yes. They pay R$197 per order on average, against R$120 for orders paid at once. This does not show that installments cause it: people may choose them because an order is expensive. |
| 9 | Are we keeping our delivery promises, and is it getting better or worse? | Mostly, but not steadily. The late rate was usually 3% to 5% in 2017, then peaked at 12.4% in November 2017 and 19.0% in March 2018. It fell to 1.2% in June 2018 and was back up to 6.2% in August. |
| 10 | Where in the country do customers wait longest? | RR (29.4 days on average), AP (27.2) and AM (26.4). These states have only 41, 67 and 145 orders. Among states with over 500 orders, PA waits longest, at 23.8 days. |
| 11 | When an order is late, is it the seller or the carrier? | Mostly after the seller's part. In 72.2% of late orders the seller shipped on time. In 27.8% the seller missed the shipping deadline. The data does not prove the carrier was at fault: the promised date may have been too early. |
| 12 | How much faster is delivery when the seller is in the same state as the customer? | About 7 days faster: 8.0 days on average against 15.2. The medians are 6.6 and 12.8. |
| 13 | Where is shipping expensive compared with what people buy? | RR, where freight is 28.1% of the item price, then MA (26.3%) and RO (24.7%). RR has only 41 orders. |
| 14 | How much do we depend on our biggest sellers? | On the top group, heavily, but not on any single seller. The top 10% (297 of 2,970) bring in 67.1% of revenue, the top 10 sellers 13.3% and the biggest one 1.7%. |
| 15 | Which sellers were active in early 2018 but have gone quiet since? | 431 sellers had an order in January to March 2018 but none in June to August. The saved result lists the ten with the most revenue in January to March. |
| 16 | Which categories get the worst reviews? | `office_furniture` (3.62 out of 5), `fashion_male_clothing` (3.70) and `audio` (3.83), among categories with at least 100 reviews. |
| 17 | Does a late delivery really hurt our reviews? | Late orders score much lower: 2.27 out of 5 on average, against 4.29 for orders on time. 62.4% of late orders get one or two stars, against 9.3%. This is a strong link, not proof of cause. |

Questions 18 to 20 cannot be answered from the data. The
[question list](../docs/business-questions.md#questions-the-data-cannot-answer) says what is missing.

## Check the results

With the data [loaded into Postgres](../docs/dataset.md#getting-the-data) and the
[read-only user](../README.md#metric-functions) created, run:

```bash
uv run --env-file .env python evals/run.py
```

It runs every SQL file and compares the output with the saved result. After changing a SQL file on
purpose, add `--update` to save the new result, then update the table above. CI does not run this,
because it does not have the data.

All 17 results were also recalculated once from the raw CSV files with separate Python code, and they
matched.

The results are derived from the
[Olist dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licensed under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
