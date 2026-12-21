import plotly.graph_objects as go
import streamlit as st

from src import ui
from src import unit_economics as UE
from src.metrics import city_night_economics, kpis, weekly

ui.setup("Executive overview", "Is Zippto's midnight-to-4 AM delivery making or losing money?")
f = ui.sidebar_filters()
ui.scope(f)
con = ui.con()
k = kpis(con, f)
if not k["orders"]:
    ui.empty_state()
    st.stop()
exp = ui.experiment_results()
p = exp["primary"]

night_cm, day_cm = k["night_cm_per_order"], k["day_cm_per_order"]
if k["night_orders"]:
    be = UE.breakeven(con, f)
    verdict = "Night delivery is losing money" if night_cm < 0 else "Night delivery is contribution-positive"
    st.markdown(f"""<div class="banner"><div class="t">{verdict}: {ui.inr(night_cm, 2)} per night order vs {ui.inr(day_cm, 2)} by day</div>
    <div class="b">A night store-night costs ₹2,300 and each night order adds {ui.inr(be['variable_cm_per_night_order'], 2)} of variable margin, so a store needs
    <b>{be['breakeven_orders_per_store_night']:.0f} orders a night</b> to break even. It gets {be['actual_orders_per_store_night']:.1f}.
    Free delivery lifts night orders by {ui.pct(p['lift'])}, but the lift fades week by week and the waived fees cost more than the extra orders earn.
    <b>Recommendation:</b> keep night delivery, end the blanket fee waiver, and consolidate night stores where density is low.</div></div>""",
                unsafe_allow_html=True)

ui.kpi_row([
    ui.kpi("Delivered orders", f"{k['orders']:,.0f}", f"{k['customers']:,.0f} customers"),
    ui.kpi("Net GMV", ui.inr_compact(k["net_gmv"]), f"GMV {ui.inr_compact(k['gmv'])} − refunds"),
    ui.kpi("Night order share", ui.pct(k["night_share"]), f"{k['night_orders']:,.0f} night orders", ui.NIGHT),
    ui.kpi("Night AOV", ui.inr(k["night_aov"]), "gross GMV / order", ui.NIGHT),
    ui.kpi("Day AOV", ui.inr(k["day_aov"]), "gross GMV / order", ui.DAY),
])
ui.kpi_row([
    ui.kpi("Night CM / order", ui.inr(night_cm, 2), "incl. full store-night cost", ui.NIGHT, negative=night_cm < 0),
    ui.kpi("Day CM / order", ui.inr(day_cm, 2), "no night store cost", ui.DAY, negative=day_cm < 0),
    ui.kpi("Night repeat rate", ui.pct(k["night_repeat_rate"]), f"of {k['night_customers']:,} night customers order ≥2×", ui.NIGHT),
    ui.kpi("Night on-time", ui.pct(k["night_on_time"]), f"day {ui.pct(k['day_on_time'])} · 15 vs 10 min promise", ui.NIGHT),
    ui.kpi("Free-delivery lift", f"+{ui.pct(p['lift'])}", f"95% CI {ui.pct(p['lift_ci_low'])}–{ui.pct(p['lift_ci_high'])} · all users", ui.FREE),
])

c1, c2 = st.columns([1.15, 1])
with c1:
    w = weekly(con, f)
    fig = go.Figure()
    for part in ["Day", "Night"]:
        d = w[w.day_part == part]
        if len(d):
            fig.add_scatter(x=d.week_num, y=d.orders, name=part, mode="lines+markers", line=dict(color=ui.PART_COLORS[part], width=2),
                            marker=dict(size=8), hovertemplate=f"{part} · week %{{x}}<br>%{{y:,}} orders<extra></extra>")
    fig.add_vline(x=8.5, line=dict(color=ui.MUTED, dash="dot", width=1))
    fig.add_annotation(x=8.5, y=1, yref="paper", text="Night launch", showarrow=False, xanchor="left", font=dict(size=11, color=ui.INK2))
    fig.update_layout(title="Weekly delivered orders by day part", xaxis_title="Week (1 = 3 Aug)", yaxis_title="Orders", hovermode="x unified", yaxis_rangemode="tozero")
    ui.chart(fig)
with c2:
    c = city_night_economics(con, f)
    if len(c):
        c = c.sort_values("cm_per_night_order")
        fig = go.Figure(go.Bar(x=c.cm_per_night_order, y=c.city, orientation="h",
                               marker=dict(color=[ui.NEG if v < 0 else ui.POS for v in c.cm_per_night_order], cornerradius=4),
                               text=[ui.inr(v, 2) for v in c.cm_per_night_order], textposition="outside", cliponaxis=False,
                               customdata=c[["orders_per_store_night", "store_cost_per_order"]],
                               hovertemplate="%{y}<br>CM/night order %{x:,.2f}<br>%{customdata[0]:.1f} orders per store-night<br>"
                                             "store cost/order ₹%{customdata[1]:,.2f}<extra></extra>"))
        fig.update_layout(title="Contribution margin per night order, by city", xaxis_title="₹ per night order")
        ui.pad_hbar(fig, list(c.cm_per_night_order))
        ui.chart(fig)
    else:
        ui.empty_state("No night orders in this selection.")

st.subheader("What to do: quantified plan (8-week since-launch base)")
plan = UE.recommendation_plan(con, exp)
show = plan.assign(change=plan.change.map(lambda v: ui.inr(v) if v else ""),
                   night_contribution=plan.night_contribution.map(ui.inr))[["step", "change", "night_contribution"]]
st.dataframe(show, hide_index=True, use_container_width=True)
st.caption("Fee step: measured by the randomised experiment (ITT change in night contribution per treated user). Consolidation: "
           "assumes the same demand is served from fewer stores, so pilot it first. The plan ignores sidebar filters.")
ui.download(plan, "recommendation_plan.csv")
