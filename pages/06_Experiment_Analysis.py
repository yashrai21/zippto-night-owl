import plotly.graph_objects as go
import streamlit as st

from src import ui

ui.setup("Experiment analysis: free night delivery vs control",
         "Randomised on 28 Sep 2026. Free-delivery users pay ₹0 at night, control users pay ₹25. The day fee is ₹15 for both. Intention-to-treat.")
ui.sidebar_filters(enabled=False)
exp = ui.experiment_results()
p, srm, nov, eco = exp["primary"], exp["srm"], exp["novelty"], exp["economics"]

ui.kpi_row([
    ui.kpi("Assigned users", f"{srm['n_free_delivery']:,} / {srm['n_control']:,}", f"free / control · SRM p = {srm['p_value']:.2f}"),
    ui.kpi("Night orders / user: free", f"{p['mean_t']:.4f}", f"{p['totals_t']:,} night orders", ui.FREE),
    ui.kpi("Night orders / user: control", f"{p['mean_c']:.4f}", f"{p['totals_c']:,} night orders", ui.CONTROL),
    ui.kpi("Lift (Q12)", f"+{ui.pct(p['lift'], 2)}", f"95% CI {ui.pct(p['lift_ci_low'])} – {ui.pct(p['lift_ci_high'])}", ui.FREE),
    ui.kpi("p-value (Welch)", f"{p['p_value']:.1e}", f"permutation p ≤ {p['permutation_p']:.4f}"),
    ui.kpi("Night contribution / user", ui.inr(eco["night_var_cm_per_user_t"] - eco["night_var_cm_per_user_c"], 2),
           "free − control (variable)", negative=True),
])

st.markdown(f"""<div class="banner" style="border-left-color:{ui.FREE}"><div class="t">Significant, but fading and unprofitable</div>
<div class="b">The waiver lifts night orders by {ui.pct(p['lift'])}, almost all from existing night users ordering more often. Night conversion
does not change. The lift falls from <b>{ui.pct(nov['early_lift'], 0)}</b> in weeks 9–12 to <b>{ui.pct(nov['late_lift'], 0)}</b> in weeks 13–16,
and is about 0% in week 16. Only {ui.pct(eco['share_of_treated_orders_incremental'], 0)} of free orders are incremental, so the waiver gives away
{ui.inr(eco['fee_forgone_per_incremental_order'])} in fees per extra order. Statistical significance is not commercial value.</div></div>""",
            unsafe_allow_html=True)

c1, c2 = st.columns(2)
with c1:
    wk = exp["weekly"]
    fig = go.Figure()
    fig.add_scatter(x=list(wk.week_num) + list(wk.week_num[::-1]), y=list(wk.lift_ci_high) + list(wk.lift_ci_low[::-1]), fill="toself", mode="lines",
                    fillcolor="rgba(0,184,148,.15)", line=dict(width=0), hoverinfo="skip", name="95% CI")
    fig.add_scatter(x=wk.week_num, y=wk.lift, mode="lines+markers", name="Weekly lift", line=dict(color=ui.FREE, width=2), marker=dict(size=8),
                    customdata=wk[["rate_free_delivery", "rate_control", "lift_ci_low", "lift_ci_high"]],
                    hovertemplate="Week %{x}<br>lift %{y:.1%} (CI %{customdata[2]:.1%} to %{customdata[3]:.1%})<br>free %{customdata[0]:.4f} · "
                                  "control %{customdata[1]:.4f}<extra></extra>")
    fig.add_hline(y=0, line=dict(color=ui.INK2, width=1))
    fig.update_layout(title="Novelty check: weekly lift in night orders per assigned user", xaxis_title="Week", yaxis=dict(tickformat=".0%"))
    ui.chart(fig)
    st.caption(f"Trend in weekly effect {nov['slope_per_week']:+.4f}/week (p = {nov['slope_p']:.3f}). User-level DiD late − early: "
               f"{nov['did_effect_change']:+.4f} (95% CI {nov['did_ci'][0]:+.4f} to {nov['did_ci'][1]:+.4f}, p = {nov['did_p']:.1e}).")
with c2:
    fig = go.Figure()
    for g in ["control", "free_delivery"]:
        col = "rate_free_delivery" if g == "free_delivery" else "rate_control"
        fig.add_scatter(x=wk.week_num, y=wk[col], mode="lines+markers", name=ui.GROUP_LABEL[g], line=dict(color=ui.GROUP_COLORS[g], width=2),
                        marker=dict(size=8), hovertemplate=f"{ui.GROUP_LABEL[g]} wk %{{x}}: %{{y:.4f}}<extra></extra>")
    fig.update_layout(title="Night orders per assigned user, by week", xaxis_title="Week", yaxis_title="Orders / user / week", hovermode="x unified")
    ui.chart(fig)

