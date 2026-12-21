-- Q1. How many delivered orders are there after cleaning (all 16 weeks)?
-- fct_orders = status DELIVERED, test orders excluded, duplicates removed, refunds held separately.
select count(*) as delivered_orders,
       min(created_at_ist) as first_order_ist,
       max(created_at_ist) as last_order_ist
from fct_orders
