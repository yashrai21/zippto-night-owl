-- Q8. Night repeat rate: of customers with >= 1 night order since launch, % with >= 2.
with c as (
    select customer_id, count(*) as night_orders
    from fct_orders where is_since_launch and is_night group by customer_id
)
select count(*)                                                as night_customers,
       count(*) filter (where night_orders = 1)                as one_night_order,
       count(*) filter (where night_orders >= 2)               as two_plus_night_orders,
       round(100.0 * count(*) filter (where night_orders >= 2) / count(*), 2) as night_repeat_rate_pct,
       round(avg(night_orders), 3)                             as avg_night_orders_per_night_customer
from c
