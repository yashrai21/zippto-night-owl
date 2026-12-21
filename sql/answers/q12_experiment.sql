-- Q12. Night orders per ASSIGNED user since launch, free_delivery vs control, and % lift.
-- Intention-to-treat: denominator = every customer in experiment_assignment.csv,
-- including the users who never ordered at night.
with per_group as (
    select c.experiment_group,
           count(*)                                       as assigned_users,
           sum(coalesce(n.night_orders, 0))               as night_orders
    from dim_customers c
    left join (select customer_id, count(*) as night_orders
               from fct_orders where is_since_launch and is_night group by customer_id) n using (customer_id)
    group by c.experiment_group
)
select experiment_group, assigned_users, night_orders,
       round(night_orders * 1.0 / assigned_users, 4) as night_orders_per_assigned_user,
       round(100.0 * ((night_orders * 1.0 / assigned_users)
             / (select night_orders * 1.0 / assigned_users from per_group where experiment_group = 'control') - 1), 2) as lift_vs_control_pct
from per_group
order by experiment_group desc
