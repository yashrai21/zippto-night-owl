-- Q10. How many duplicate order rows were removed?
-- Rule: rows sharing an order_id; one row kept per order_id (refunds carry their own '-R' id).
-- Run against the staging table built from the raw file (pipeline only).
select count(*) filter (where dup_rank > 1)                                   as duplicate_rows_removed,
       count(distinct order_id) filter (where dup_group_size > 1)            as duplicated_order_ids,
       count(*) filter (where dup_rank > 1 and status = 'DELIVERED' and not is_test) as removed_delivered_real,
       count(*) filter (where dup_rank > 1 and status = 'REFUNDED')          as removed_refund_rows,
       count(*) filter (where dup_rank > 1 and status = 'CANCELLED' and not is_test) as removed_cancelled_real,
       count(*) filter (where dup_rank > 1 and is_test)                      as removed_test_rows
from stg_orders_ranked
