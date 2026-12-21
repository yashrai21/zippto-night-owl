# Data dictionary: cleaned model (`data/processed/*.parquet`)

## fct_orders: one row per delivered, deduplicated, non-test order (316,981 rows)

| Column | Type | Meaning |
|---|---|---|
| order_id | text | Order key (unique) |
| customer_id, store_id, rider_id | text | Foreign keys (100% resolve) |
| city | text | Canonical city (Bengaluru, Mumbai, Gurugram, Hyderabad) |
| created_at_raw | text | Original timestamp string, untouched |
| source_system | text | `app` (IST) or `legacy_pos` (UTC) |
| ts_is_utc | bool | Raw string was UTC (`…T…Z`) |
| created_at_ist | timestamp | Standardised IST order time |
| order_date, order_hour | date, int | IST date and hour |
| week_num, week_start | int, date | Week 1 = Monday 3 Aug 2026; launch = week 9 |
| is_night | bool | Hour in [0, 4) IST |
| is_since_launch | bool | created_at_ist ≥ 2026-09-28 00:00 |
| day_part | text | Night / Day |
| hour_band | text | 00-04 Night, 06-12 Morning, 12-17 Afternoon, 17-22 Evening, 22-24 Late |
| experiment_group | text | free_delivery / control |
| gmv, discount, delivery_fee | double | ₹, as recorded |
| promo_code | text | SAVE15, NIGHT15 or null |
| promised_minutes, delivered_minutes | int, double | Delivery promise and actual |
| is_on_time | bool | delivered ≤ promised |
| refund_amount, is_refunded | double, bool | Sum of linked refunds (positive ₹) |
| net_merch_value | double | gmv − discount |
| merch_margin | double | 22% × (gmv − discount) |
| net_revenue | double | merch_margin + delivery_fee |
| rider_cost | double | From cost_rider_by_hour by IST hour |
| packaging_cost | double | ₹7 |
| store_night_cost_alloc | double | The store-night's ₹2,300 ÷ its orders (night orders at night-enabled stores since launch; else 0) |
| contribution_margin | double | net_revenue − rider − packaging − store_night_cost_alloc |

## fct_refunds: one row per deduplicated refund event (10,005)
`refund_id` (`<order>-R`), `order_id` (parent), `refunded_at_ist`, `refund_amount` (positive ₹).

## store_nights_enriched: full calendar of night-enabled store-nights since launch (896)
`store_id`, `city`, `night_date`, `store_night_cost` (₹2,300), `night_orders`, `is_zero_order_night`.

## dim_customers (42,000)
`customer_id`, `city`, `signup_date`, `experiment_group`, `assigned_at`.

## dim_stores (28)
`store_id`, `city`, `night_enabled` (16 true: 4 per city).

## cost_params / cost_rider_by_hour
Gross margin 0.22, packaging ₹7, night store ₹2,300 per store-night; rider ₹58 (00–03), ₹42 (04–05, 22–23), ₹34 (06–21).
