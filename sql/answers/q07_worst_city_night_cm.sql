-- Q7. Which city has the most negative contribution margin per night order (since launch)?
-- Store cost per city = 2,300 x that city's night-enabled store-nights (full calendar).
with ord as (
    select city, count(*) as night_orders, avg(gmv) as aov,
           sum(net_revenue) as net_revenue, sum(rider_cost) as rider_cost, sum(packaging_cost) as packaging_cost,
           sum(refund_amount) as refunds
    from fct_orders where is_since_launch and is_night group by city
),
store as (
    select city, sum(store_night_cost) as night_store_cost, count(*) as store_nights
    from store_nights_enriched group by city
)
select rank() over (order by (o.net_revenue - o.rider_cost - o.packaging_cost - s.night_store_cost) / o.night_orders) as worst_rank,
       o.city, o.night_orders, s.store_nights,
       round(o.night_orders * 1.0 / s.store_nights, 1)       as orders_per_store_night,
       round(o.aov, 2)                                       as night_aov,
       round(o.net_revenue / o.night_orders, 2)              as net_revenue_per_order,
       round(o.rider_cost / o.night_orders, 2)               as rider_cost_per_order,
       round(o.packaging_cost / o.night_orders, 2)           as packaging_per_order,
       round(s.night_store_cost / o.night_orders, 2)         as store_cost_per_order,
       round((o.net_revenue - o.rider_cost - o.packaging_cost - s.night_store_cost) / o.night_orders, 2) as cm_per_night_order,
       round(o.net_revenue - o.rider_cost - o.packaging_cost - s.night_store_cost, 2) as night_contribution_total
from ord o join store s using (city)
order by worst_rank
