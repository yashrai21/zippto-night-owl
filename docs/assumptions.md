# Assumptions, ambiguities and their sensitivity

Each ambiguous definition was checked against the source files. We chose one reading and, where it matters, show the
alternative's number. Numbers come from `python -m src.pipeline` and the queries in `sql/`.

| # | Topic | Choice | Alternative and its effect |
|---|---|---|---|
| A1 | **Q10 duplicates** | 3,702 = every repeated `order_id` row in the raw file (dedupe first, then remove tests) | Real orders only (tests removed first): 3,685. Delivered real orders only: 3,461. All three are in `outputs/answer_q10_detail.csv`. |
| A2 | **Duplicate key** | `order_id` | We checked that every duplicate group is identical on all business fields after the timestamp and city fixes (0 inconsistent groups). So a stricter row-level key gives the same result. Refunds have their own `-R` id and can never collide with their order. |
| A3 | **Q11 UTC rows** | Counted on the *raw* file (102,224), including duplicates, test orders, refunds and cancellations | Rows with a `T…Z` string. The format matches `source_system = legacy_pos` exactly. Distinct non-test orders carrying UTC: see `dq_raw_timestamp_formats.csv`. |
| A4 | **Refund attribution (Q2, Q9)** | A refund takes its **parent order's** city, date and night/day class | By the refund's own timestamp (always order + 6h): every night refund would move to "day", and 1,459 evening-order refunds would count as "night". That is nonsense for a night-vs-day question. For Q2 the window effect is small: 33 refunds change window and the city ranking is unchanged. |
| A5 | **Refunds in contribution (Q6)** | Headline follows `cost_sheet.json`: *net revenue = 22% × (GMV − discount) + fee*, with no refund deduction | Deduct 22% margin on refunded value: night −₹24.36, day ₹94.88. Deduct the full refund as a cash loss: night −₹34.44, day ₹86.76. The conclusion is the same in all three (`outputs/refund_sensitivity.csv`). |
| A6 | **Night store cost** | ₹2,300 × every night-enabled store × every night from 28 Sep to the last order date (22 Nov) = 896 store-nights, independent of orders | The calendar is built from the store list, not from orders, so zero-order nights would be charged. This dataset has none. A first draft ended the calendar at the last *refund* timestamp (23 Nov) and added 16 phantom store-nights (see `reports/ai_judgment.md`). |
| A7 | **Allocating store cost** | Q6 and Q7 divide the total store cost by night orders. Hour and store views spread each store-night's ₹2,300 over that night's orders | Identical in total (validated), because there are no zero-order nights. |
| A8 | **AOV (Q4)** | Gross GMV per delivered order | Net of refunds and after-discount AOV are shown next to it in `answer_q04_detail.csv`. |
| A9 | **On-time (Q5)** | `delivered_minutes ≤ promised_minutes` | Night promises 15 min and day promises 10 min, so the on-time rates measure against different targets. Raw minutes are shown too. |
| A10 | **Night repeat (Q8)** | Customers with ≥1 delivered night order since launch, % with ≥2 | Night orders only exist since launch, so "since launch" does not change the population. |
| A11 | **Experiment population (Q12)** | All 42,000 assigned customers (ITT), zeros included | Per-orderer comparisons are shown only as descriptive secondary rows. |
| A12 | **Night window** | Half-open [00:00, 04:00) IST on the IST order timestamp | 04:00:00 exactly is day (tested). |
| A13 | **Timezone** | IST = UTC+05:30, constant (India has no DST) | — |
| A14 | **Week numbering** | Week 1 starts Monday 3 Aug 2026; launch is the start of week 9 | — |
| A15 | **Recommendation plan** | Store consolidation assumes the same demand is served from fewer stores at the same rider cost per order | Not testable with this data; it must be piloted. The fee step uses the randomised experiment's measured effect. |
