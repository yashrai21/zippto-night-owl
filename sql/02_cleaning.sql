-- =====================================================================
-- 02_cleaning.sql : raw_orders  ->  clean, auditable analytical model
-- Run order matters; every block is executed top to bottom by src/cleaning.py.
-- Inputs : raw_orders (all VARCHAR, raw_row_id), raw_stores, raw_customers,
--          raw_riders, raw_experiment_assignment, cost_params,
--          cost_rider_by_hour, cfg (launch_ts, night_start_hour, night_end_hour, data_start)
-- =====================================================================

-- name: city_map
-- One canonical spelling per city. Keys are lower(trim(raw city)).
create or replace table city_map as
select * from (values
    ('mumbai',    'Mumbai'),    ('bombay',    'Mumbai'),
    ('bengaluru', 'Bengaluru'), ('bangalore', 'Bengaluru'), ('blr', 'Bengaluru'),
    ('gurugram',  'Gurugram'),  ('gurgaon',   'Gurugram'),
    ('hyderabad', 'Hyderabad'), ('hyd',       'Hyderabad')
) t(city_key, city_clean);

-- name: dim_stores
create or replace table dim_stores as
select s.store_id, m.city_clean as city, lower(s.night_enabled) = 'true' as night_enabled
from raw_stores s left join city_map m on lower(trim(s.city)) = m.city_key;

-- name: dim_customers
create or replace table dim_customers as
select c.customer_id, m.city_clean as city, cast(c.signup_date as date) as signup_date,
       e.experiment_group, cast(e.assigned_at as date) as assigned_at
from raw_customers c
left join city_map m on lower(trim(c.city)) = m.city_key
left join raw_experiment_assignment e using (customer_id);

-- name: stg_orders
-- Typed, standardised copy of every raw row (nothing dropped yet).
-- Timestamp rule: a raw value matching YYYY-MM-DDTHH:MM:SSZ is an explicit UTC instant
-- and is shifted +05:30 to IST; a naive "YYYY-MM-DD HH:MM:SS" value is already IST
-- and is kept as-is (no double conversion). IST has no DST, so the offset is constant.
create or replace table stg_orders as
select
    r.raw_row_id,
    r.order_id,
    regexp_replace(r.order_id, '-R$', '')                         as parent_order_id,
    r.customer_id, r.store_id, r.rider_id,
    r.city                                                        as city_raw,
    m.city_clean                                                  as city,
    r.created_at                                                  as created_at_raw,
    r.source_system,
    regexp_full_match(r.created_at, '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z')  as ts_is_utc,
    regexp_full_match(r.created_at, '\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}')   as ts_is_naive_ist,
    case
        when ts_is_utc       then strptime(r.created_at, '%Y-%m-%dT%H:%M:%SZ') + interval 330 minute
        when ts_is_naive_ist then strptime(r.created_at, '%Y-%m-%d %H:%M:%S')
    end                                                           as created_at_ist,
    upper(trim(r.status))                                         as status,
    cast(r.gmv as double)                                         as gmv,
    cast(r.discount as double)                                    as discount,
    cast(r.delivery_fee as double)                                as delivery_fee,
    nullif(trim(r.promo_code), '')                                as promo_code,
    cast(r.promised_minutes as integer)                           as promised_minutes,
    cast(r.delivered_minutes as double)                           as delivered_minutes,
    lower(r.is_test) = 'true'                                     as is_test_flag,
    -- test orders are identified three ways; all three agree in v1.1 (asserted in validation.py)
    (lower(r.is_test) = 'true' or r.customer_id = 'C_TEST_QA' or r.order_id like 'T%') as is_test
from raw_orders r
left join city_map m on lower(trim(r.city)) = m.city_key;

-- name: stg_orders_ranked
-- Duplicate rule: the same order_id appearing more than once (refunds have their own
-- "-R" id, so a refund can never be mistaken for a duplicate of its parent order).
-- We keep the natively-IST copy (ts_is_utc = false) first, then the earliest raw row.
-- validation.py asserts every duplicate group is identical after normalisation.
create or replace table stg_orders_ranked as
select *,
       row_number() over (partition by order_id order by ts_is_utc, raw_row_id) as dup_rank,
       count(*)     over (partition by order_id)                               as dup_group_size
from stg_orders;

-- name: int_orders
-- All statuses, test orders removed, duplicates removed.
create or replace table int_orders as
select * exclude (dup_rank, dup_group_size)
from stg_orders_ranked
where dup_rank = 1 and not is_test;

-- name: fct_refunds
-- One row per refund event, linked to its parent order.
create or replace table fct_refunds as
select r.order_id                as refund_id,
       r.parent_order_id         as order_id,
       r.created_at_ist          as refunded_at_ist,
       -r.gmv                    as refund_amount     -- stored positive
