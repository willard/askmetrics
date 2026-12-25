# Why the agent uses tools and never writes SQL

The agent is not built yet. This is the rule it will follow: it picks a
[metric function](../README.md#metric-functions) and fills in the dates and options. It never writes
or edits SQL.

**Wrong SQL often looks right.** It runs without an error and returns a believable number. Two
examples from this dataset:

- Joining items to payments before adding up revenue counts some items more than once. It gives
  R$13.81 million instead of R$13.22 million, which is 4.5% too high.
- Counting repeat customers by `customer_id` gives zero. The right column, `customer_unique_id`,
  gives 2,801.

**A function can be tested once and trusted after that.** Each one is checked against known answers.
SQL written fresh for every question would need checking every time.

**Words keep one meaning.** "Revenue" and "late" are defined in the code, so the same question gets
the same number each time.

**Less can go wrong.** The agent may read text that tries to mislead it, such as a customer review.
With tools, the worst it can do is call a function with odd values. Inputs are checked, the SQL is
fixed, and the database user cannot change the Olist tables.

## What this costs

The agent can only answer what the functions cover. For anything else it should say so, not guess.
When a question keeps coming up, we add a function with tests.

Tools do not make every answer right. The agent can still pick the wrong function or dates, or
explain a result badly. The scored evals are meant to catch that.
