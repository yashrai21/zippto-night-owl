import plotly.graph_objects as go
import streamlit as st

from src import ui
from src import unit_economics as UE
from src.metrics import city_night_economics, kpis

ui.setup("Unit economics", "Contribution margin = 22% × (GMV − discount) + delivery fee − rider cost − ₹7 packaging − night store cost.")
f = ui.sidebar_filters()
ui.scope(f, "store cost = every night-enabled store-night × ₹2,300, incl. zero-order nights")
con = ui.con()
k = kpis(con, f)
if not k["orders"]:
    ui.empty_state()
    st.stop()

ui.kpi_row([
    ui.kpi("Night CM / order", ui.inr(k["night_cm_per_order"], 2), f"total {ui.inr_compact(k['night_var_contrib'] - k['night_store_cost'])}", ui.NIGHT,
           negative=(k["night_cm_per_order"] or 0) < 0),
    ui.kpi("Day CM / order", ui.inr(k["day_cm_per_order"], 2), f"total {ui.inr_compact(k['day_var_contrib'])}", ui.DAY),
    ui.kpi("Night store cost", ui.inr_compact(k["night_store_cost"]), "fixed, full calendar"),
    ui.kpi("Total contribution", ui.inr_compact(k["contribution"]), f"{ui.inr(k['cm_per_order'], 2)} per order"),
])

c1, c2 = st.columns([1.25, 1])
with c1:
    part = st.radio("Bridge for", ["Night", "Day"], horizontal=True, label_visibility="collapsed")
    b = UE.bridge(con, f, part)
    if b.orders.iloc[0]:
        meas = ["absolute" if m == "total" and i == 0 else m for i, m in enumerate(b.measure)]
        fig = go.Figure(go.Waterfall(x=b.step, y=[v if m != "total" or i == 0 else None for i, (v, m) in enumerate(zip(b.per_order, b.measure))],
                                     measure=meas, connector=dict(line=dict(color=ui.BORDER)),
                                     decreasing=dict(marker=dict(color=ui.NEG)), increasing=dict(marker=dict(color=ui.POS)),
                                     totals=dict(marker=dict(color=ui.INK2)), text=[ui.inr(v, 2) for v in b.per_order],
                                     textposition="outside", cliponaxis=False, hovertemplate="%{x}<br>₹%{y:,.2f} per order<extra></extra>"))
        fig.update_layout(title=f"{part} margin bridge, ₹ per order", yaxis_title="₹ per order", xaxis_tickangle=-30)
        ui.chart(fig, 430)
    else:
        ui.empty_state(f"No {part.lower()} orders in this selection.")
with c2:
    c = city_night_economics(con, f)
    if len(c):
        fig = go.Figure()
        comps = [("net_rev_per_order", "Net revenue", ui.POS, 1), ("rider_per_order", "Rider", "#f2a600", -1),
                 ("packaging_per_order", "Packaging", "#ee7fac", -1), ("store_cost_per_order", "Store-night", ui.NEG, -1)]
        for col, name, color, sign in comps:
            fig.add_bar(y=c.city, x=sign * c[col], name=name, orientation="h", marker=dict(color=color),
                        hovertemplate=f"%{{y}} · {name}: ₹%{{x:,.2f}}<extra></extra>")
        fig.add_scatter(y=c.city, x=c.cm_per_night_order, mode="markers", name="CM / order",
                        marker=dict(symbol="diamond", size=12, color=ui.INK, line=dict(color="#fff", width=2)),
                        hovertemplate="%{y} CM ₹%{x:,.2f}<extra></extra>")
        fig.update_layout(title="Night economics per order by city (Q7)", barmode="relative", xaxis_title="₹ per night order")
        ui.chart(fig, 430)

st.subheader("Where the money goes: hour × city")
c3, c4 = st.columns(2)
with c3:
    h = UE.hourly_economics(con, f)
    fig = go.Figure(go.Bar(x=h.order_hour, y=h.cm_per_order, marker=dict(color=[ui.NEG if v < 0 else ui.POS for v in h.cm_per_order], cornerradius=4),
                           customdata=h[["orders", "rider_per_order", "store_per_order"]],
                           hovertemplate="%{x}:00<br>CM ₹%{y:,.2f}/order<br>%{customdata[0]:,} orders<br>rider ₹%{customdata[1]:.0f} · "
                                         "store ₹%{customdata[2]:,.2f}<extra></extra>"))
    fig.update_layout(title="CM per order by hour (IST)", xaxis_title="Hour", yaxis_title="₹ per order", xaxis=dict(dtick=2))
    ui.chart(fig, 340)
    st.caption("Night-hour store cost is each store-night's ₹2,300 spread over that night's orders.")
