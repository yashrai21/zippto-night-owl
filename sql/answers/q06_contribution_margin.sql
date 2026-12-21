-- Q6. Contribution margin per order, night vs day, since launch.
-- Net revenue = 22% x (GMV - discount) + delivery fee          (cost_sheet.json)
-- CM = net revenue - rider cost(hour) - packaging - night store cost
-- Night store cost = 2,300 x EVERY night-enabled store-night since launch (incl. zero-order nights),
-- taken from the full store-night calendar, not from nights that happened to have orders.
-- Headline follows the cost-sheet formula (refunds not deducted); cm_per_order_after_refunds
-- additionally deducts the full refunded amount (sensitivity, see docs/assumptions.md).
with ord as (
    select day_part,
           count(*)                    as orders,
           sum(gmv)                    as gmv,
           sum(discount)               as discount,
           sum(merch_margin)           as merch_margin,
           sum(delivery_fee)           as delivery_fee,
           sum(net_revenue)            as net_revenue,
           sum(rider_cost)             as rider_cost,
           sum(packaging_cost)         as packaging_cost,
           sum(refund_amount)          as refunds
    from fct_orders where is_since_launch group by day_part
),
store as (
    select 'Night' as day_part, sum(store_night_cost) as night_store_cost,
           count(*) as store_nights, count(*) filter (where is_zero_order_night) as zero_order_store_nights
    from store_nights_enriched
)
select o.day_part, o.orders,
       round(o.gmv, 2) as gmv, round(o.discount, 2) as discount, round(o.merch_margin, 2) as merch_margin_22pct,
       round(o.delivery_fee, 2) as delivery_fee, round(o.net_revenue, 2) as net_revenue,
       round(o.rider_cost, 2) as rider_cost, round(o.packaging_cost, 2) as packaging_cost,
       round(coalesce(s.night_store_cost, 0), 2) as night_store_cost,
       coalesce(s.store_nights, 0) as store_nights, coalesce(s.zero_order_store_nights, 0) as zero_order_store_nights,
       round(o.net_revenue - o.rider_cost - o.packaging_cost - coalesce(s.night_store_cost, 0), 2) as contribution_total,
       round((o.net_revenue - o.rider_cost - o.packaging_cost - coalesce(s.night_store_cost, 0)) / o.orders, 2) as cm_per_order,
       round(o.refunds, 2) as refunds,
       round((o.net_revenue - o.rider_cost - o.packaging_cost - coalesce(s.night_store_cost, 0) - o.refunds) / o.orders, 2) as cm_per_order_after_refunds
from ord o left join store s using (day_part)
order by o.day_part desc
