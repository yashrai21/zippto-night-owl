-- Q3. Share of delivered orders since launch that are night orders (00:00-04:00 IST).
select count(*) filter (where is_night)                               as night_orders,
       count(*)                                                       as all_orders_since_launch,
       round(100.0 * count(*) filter (where is_night) / count(*), 2)  as night_share_pct
from fct_orders
where is_since_launch
