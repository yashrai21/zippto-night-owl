-- =====================================================================
-- 01_profiling.sql : raw data profiling + data-quality audit queries
-- All queries run against the untouched raw_* tables or the staging tables
-- built by 02_cleaning.sql. Used by src/cleaning.py -> outputs/*.csv
-- =====================================================================

-- name: raw_city_spellings
select city_raw, city as city_clean, count(*) as raw_rows
from stg_orders group by all order by city_clean, raw_rows desc;

-- name: raw_timestamp_formats
-- Q11 evidence: format of the raw created_at string vs source_system
select source_system,
       case when ts_is_utc then 'YYYY-MM-DDTHH:MM:SSZ (explicit UTC)'
            when ts_is_naive_ist then 'YYYY-MM-DD HH:MM:SS (naive, IST)'
            else 'UNPARSEABLE' end as timestamp_format,
       count(*) as raw_rows
from stg_orders group by all order by all;

-- name: raw_status_test
select status, is_test, count(*) as raw_rows from stg_orders group by all order by all;

-- name: duplicate_groups
select status, dup_group_size, count(distinct order_id) as order_ids,
       count(*) as rows_in_groups, sum(case when dup_rank > 1 then 1 else 0 end) as rows_removed,
       sum(case when dup_rank > 1 and ts_is_utc <> first_is_utc then 1 else 0 end) as removed_cross_system,
       sum(case when dup_rank > 1 and ts_is_utc =  first_is_utc then 1 else 0 end) as removed_same_system
from (select *, first_value(ts_is_utc) over (partition by order_id order by dup_rank) as first_is_utc
      from stg_orders_ranked)
where dup_group_size > 1
group by all order by all;

-- name: duplicate_consistency
-- Number of duplicate groups whose rows DISAGREE on any business field after normalisation.
-- Expected 0: duplicates are true copies (often the same order exported by both systems).
select count(*) as inconsistent_groups from (
    select order_id
    from stg_orders_ranked where dup_group_size > 1
    group by order_id
    having count(distinct (customer_id, store_id, rider_id, city, created_at_ist, status, gmv, discount,
                           delivery_fee, coalesce(promo_code,''), promised_minutes, coalesce(delivered_minutes,-1))) > 1
);

-- name: naive_parse_error
-- What goes wrong if UTC rows are NOT converted: delivered pre-launch orders that would be
-- misclassified as 00:00-04:00 "night" orders although night delivery did not exist yet.
select count(*) as prelaunch_orders_misread_as_night
from stg_orders_ranked, cfg
where dup_rank = 1 and not is_test and status = 'DELIVERED'
  and created_at_ist < cfg.launch_ts
  and hour(strptime(replace(replace(created_at_raw, 'T', ' '), 'Z', ''), '%Y-%m-%d %H:%M:%S')) < 4;

-- name: refund_linkage
select count(*) as refund_rows_after_dedup,
       count(p.order_id) as linked_to_delivered_order,
       count(*) - count(p.order_id) as orphan_refunds,
       sum(r.refund_amount) as refund_amount,
       sum(case when r.refund_amount > p.gmv + 0.005 then 1 else 0 end) as refunds_exceeding_order_gmv,
       min(date_diff('minute', p.created_at_ist, r.refunded_at_ist)) as min_minutes_after_order,
       max(date_diff('minute', p.created_at_ist, r.refunded_at_ist)) as max_minutes_after_order
from fct_refunds r left join fct_orders p using (order_id);

-- name: foreign_keys
select 'orders.customer_id -> customers' as relationship,
       count(*) filter (where c.customer_id is null) as orphan_rows
from int_orders o left join raw_customers c using (customer_id)
union all
select 'orders.store_id -> stores', count(*) filter (where s.store_id is null)
from int_orders o left join raw_stores s using (store_id)
union all
select 'orders.rider_id -> riders', count(*) filter (where r.rider_id is null)
from int_orders o left join raw_riders r using (rider_id)
union all
select 'customers -> experiment_assignment', count(*) filter (where e.customer_id is null)
from raw_customers c left join raw_experiment_assignment e using (customer_id)
union all
select 'order city = store city (after cleaning)', count(*) filter (where o.city <> s.city)
from int_orders o join dim_stores s using (store_id)
union all
select 'night order at non-night-enabled store', count(*) filter (where not s.night_enabled)
from fct_orders o join dim_stores s using (store_id) where o.is_night;

-- name: null_profile
select 'orders' as tbl, count(*) as rows,
       count(*) filter (where order_id is null) as null_order_id,
       count(*) filter (where customer_id is null) as null_customer_id,
       count(*) filter (where created_at is null) as null_created_at,
       count(*) filter (where gmv is null) as null_gmv,
       count(*) filter (where promo_code is null or promo_code = '') as null_promo_code,
       count(*) filter (where delivered_minutes is null or delivered_minutes = '') as null_delivered_minutes
from raw_orders;

-- name: null_delivered_minutes_by_status
select status, count(*) filter (where delivered_minutes is null) as null_delivered_minutes, count(*) as rows
from stg_orders group by all order by all;
