-- Q11. How many RAW rows have timestamps stamped in UTC?
-- Rule: raw created_at string in ISO form with a trailing 'Z' (e.g. 2026-08-24T13:17:47Z).
-- Counted on the untouched raw file: includes duplicates, test orders, refunds and cancellations.
select count(*) filter (where regexp_full_match(created_at, '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z')) as utc_rows,
       count(*) filter (where regexp_full_match(created_at, '\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}')) as naive_ist_rows,
       count(*)                                                                                     as raw_rows
from raw_orders
