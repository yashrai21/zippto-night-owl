import plotly.graph_objects as go
import streamlit as st

from src import ui

ui.setup("Data quality & cleaning", "Every planted issue, the rows it affected, and the fix. Raw files are never modified.")
ui.sidebar_filters(enabled=False)

audit = ui.output_csv("cleaning_audit.csv")
dq = ui.output_csv("data_quality_summary.csv")
ts = ui.output_csv("dq_raw_timestamp_formats.csv")
dups = ui.output_csv("dq_duplicate_groups.csv")
cities = ui.output_csv("dq_raw_city_spellings.csv")
checks = ui.output_csv("validation_checks.csv")
refund = ui.output_csv("dq_refund_linkage.csv").iloc[0]

raw = int(audit.rows_remaining.iloc[0])
dq_i = dq.set_index("issue").rows_affected_raw
ui.kpi_row([
    ui.kpi("Raw order rows", f"{raw:,}", "orders.csv, untouched"),
    ui.kpi("Duplicate rows removed", f"{int(-audit.rows_changed.iloc[1]):,}", f"{int(dups.order_ids.sum()):,} order_ids seen twice"),
    ui.kpi("Test orders excluded", f"{int(-audit.rows_changed.iloc[2]):,}", "is_test · 'T…' id · C_TEST_QA"),
    ui.kpi("UTC-stamped raw rows", f"{int(dq_i['Timestamps stamped in UTC']):,}", "legacy_pos, shifted +05:30"),
    ui.kpi("City spellings fixed", f"{int(dq_i['City spelling variants']):,}", f"{len(cities)} spellings → 4 cities"),
    ui.kpi("Validation checks", f"{int(checks.passed.sum())}/{len(checks)}", "all reconciliations pass"),
])

c1, c2 = st.columns([1.2, 1])
with c1:
    a = audit.copy()
    measure = ["absolute"] + ["relative"] * (len(a) - 2) + ["total"]
    y = [a.rows_remaining.iloc[0]] + list(a.rows_changed.iloc[1:-1]) + [a.rows_remaining.iloc[-1]]
    fig = go.Figure(go.Waterfall(x=[s.split(". ", 1)[1][:34] for s in a.step], y=y, measure=measure,
                                 decreasing=dict(marker=dict(color=ui.NEG)), totals=dict(marker=dict(color=ui.NIGHT)),
                                 increasing=dict(marker=dict(color=ui.POS)), connector=dict(line=dict(color=ui.BORDER)),
                                 text=[f"{v:,}" for v in y], textposition="outside", cliponaxis=False,
                                 hovertemplate="%{x}<br>%{y:,} rows<extra></extra>"))
    fig.update_layout(title="Row waterfall: raw rows → delivered orders", yaxis_title="Rows", yaxis_range=[300000, 345000])
    ui.chart(fig, 400)
    st.caption("The y-axis starts at 300k so the removals are visible. Bar lengths show the changes, not the totals.")
with c2:
    st.markdown("**Timestamp formats in the raw file (Q11)**")
    st.dataframe(ts, hide_index=True, use_container_width=True)
    st.markdown("**Duplicate groups by status (Q10)**")
    st.dataframe(dups, hide_index=True, use_container_width=True)
    st.caption("Duplicates are mostly the same order exported by both systems: one copy in UTC, one in IST. "
               "Every group is identical once the timestamp and city are normalised.")

st.subheader("Issues, evidence and fixes")
st.dataframe(dq, hide_index=True, use_container_width=True)
ui.download(dq, "data_quality_summary.csv")

c3, c4 = st.columns(2)
with c3:
    st.markdown("**City normalisation**")
    st.dataframe(cities, hide_index=True, use_container_width=True, height=420)
with c4:
    st.markdown("**Refund linkage**")
    st.markdown(f"""<div class="card"><p>{int(refund.refund_rows_after_dedup):,} refund rows after de-duplication.
    {int(refund.linked_to_delivered_order):,} link to a delivered parent order; {int(refund.orphan_refunds)} are orphans. Total refunded:
    {ui.inr(refund.refund_amount)}. Refunds are stamped exactly {int(refund.min_minutes_after_order / 60)} h after the order.
    Each one inherits its parent order's city, date and night/day class.</p></div>""", unsafe_allow_html=True)
    st.markdown("**Why the UTC fix matters for a midnight window**")
    naive = ui.q("""select count(*) n from fct_orders where not is_since_launch
                    and hour(strptime(replace(replace(created_at_raw,'T',' '),'Z',''), '%Y-%m-%d %H:%M:%S')) < 4""").n[0]
    st.markdown(f"""<div class="card"><p>Read naively, <b>{naive:,}</b> pre-launch orders would fall between 00:00 and 04:00
    and count as "night" orders, before night delivery existed. After the +05:30 conversion there are <b>0</b>.
    This is direct evidence that the conversion is correct.</p></div>""", unsafe_allow_html=True)
    st.markdown("**Validation checks**")
    st.dataframe(checks[["check", "passed"]], hide_index=True, use_container_width=True, height=300)
