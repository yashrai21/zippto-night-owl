-- Q4. Average order value (GMV) of night and day orders since launch.
-- aov_gmv is the answer (gross GMV per delivered order); net-of-refund AOV shown for context.
select day_part,
       count(*)                                         as orders,
       round(avg(gmv), 2)                               as aov_gmv,
       round(avg(gmv - refund_amount), 2)               as aov_net_of_refunds,
       round(avg(gmv - discount), 2)                    as aov_after_discount
from fct_orders
where is_since_launch
group by day_part
order by day_part desc
