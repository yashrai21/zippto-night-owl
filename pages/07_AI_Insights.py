import os

import plotly.graph_objects as go
import streamlit as st

from src import ui
from src.ask_data import INTENTS, ask
from src.insights import generate

ui.setup("Insights, forecast & ask the data",
         "Every insight and chat answer comes from the computed metrics. No free-text numbers, no generated SQL.")
f = ui.sidebar_filters()
ui.scope(f, "insights follow the filters; the forecast and chat use the full cleaned data")
con = ui.con()
exp = ui.experiment_results()

tab1, tab2, tab3 = st.tabs(["Business insights", "4-week night demand forecast", "Ask the data"])

with tab1:
    ins = generate(con, f, exp)
    if not ins:
        ui.empty_state()
    for i in ins:
        st.markdown(f"""<div class="card"><h4>{i['title']}</h4><p><b>What:</b> {i['what']}</p><p><b>Why:</b> {i['why']}</p>
        <p><b>Action:</b> {i['action']}</p><p class="ev">Evidence: {i['evidence']}</p></div>""", unsafe_allow_html=True)

with tab2:
    fc = ui.forecast_results()
    h, fcd, acc = fc["history"], fc["forecast"], fc["accuracy"]
    fig = go.Figure()
    fig.add_scatter(x=list(fcd.week_num) + list(fcd.week_num[::-1]), y=list(fcd.pi95_high) + list(fcd.pi95_low[::-1]), fill="toself", mode="lines",
                    fillcolor="rgba(37,125,224,.10)", line=dict(width=0), name="95% interval", hoverinfo="skip")
    fig.add_scatter(x=list(fcd.week_num) + list(fcd.week_num[::-1]), y=list(fcd.pi80_high) + list(fcd.pi80_low[::-1]), fill="toself", mode="lines",
                    fillcolor="rgba(37,125,224,.20)", line=dict(width=0), name="80% interval", hoverinfo="skip")
    fig.add_scatter(x=h.week_num, y=h.night_orders, mode="lines+markers", name="Actual", line=dict(color=ui.NIGHT, width=2), marker=dict(size=8),
                    hovertemplate="Week %{x}: %{y:,} night orders<extra></extra>")
    fig.add_scatter(x=[h.week_num.iloc[-1]] + list(fcd.week_num), y=[h.night_orders.iloc[-1]] + list(fcd.forecast), mode="lines+markers",
                    name=f"Forecast ({fc['model']})", line=dict(color=ui.NIGHT, width=2, dash="dash"), marker=dict(size=8, symbol="circle-open"),
                    hovertemplate="Week %{x}: %{y:,.0f} forecast<extra></extra>")
    fig.update_layout(title="Weekly night orders: actual and 4-week forecast", xaxis_title="Week", yaxis_title="Night orders",
                      yaxis_rangemode="tozero")
    ui.chart(fig, 400)
    c1, c2 = st.columns([1, 1])
    with c1:
        st.markdown("**Forecast**")
        st.dataframe(fcd, hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.NumberColumn(format="%.0f") for c in ["forecast", "pi80_low", "pi80_high", "pi95_low", "pi95_high"]})
        ui.download(fcd, "forecast_night_orders.csv")
    with c2:
        st.markdown("**Rolling-origin backtest (train ≥ 4 weeks, horizons 1–4)**")
        st.dataframe(acc, hide_index=True, use_container_width=True,
                     column_config={"MAE": st.column_config.NumberColumn(format="%.1f"), "WAPE": st.column_config.NumberColumn(format="%.2%"),
                                    "bias": st.column_config.NumberColumn(format="%.1f")})
    st.caption("Night demand dropped from its launch peak as the free-delivery novelty wore off, then levelled out. Trend models carry the early "
               "decline forward and under-forecast, so the naive model wins. With 8 weeks of history and 10 backtest points the ranking is "
               "fragile. Intervals come from backtest errors and assume the current fee policy continues.")

with tab3:
    llm = bool(os.environ.get("ANTHROPIC_API_KEY"))
    st.caption(("Claude routes each question to one approved analysis (set ANTHROPIC_API_KEY). " if llm else
                "Keyword routing is active. Set ANTHROPIC_API_KEY for optional Claude routing. ") +
               "The answer always comes from a fixed analysis function, never from generated SQL.")
    with st.expander("What can I ask?"):
        st.markdown("\n".join(f"- **{k}**: {v[1]}" for k, v in INTENTS.items()))
    examples = ["Which city loses the most money at night?", "What happens to night orders after midnight?",
                "Is free delivery improving repeat purchases?", "Which hours have the worst contribution margins?",
                "What would happen if rider costs increased by 10%?", "How many orders do we need to break even in Hyderabad?"]
    cols = st.columns(3)
    for i, ex in enumerate(examples):
        if cols[i % 3].button(ex, use_container_width=True, key=f"ex{i}"):
            st.session_state["pending_q"] = ex
    if "chat" not in st.session_state:
        st.session_state.chat = []
    for m in st.session_state.chat:
        with st.chat_message(m["role"]):
            st.markdown(m["text"])
            if m.get("table") is not None:
                st.dataframe(m["table"], hide_index=True, use_container_width=True)
    qtext = st.chat_input("Ask about orders, margins, cities, hours, the experiment or the forecast…")
    qtext = qtext or st.session_state.pop("pending_q", None)
    if qtext:
        st.session_state.chat.append({"role": "user", "text": qtext})
        a = ask(con, qtext, exp=exp)
        meta = f"\n\n*intent `{a.intent}` · router: {a.router}{' · params: ' + str(a.params) if a.params else ''}*"
        st.session_state.chat.append({"role": "assistant", "text": a.text + meta, "table": a.table})
        st.rerun()
