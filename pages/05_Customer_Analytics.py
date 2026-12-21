import plotly.graph_objects as go
import streamlit as st

from src import ui
from src.insights import night_users_day_behaviour

ui.setup("Customer analytics", "Who orders at night, how often they come back, and whether night ordering changes day behaviour.")
f = ui.sidebar_filters()
ui.scope(f)
w, p = f.order_where()

seg = ui.q(f"""
    with c as (select customer_id, city, count(*) filter (where is_night) n_night, count(*) filter (where not is_night) n_day
               from fct_orders where {w} group by all)
    select city, count(*) customers,
           count(*) filter (where n_night > 0 and n_day = 0) night_only,
           count(*) filter (where n_night > 0 and n_day > 0) night_and_day,
           count(*) filter (where n_night = 0) day_only,
           count(*) filter (where n_night > 0) night_customers,
           count(*) filter (where n_night >= 2) night_repeaters,
           avg(n_night) filter (where n_night > 0) night_orders_per_night_customer
    from c group by city order by city""", p)
if seg.empty or not seg.customers.sum():
    ui.empty_state()
    st.stop()
tot = seg.sum(numeric_only=True)
rep = tot.night_repeaters / tot.night_customers if tot.night_customers else float("nan")
freq = ui.q(f"select avg(n) from (select count(*) n from fct_orders where {w} and is_night group by customer_id)", p).iloc[0, 0]
ui.kpi_row([
    ui.kpi("Unique customers", f"{int(tot.customers):,}", "with ≥1 delivered order in scope"),
    ui.kpi("Night customers", f"{int(tot.night_customers):,}", f"{tot.night_customers / tot.customers:.1%} of customers", ui.NIGHT),
    ui.kpi("Night repeat rate (Q8)", ui.pct(rep), f"{int(tot.night_repeaters):,} with ≥2 night orders", ui.NIGHT),
    ui.kpi("Night orders / night customer", f"{freq:.2f}" if freq == freq else "–", "frequency", ui.NIGHT),
    ui.kpi("Night-only customers", f"{int(tot.night_only):,}", "never ordered by day in scope"),
])

c1, c2 = st.columns(2)
with c1:
    dist = ui.q(f"""select least(n, 10) k, count(*) customers from
                    (select customer_id, count(*) n from fct_orders where {w} and is_night group by 1) group by 1 order by 1""", p)
    if len(dist):
        fig = go.Figure(go.Bar(x=[str(k) if k < 10 else "10+" for k in dist.k], y=dist.customers, marker=dict(color=ui.NIGHT, cornerradius=4),
                               hovertemplate="%{x} night orders: %{y:,} customers<extra></extra>"))
        fig.update_layout(title="Night order frequency per night customer", xaxis_title="Night orders since launch", yaxis_title="Customers")
        ui.chart(fig)
with c2:
    s2 = seg.assign(rate=seg.night_repeaters / seg.night_customers).sort_values("rate")
    fig = go.Figure(go.Bar(x=s2.rate, y=s2.city, orientation="h", marker=dict(color=ui.NIGHT, cornerradius=4),
                           text=[ui.pct(v) for v in s2.rate], textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}: %{x:.1%} repeat<extra></extra>"))
    fig.update_layout(title="Night repeat rate by city", xaxis=dict(tickformat=".0%"))
    ui.pad_hbar(fig, list(s2.rate))
    ui.chart(fig)

st.subheader("Night customer retention: launch-week cohorts")
coh = ui.q(f"""
    with first as (select customer_id, min(week_num) w0 from fct_orders where {w} and is_night group by 1),
         act as (select distinct customer_id, week_num from fct_orders where {w} and is_night)
    select f.w0 cohort, a.week_num - f.w0 weeks_since, count(distinct a.customer_id) active,
           (select count(*) from first x where x.w0 = f.w0) size
    from first f join act a using (customer_id) group by all order by 1, 2""", p + p)
if len(coh):
    coh["rate"] = coh.active / coh["size"]
    pv = coh.pivot(index="cohort", columns="weeks_since", values="rate")
    fig = go.Figure(go.Heatmap(z=pv.values, x=[f"+{c}" for c in pv.columns], y=[f"Week {c}" for c in pv.index], zmin=0, zmax=1,
                               colorscale=[[i / (len(ui.SEQ) - 1), c] for i, c in enumerate(ui.SEQ)], xgap=2, ygap=2,
                               text=[[f"{v:.0%}" if v == v else "" for v in r] for r in pv.values], texttemplate="%{text}",
                               colorbar=dict(title="active", tickformat=".0%", thickness=10),
                               hovertemplate="%{y} cohort, %{x} weeks later: %{z:.1%} ordered at night<extra></extra>"))
    fig.update_layout(title="Share of each first-night-order cohort ordering at night again, by week", xaxis_title="Weeks since first night order")
    ui.chart(fig, 380)

c3, c4 = st.columns([1, 1])
with c3:
    st.markdown("**Customer segments by city**")
    st.dataframe(seg, hide_index=True, use_container_width=True,
                 column_config={"night_orders_per_night_customer": st.column_config.NumberColumn("night orders / night cust.", format="%.2f")})
    ui.download(seg, "customer_segments.csv")
with c4:
    st.markdown("**Bonus: do night users order more during the day too?**")
    d = night_users_day_behaviour(ui.con())
    t = d["table"].assign(segment=lambda x: x.night_user.map({1: "Night users", 0: "Everyone else"}))
    fig = go.Figure()
    for col, name, color in [("day_orders_pw_pre", "Weeks 1–8 (before launch)", ui.CONTROL), ("day_orders_pw_post", "Weeks 9–16 (after)", ui.DAY)]:
        fig.add_bar(x=t.segment, y=t[col], name=name, marker=dict(color=color, cornerradius=4),
                    hovertemplate="%{x}<br>" + name + ": %{y:.3f} day orders/user/week<extra></extra>")
    fig.update_layout(title="Day orders per user-week", barmode="group", yaxis_title="Day orders / user / week")
    ui.chart(fig, 300)
    st.caption(f"Difference-in-differences: {d['did']:+.3f} day orders per user-week. Night users ordered by day at "
               f"{d['ratio_pre']:.2f}× the rate of other customers before launch. Night orders add to day orders; they do not replace "
               "them or pull extra day orders with them. All customers, ignoring the sidebar filters.")
