-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked.
-- Refunds are attributed to the PARENT order (so they follow the order's date and city).
select rank() over (order by sum(gmv) - sum(refund_amount) desc) as rank,
       city,
       count(*)                                  as orders,
       round(sum(gmv), 2)                        as gmv,
       round(sum(refund_amount), 2)              as refunds,
       round(sum(gmv) - sum(refund_amount), 2)   as net_gmv
from fct_orders
where is_since_launch
group by city
order by rank
