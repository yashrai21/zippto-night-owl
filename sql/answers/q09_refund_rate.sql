-- Q9. Refund rate (refunded GMV as % of GMV), night vs day, since launch.
-- Each refund inherits the night/day class and launch window of its PARENT order.
select day_part,
       count(*)                                                as orders,
       count(*) filter (where is_refunded)                     as refunded_orders,
       round(sum(gmv), 2)                                      as gmv,
       round(sum(refund_amount), 2)                            as refunded_gmv,
       round(100.0 * sum(refund_amount) / sum(gmv), 2)         as refund_rate_pct,
       round(100.0 * avg(case when is_refunded then 1 else 0 end), 2) as orders_refunded_pct
from fct_orders
where is_since_launch
group by day_part
order by day_part desc