c3, c4 = st.columns(2)
with c3:
    m = [("Welch (delta method)", p["lift"], p["lift_ci_low"], p["lift_ci_high"]),
         ("Bootstrap percentile", p["lift"], p["bootstrap"]["lift_ci_low"], p["bootstrap"]["lift_ci_high"]),
         ("Neg. binomial GLM", p["nb_rate_ratio"] - 1, p["nb_rr_ci"][0] - 1, p["nb_rr_ci"][1] - 1),
         ("ANCOVA (covariates)", p["ancova"]["lift"], p["ancova"]["diff_ci_low"] / p["mean_c"], p["ancova"]["diff_ci_high"] / p["mean_c"]),
         ("Weeks 9–12", nov["early_lift"], *nov["early_lift_ci"]), ("Weeks 13–16", nov["late_lift"], *nov["late_lift_ci"])]
    m += [(f"City: {r.city}", r.lift, r.lift_ci_low, r.lift_ci_high) for r in exp["by_city"].itertuples()]
    names, est, lo, hi = zip(*m)
    fig = go.Figure(go.Scatter(x=est, y=names, mode="markers", marker=dict(size=10, color=ui.FREE, line=dict(color="#fff", width=2)),
                               error_x=dict(type="data", symmetric=False, array=[h - e for h, e in zip(hi, est)],
                                            arrayminus=[e - lo_ for e, lo_ in zip(est, lo)], color=ui.INK2, thickness=1.5, width=4),
                               hovertemplate="%{y}: %{x:.1%}<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=ui.INK2, width=1))
    fig.update_layout(title="Lift estimates with 95% CIs: methods, periods, cities", xaxis=dict(tickformat=".0%"), yaxis=dict(autorange="reversed"))
    ui.chart(fig, 420)
with c4:
    st.markdown("**Economics: does free delivery create profitable growth?**")
    st.markdown(f"""<div class="card">
    <p>Incremental night orders: <b>{eco['incremental_night_orders']:,.0f}</b> of {eco['treated_night_orders']:,} treated
    ({ui.pct(eco['share_of_treated_orders_incremental'], 0)}).</p>
    <p>Fees waived: <b>{ui.inr(eco['fee_revenue_forgone'])}</b>, which is {ui.inr(eco['fee_forgone_per_incremental_order'])} per incremental order.</p>
    <p>Night variable contribution per assigned user: {ui.inr(eco['night_var_cm_per_user_t'], 2)} (free) vs {ui.inr(eco['night_var_cm_per_user_c'], 2)} (control).</p>
    <p>Including day orders: {ui.inr(eco['total_var_cm_per_user_t'], 2)} vs {ui.inr(eco['total_var_cm_per_user_c'], 2)},
    so <b>{ui.inr_compact(eco['total_var_cm_change_total'])}</b> across the treated group over 8 weeks.</p>
    <p class="ev">Store-night cost is fixed and the same for both groups, so it is left out of this comparison.</p></div>""", unsafe_allow_html=True)
    inter = exp["interference"]
    st.markdown("**Interference check (shared riders and stores)**")
    st.dataframe(inter, hide_index=True, use_container_width=True)

st.subheader("Primary & secondary outcomes")
sec = exp["secondary"]
st.dataframe(sec, hide_index=True, use_container_width=True,
             column_config={c: st.column_config.NumberColumn(format="%.4f") for c in ["free_delivery", "control", "diff", "diff_ci_low", "diff_ci_high"]}
             | {"lift": st.column_config.NumberColumn(format="%.3f"), "p_value": st.column_config.NumberColumn(format="%.2e")})
st.caption("Primary outcome: night orders per assigned user (pre-specified in the brief). Other rows are secondary and exploratory. "
           "'Conditional' rows compare only users who ordered, so they are descriptive, not causal.")
ui.download(sec, "experiment_results.csv")

c5, c6 = st.columns(2)
with c5:
    st.markdown("**Randomisation balance (pre-launch covariates)**")
    st.dataframe(exp["balance"], hide_index=True, use_container_width=True,
                 column_config={c: st.column_config.NumberColumn(format="%.4f") for c in ["free_delivery", "control", "smd", "p_value"]})
    st.caption("All |SMD| < 0.1, so the groups are balanced. With 42k users, tiny differences can still reach p < 0.05. The ANCOVA estimate adjusts for them.")
with c6:
    st.markdown("**Method notes**")
    st.markdown(f"""<div class="card"><p><b>Unit:</b> customer, assigned once on launch day. <b>Denominator:</b> all assigned users (ITT), including the
    {(exp['users'].night_orders == 0).mean():.0%} with no night order.</p>
    <p><b>Inference:</b> Welch t-test and CI on the mean difference. Lift CI by the delta method, checked with a bootstrap ({p['bootstrap']['n_boot']}
    reps, seed {p['bootstrap']['seed']}), a permutation test, a negative-binomial count model and covariate-adjusted ANCOVA (HC1). CUPED on
    pre-launch orders cut variance by only {p['cuped']['variance_reduction']:.2%}, because day history barely predicts night ordering.</p>
    <p><b>SRM:</b> χ² = {srm['chi2']:.2f}, p = {srm['p_value']:.2f}, so no sample-ratio mismatch.</p>
    <p><b>Limits:</b> 8 weeks of outcome with a fading effect; shared riders and stores (no on-time spill-over seen); customer-level assignment
    (households could share); secondary metrics were not pre-registered.</p></div>""", unsafe_allow_html=True)