from int_orders r
where r.status = 'REFUNDED';

-- name: store_nights
-- The full calendar of night-enabled store-nights since launch, including nights with
-- zero orders. A "night" is the 00:00-04:00 IST window of night_date.
create or replace table store_nights as
with nights as (
    select cast(d as date) as night_date
    from cfg, range(cast(cfg.launch_ts as date),
                    -- end = last ORDER date. Refund rows are stamped 6h after their order, so using
                    -- max(created_at_ist) over all rows would add a phantom night (23 Nov) outside the window.
                    (select cast(max(created_at_ist) as date) from int_orders where status <> 'REFUNDED') + interval 1 day,
                    interval 1 day) t(d)
)
select s.store_id, s.city, n.night_date, p.night_store_cost as store_night_cost
from dim_stores s cross join nights n cross join cost_params p
where s.night_enabled;

-- name: fct_orders
-- Delivered, cleaned orders with every derived field used downstream.
create or replace table fct_orders as
with base as (
    select o.*,
           hour(o.created_at_ist)                                                   as order_hour,
           cast(o.created_at_ist as date)                                           as order_date,
           hour(o.created_at_ist) >= cfg.night_start_hour
               and hour(o.created_at_ist) <  cfg.night_end_hour                     as is_night,
           o.created_at_ist >= cfg.launch_ts                                        as is_since_launch,
           cast(floor(date_diff('day', cfg.data_start, cast(o.created_at_ist as date)) / 7) as integer) + 1 as week_num
    from int_orders o cross join cfg
    where o.status = 'DELIVERED'
),
refunds as (
    select order_id, sum(refund_amount) as refund_amount, count(*) as refund_events
    from fct_refunds group by order_id
),
store_night_counts as (
    select b.store_id, b.order_date, count(*) as store_night_orders
    from base b join dim_stores s using (store_id)
    where b.is_night and b.is_since_launch and s.night_enabled
    group by all
)
select
    b.order_id, b.customer_id, b.store_id, b.rider_id, b.city,
    b.created_at_raw, b.source_system, b.ts_is_utc, b.created_at_ist,
    b.order_date, b.order_hour, b.week_num,
    cfg.data_start + to_days(cast((b.week_num - 1) * 7 as integer))       as week_start,
    b.is_night, b.is_since_launch,
    case when b.is_night then 'Night' else 'Day' end                      as day_part,
    case when b.order_hour < 4  then '00-04 Night'
         when b.order_hour < 6  then '04-06 Early'
         when b.order_hour < 12 then '06-12 Morning'
         when b.order_hour < 17 then '12-17 Afternoon'
         when b.order_hour < 22 then '17-22 Evening'
         else '22-24 Late' end                                            as hour_band,
    c.experiment_group,
    b.gmv, b.discount, b.delivery_fee, b.promo_code,
    b.promised_minutes, b.delivered_minutes,
    b.delivered_minutes <= b.promised_minutes                             as is_on_time,
    coalesce(r.refund_amount, 0)                                          as refund_amount,
    coalesce(r.refund_events, 0) > 0                                      as is_refunded,
    -- unit economics (cost_sheet.json + cost_rider_by_hour.csv)
    b.gmv - b.discount                                                    as net_merch_value,
    p.gross_margin * (b.gmv - b.discount)                                 as merch_margin,
    p.gross_margin * (b.gmv - b.discount) + b.delivery_fee                as net_revenue,
    rc.rider_cost_per_order                                               as rider_cost,
    p.packaging_cost                                                      as packaging_cost,
    case when snc.store_night_orders is not null
         then p.night_store_cost / snc.store_night_orders else 0 end      as store_night_cost_alloc,
    p.gross_margin * (b.gmv - b.discount) + b.delivery_fee
        - rc.rider_cost_per_order - p.packaging_cost
        - coalesce(p.night_store_cost / snc.store_night_orders, 0)        as contribution_margin
from base b
cross join cfg
cross join cost_params p
left join refunds r                  using (order_id)
left join dim_customers c            using (customer_id)
left join cost_rider_by_hour rc      on rc.hour = b.order_hour
left join store_night_counts snc     on snc.store_id = b.store_id and snc.order_date = b.order_date
                                     and b.is_night and b.is_since_launch;

-- name: store_nights_enriched
create or replace table store_nights_enriched as
select sn.*, coalesce(k.orders, 0) as night_orders, coalesce(k.orders, 0) = 0 as is_zero_order_night
from store_nights sn
left join (
    select store_id, order_date as night_date, count(*) as orders
    from fct_orders where is_night and is_since_launch group by all
) k using (store_id, night_date);
