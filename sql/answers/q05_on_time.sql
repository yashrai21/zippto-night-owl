-- Q5. On-time % (delivered_minutes <= promised_minutes) for night and day orders since launch.
select day_part,
       count(*)                                             as delivered_orders,
       count(*) filter (where is_on_time)                   as on_time_orders,
       count(*) filter (where not is_on_time)               as late_orders,
       round(100.0 * avg(case when is_on_time then 1 else 0 end), 2) as on_time_pct,
       round(avg(delivered_minutes), 2)                     as avg_delivered_minutes,
       round(avg(promised_minutes), 2)                      as avg_promised_minutes
from fct_orders
where is_since_launch
group by day_part
order by day_part desc
