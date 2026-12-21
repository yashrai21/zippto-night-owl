import plotly.graph_objects as go
import streamlit as st

from src import ui
from src.metrics import by_dim, kpis, weekly

ui.setup("Revenue & business performance", "GMV, net GMV (after refunds) and AOV by city, day part and week.")
f = ui.sidebar_filters()
ui.scope(f)
con = ui.con()
k = kpis(con, f)
if not k["orders"]:
    ui.empty_state()
    st.stop()

ui.kpi_row([
    ui.kpi("GMV", ui.inr_compact(k["gmv"]), "delivered orders"),
    ui.kpi("Refunds", ui.inr_compact(k["refunds"]), f"{k['refunds'] / k['gmv']:.2%} of GMV"),
    ui.kpi("Net GMV", ui.inr_compact(k["net_gmv"]), "GMV − refunds (Q2)"),
    ui.kpi("AOV", ui.inr(k["aov"]), f"night {ui.inr(k['night_aov'])} · day {ui.inr(k['day_aov'])}"),
    ui.kpi("On-time", ui.pct(k["on_time"]), f"night {ui.pct(k['night_on_time'])} · day {ui.pct(k['day_on_time'])}"),
])

c1, c2 = st.columns([1, 1.2])
city = by_dim(con, f, "city").sort_values("net_gmv")
with c1:
    fig = go.Figure(go.Bar(x=city.net_gmv, y=city.city, orientation="h", marker=dict(color=ui.NIGHT, cornerradius=4),
                           text=[ui.inr_compact(v) for v in city.net_gmv], textposition="outside", cliponaxis=False,
                           customdata=city[["gmv", "refunds", "orders"]],
                           hovertemplate="%{y}<br>Net GMV ₹%{x:,.0f}<br>GMV ₹%{customdata[0]:,.0f}<br>Refunds ₹%{customdata[1]:,.0f}"
                                         "<br>%{customdata[2]:,} orders<extra></extra>"))
    fig.update_layout(title="Net GMV by city, ranked (Q2)", xaxis_title="₹")
    ui.pad_hbar(fig, list(city.net_gmv))
    ui.chart(fig)
with c2:
    w = weekly(con, f)
    fig = go.Figure()
    for part in ["Day", "Night"]:
        d = w[w.day_part == part]
        if len(d):
            fig.add_scatter(x=d.week_num, y=d.net_gmv, name=part, mode="lines+markers", line=dict(color=ui.PART_COLORS[part], width=2),
                            marker=dict(size=8), hovertemplate=f"{part} wk %{{x}}: ₹%{{y:,.0f}}<extra></extra>")
    fig.add_vline(x=8.5, line=dict(color=ui.MUTED, dash="dot", width=1))
    fig.update_layout(title="Weekly net GMV by day part (all 16 weeks shown)", xaxis_title="Week", yaxis_title="₹", hovermode="x unified")
    ui.chart(fig)

c3, c4 = st.columns(2)
with c3:
    fig = go.Figure()
    for part in ["Day", "Night"]:
        d = w[w.day_part == part]
        if len(d):
            fig.add_scatter(x=d.week_num, y=d.aov, name=part, mode="lines+markers", line=dict(color=ui.PART_COLORS[part], width=2),
                            marker=dict(size=8), hovertemplate=f"{part} wk %{{x}}: ₹%{{y:,.0f}}<extra></extra>")
    fig.update_layout(title="AOV by week (Q4)", xaxis_title="Week", yaxis_title="₹ per order", hovermode="x unified")
    ui.chart(fig, 320)
with c4:
    cp = ui.q(f"""select city, day_part, count(*) orders, avg(gmv) aov from fct_orders where {f.order_where()[0]} group by all""",
              f.order_where()[1])
    fig = go.Figure()
    for part in ["Night", "Day"]:
        d = cp[cp.day_part == part].sort_values("city")
        if len(d):
            fig.add_bar(x=d.city, y=d.aov, name=part, marker=dict(color=ui.PART_COLORS[part], cornerradius=4),
                        hovertemplate=f"%{{x}} · {part}<br>AOV ₹%{{y:,.0f}}<extra></extra>")
    fig.update_layout(title="AOV night vs day by city", yaxis_title="₹ per order", barmode="group", bargroupgap=0.08)
    ui.chart(fig, 320)

st.subheader("City drill-down")
sel = st.selectbox("City", city.city.sort_values().tolist())
st_df = ui.q(f"""select store_id, day_part, count(*) orders, sum(gmv) gmv, sum(refund_amount) refunds, sum(gmv)-sum(refund_amount) net_gmv,
                        avg(gmv) aov, avg(case when is_on_time then 1.0 else 0 end) on_time
                 from fct_orders where {f.order_where()[0]} and city = ? group by all order by store_id, day_part""",
             f.order_where()[1] + [sel])
st.dataframe(st_df, hide_index=True, use_container_width=True,
             column_config={"gmv": st.column_config.NumberColumn("GMV ₹", format="%.0f"),
                            "refunds": st.column_config.NumberColumn("Refunds ₹", format="%.0f"),
                            "net_gmv": st.column_config.NumberColumn("Net GMV ₹", format="%.0f"),
                            "aov": st.column_config.NumberColumn("AOV ₹", format="%.2f"),
                            "on_time": st.column_config.ProgressColumn("On-time", format="%.3f", min_value=0, max_value=1)})
ui.download(city, "city_performance_filtered.csv", "Download city table")