with c4:
    hm = UE.city_hour_heatmap(con, f).pivot(index="city", columns="order_hour", values="cm_per_order")
    if len(hm):
        lim = max(abs(hm.min().min()), abs(hm.max().max()))
        fig = go.Figure(go.Heatmap(z=hm.values, x=[f"{c:02d}" for c in hm.columns], y=hm.index, zmid=0, zmin=-lim, zmax=lim,
                                   colorscale=[[0, ui.NEG], [0.5, ui.NEU], [1, ui.POS]], xgap=2, ygap=2,
                                   colorbar=dict(title="₹/order", thickness=10),
                                   hovertemplate="%{y} · %{x}:00<br>CM ₹%{z:,.2f}/order<extra></extra>"))
        fig.update_layout(title="CM per order: city × hour", xaxis_title="Hour (IST)")
        ui.chart(fig, 340)

st.subheader("Store-night economics and break-even")
be = UE.breakeven(con, f)
s = UE.store_night_economics(con, f)
c5, c6 = st.columns([1.2, 1])
with c5:
    if len(s) and s.night_orders.sum():
        fig = go.Figure()
        for city, d in s.groupby("city"):
            fig.add_scatter(x=d.orders_per_night, y=d.cm_per_order, mode="markers", name=city, text=d.store_id, marker=dict(size=11, line=dict(color="#fff", width=2)),
                            hovertemplate="%{text}<br>%{x:.1f} orders/night<br>CM ₹%{y:,.2f}/order<extra></extra>")
        fig.add_vline(x=be["breakeven_orders_per_store_night"], line=dict(color=ui.INK2, dash="dash", width=1))
        fig.add_annotation(x=be["breakeven_orders_per_store_night"], y=0.04, yref="paper", showarrow=False, xanchor="right",
                           text=f"break-even ≈ {be['breakeven_orders_per_store_night']:.0f}/night", font=dict(size=11, color=ui.INK2))
        fig.add_hline(y=0, line=dict(color=ui.BORDER, width=1))
        fig.update_layout(title="Night-enabled stores: density vs margin", xaxis_title="Night orders per store-night", yaxis_title="CM ₹ per night order")
        ui.chart(fig, 400)
with c6:
    st.dataframe(s[["store_id", "city", "store_nights", "zero_order_nights", "orders_per_night", "cm_per_order", "contribution"]],
                 hide_index=True, use_container_width=True, height=400,
                 column_config={"orders_per_night": st.column_config.NumberColumn("orders/night", format="%.1f"),
                                "cm_per_order": st.column_config.NumberColumn("CM ₹/order", format="%.2f"),
                                "contribution": st.column_config.NumberColumn("Contribution ₹", format="%.0f")})
    ui.download(s, "store_night_economics.csv")

st.subheader("Sensitivity & what-if")
c7, c8 = st.columns([1, 1.3])
with c7:
    rider = st.slider("Rider cost change", -30, 30, 0, 5, format="%d%%")
    store = st.slider("Store-night cost change", -50, 50, 0, 5, format="%d%%")
    vol = st.slider("Night order volume change (store cost fixed)", -30, 60, 0, 5, format="%d%%")
    fee_on = st.checkbox("Override night delivery fee for every night order")
    fee = st.slider("Night fee ₹", 0, 40, 25, 5, disabled=not fee_on)
    refund = st.selectbox("Refund treatment", ["none", "margin", "full"],
                          format_func={"none": "Cost-sheet formula (no refund deduction)", "margin": "Deduct 22% margin lost on refunds",
                                       "full": "Deduct full refunded amount"}.get)
with c8:
    base = UE.scenario(con, f).set_index("day_part")
    sc = UE.scenario(con, f, rider_cost_pct=rider, store_cost_pct=store, night_fee=fee if fee_on else None,
                     refund_treatment=refund, extra_orders_pct=vol).set_index("day_part")
    cards = []
    for part, col in [("Night", ui.NIGHT), ("Day", ui.DAY)]:
        if part in sc.index:
            d = sc.loc[part, "cm_per_order"] - base.loc[part, "cm_per_order"]
            cards.append(ui.kpi(f"{part} CM / order (scenario)", ui.inr(sc.loc[part, "cm_per_order"], 2),
                                f"baseline {ui.inr(base.loc[part, 'cm_per_order'], 2)} · Δ {ui.inr(d, 2)}", col,
                                negative=sc.loc[part, "cm_per_order"] < 0))
    cards.append(ui.kpi("Total contribution (scenario)", ui.inr_compact(sc.contribution.sum()), f"baseline {ui.inr_compact(base.contribution.sum())}"))
    ui.kpi_row(cards)
    st.markdown("**Refund treatment sensitivity (headline = cost-sheet formula)**")
    st.dataframe(UE.refund_sensitivity(con, f), hide_index=True, use_container_width=True,
                 column_config={"night_cm_per_order": st.column_config.NumberColumn("Night ₹/order", format="%.2f"),
                                "day_cm_per_order": st.column_config.NumberColumn("Day ₹/order", format="%.2f")})
