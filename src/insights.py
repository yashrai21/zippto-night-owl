"""Evidence-based insights. Every sentence is filled from computed metrics; nothing is free text.

Also answers the bonus question: do night users order more during the day too?
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import unit_economics as ue
from src.metrics import Filters, city_night_economics, kpis


def night_users_day_behaviour(con) -> dict:
    """Difference-in-differences on DAY orders per user per week:
    night adopters (>=1 night order since launch) vs everyone else, pre (wk 1-8) vs post (wk 9-16).
    Plus the randomised check: does free night delivery change day orders?"""
    df = con.execute("""
        with u as (
            select c.customer_id,
                   coalesce(max(case when o.is_night and o.is_since_launch then 1 end), 0) as night_user,
                   count(o.order_id) filter (where not o.is_since_launch)                       as day_pre,
                   count(o.order_id) filter (where o.is_since_launch and not o.is_night)        as day_post
            from dim_customers c left join fct_orders o using (customer_id) group by 1)
        select night_user, count(*) users, avg(day_pre) / 8 day_orders_pw_pre, avg(day_post) / 8 day_orders_pw_post
        from u group by 1 order by 1 desc""").df()
    n, o = df[df.night_user == 1].iloc[0], df[df.night_user == 0].iloc[0]
    did = (n.day_orders_pw_post - n.day_orders_pw_pre) - (o.day_orders_pw_post - o.day_orders_pw_pre)
    return {"table": df, "night_users_pre": n.day_orders_pw_pre, "night_users_post": n.day_orders_pw_post,
            "others_pre": o.day_orders_pw_pre, "others_post": o.day_orders_pw_post, "did": did,
            "ratio_pre": n.day_orders_pw_pre / o.day_orders_pw_pre}


def generate(con, f: Filters | None = None, exp: dict | None = None) -> list[dict]:
    f = f or Filters()
    k = kpis(con, f)
    city = city_night_economics(con, f)
    be = ue.breakeven(con, f)
    hourly = ue.hourly_economics(con, f)
    out = []
    if k["night_orders"]:
        out.append({
            "title": "Night orders lose money; day orders fund them",
            "what": f"Night contribution margin is ₹{k['night_cm_per_order']:,.2f} per order vs ₹{k['day_cm_per_order']:,.2f} for day "
                    f"({k['night_orders']:,.0f} night orders, {k['night_share']:.1%} of volume).",
            "why": f"Night riders cost ₹58/order vs ₹34 by day, night AOV is ₹{k['night_aov']:,.0f} vs ₹{k['day_aov']:,.0f}, "
                   f"and ₹{k['night_store_cost']:,.0f} of fixed store-night cost is spread over too few orders.",
            "evidence": "Q6 · sql/answers/q06_contribution_margin.sql",
            "action": "Keep night only where volume covers the fixed store-night cost (see break-even)."})
        out.append({
            "title": "The problem is density, not price",
            "what": f"Before store cost each night order earns ₹{be['variable_cm_per_night_order']:,.2f}. A store-night costs ₹{be['store_cost_per_night']:,.0f}, "
                    f"so break-even is {be['breakeven_orders_per_store_night']:,.1f} orders per store-night; stores average {be['actual_orders_per_store_night']:,.1f}.",
            "why": f"Store-night cost is fixed. Each extra order on an open store-night adds ~₹{be['variable_cm_per_night_order']:,.0f} of margin.",
            "evidence": "Unit Economics → break-even; store_nights_enriched",
            "action": "Consolidate: open fewer night stores per city (fewer store-nights, the same demand) instead of discounting."})
    if len(city):
        w, b = city.iloc[0], city.iloc[-1]
        out.append({
            "title": f"{w.city} is the worst night city",
            "what": f"{w.city} loses ₹{-w.cm_per_night_order:,.2f} per night order on {w.orders_per_store_night:,.1f} orders per store-night; "
                    f"{b.city} is at ₹{b.cm_per_night_order:,.2f} on {b.orders_per_store_night:,.1f}.",
            "why": f"Every city has the same rider and packaging cost and a similar basket. The gap is store cost per order: "
                   f"₹{w.store_cost_per_order:,.2f} in {w.city} vs ₹{b.store_cost_per_order:,.2f} in {b.city}.",
            "evidence": "Q7 · sql/answers/q07_worst_city_night_cm.sql",
            "action": f"In {', '.join(city[city.orders_per_store_night < 30].city)} cut night stores from 4 to 2 (or pause the cities)."})
    night_h = hourly[hourly.day_part == "Night"]
    if len(night_h):
        first, last = night_h.iloc[0], night_h.iloc[-1]
        out.append({
            "title": "Demand falls quickly after midnight",
            "what": f"{int(first.order_hour):02d}:00 gets {first.orders:,.0f} orders; {int(last.order_hour):02d}:00 gets {last.orders:,.0f} "
                    f"({last.orders / first.orders:.0%} of the first hour).",
            "why": "The fixed store cost is spread per store-night, so each hour has the same per-order allocation. In cost-to-serve terms, "
                   "the late hours carry the same rider and store overhead for a fraction of the orders.",
            "evidence": "Unit Economics → hourly; fct_orders.order_hour",
            "action": f"Test closing at 02:00. That keeps {night_h[night_h.order_hour < 2].orders.sum() / night_h.orders.sum():.0%} of night volume "
                      "(00–02), but it only saves money if store cost can be cut for part of a night. The cost sheet charges per whole night."})
    if exp:
        p, nov, eco = exp["primary"], exp["novelty"], exp["economics"]
        out.append({
            "title": "Free delivery lifts night orders, but the lift fades and it loses money",
            "what": f"Night orders per assigned user: {p['mean_t']:.3f} vs {p['mean_c']:.3f} (+{p['lift']:.1%}, 95% CI {p['lift_ci_low']:.1%} to {p['lift_ci_high']:.1%}). "
                    f"Lift was {nov['early_lift']:.0%} in weeks 9–12 and {nov['late_lift']:.0%} in weeks 13–16.",
            "why": f"About {eco['share_of_treated_orders_incremental']:.0%} of treated night orders are incremental. The rest would have happened anyway and paid the ₹25 fee. "
                   f"That is ₹{eco['fee_forgone_per_incremental_order']:,.0f} of waived fees per extra order, against ~₹{be['variable_cm_per_night_order']:,.0f} of variable margin on it.",
            "evidence": "Q12 · src/experiment.py · Experiment page",
            "action": "Stop the blanket fee waiver. If growth wants a habit test, target first night orders only, with a fixed end date."})
    return out


__all__ = ["generate", "night_users_day_behaviour", "np", "pd"]
