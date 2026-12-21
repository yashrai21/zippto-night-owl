"""Unit economics: margin bridge, breakdowns, break-even and scenario sensitivity."""
from __future__ import annotations

import duckdb
import pandas as pd

from src.metrics import Filters, kpis, store_cost_total


def bridge(con, f: Filters, part: str) -> pd.DataFrame:
    """GMV -> discounts -> net merch value -> 22% margin -> + delivery fee -> net revenue
    -> rider -> packaging -> night store cost -> contribution. Totals and per order."""
    g = Filters(**{**f.__dict__, "day_parts": [part]})
    k = kpis(con, g)
    n = k["orders"] or float("nan")
    store = k["night_store_cost"] if part == "Night" else 0.0
    gm = con.execute("select gross_margin from cost_params").fetchone()[0]
    rows = [
        ("GMV", k["gmv"], "total"),
        ("Discounts", -k["discount"], "relative"),
        ("Net merchandise value", k["gmv"] - k["discount"], "total"),
        (f"Cost of goods ({1 - gm:.0%})", -(k["gmv"] - k["discount"]) * (1 - gm), "relative"),
        (f"Merchandise margin ({gm:.0%})", k["merch_margin"], "total"),
        ("Delivery fee", k["delivery_fee"], "relative"),
        ("Net revenue", k["net_revenue"], "total"),
        ("Rider cost", -k["rider_cost"], "relative"),
        ("Packaging", -k["packaging_cost"], "relative"),
        ("Night store cost", -store, "relative"),
        ("Contribution margin", k["net_revenue"] - k["rider_cost"] - k["packaging_cost"] - store, "total"),
    ]
    df = pd.DataFrame(rows, columns=["step", "amount", "measure"])
    df["per_order"] = df["amount"] / n
    df["orders"] = k["orders"]
    return df


def hourly_economics(con, f: Filters) -> pd.DataFrame:
    """Per-hour CM using the per-order store-night allocation (each night's cost spread over its orders)."""
    w, p = f.order_where()
    return con.execute(f"""
        select order_hour, day_part, count(*) orders, avg(gmv) aov, avg(net_revenue) net_rev_per_order,
               avg(rider_cost) rider_per_order, avg(packaging_cost) packaging_per_order,
               avg(store_night_cost_alloc) store_per_order, avg(contribution_margin) cm_per_order,
               sum(contribution_margin) contribution
        from fct_orders where {w} group by all order by order_hour""", p).df()


def city_hour_heatmap(con, f: Filters) -> pd.DataFrame:
    w, p = f.order_where()
    return con.execute(f"""
        select city, order_hour, count(*) orders, avg(contribution_margin) cm_per_order
        from fct_orders where {w} group by all order by city, order_hour""", p).df()


def store_night_economics(con, f: Filters) -> pd.DataFrame:
    """Per night-enabled store: orders per night, variable margin, store cost, contribution."""
    w, p = f.order_where("o")
    sw, sp = f.store_night_where()
    return con.execute(f"""
        with st as (select store_id, city, count(*) store_nights, sum(store_night_cost) store_cost,
                           count(*) filter (where is_zero_order_night) zero_order_nights
                    from store_nights_enriched where {sw} group by all),
             ord as (select store_id, count(*) night_orders,
                            sum(net_revenue - rider_cost - packaging_cost) variable_contribution
                     from fct_orders o where {w} and o.is_night group by store_id)
        select st.store_id, st.city, st.store_nights, st.zero_order_nights, coalesce(ord.night_orders,0) night_orders,
               coalesce(ord.night_orders,0) / st.store_nights orders_per_night,
               ord.variable_contribution / ord.night_orders variable_cm_per_order,
               st.store_cost, coalesce(ord.variable_contribution,0) - st.store_cost contribution,
               (coalesce(ord.variable_contribution,0) - st.store_cost) / nullif(ord.night_orders,0) cm_per_order,
               (st.store_cost / st.store_nights) / (ord.variable_contribution / ord.night_orders) breakeven_orders_per_night
        from st left join ord using (store_id) order by cm_per_order""", p + sp).df()


def breakeven(con, f: Filters) -> dict:
    """Orders per store-night needed for night CM = 0, given observed night variable margin."""
    k = kpis(con, Filters(**{**f.__dict__, "day_parts": ["Night"]}))
    store_cost = con.execute("select night_store_cost from cost_params").fetchone()[0]
    w, p = f.store_night_where()
    nights = con.execute(f"select count(*) from store_nights_enriched where {w}", p).fetchone()[0]
    var_cm = k["night_var_contrib"] / k["night_orders"] if k["night_orders"] else float("nan")
    return {"variable_cm_per_night_order": var_cm, "store_cost_per_night": store_cost,
            "breakeven_orders_per_store_night": store_cost / var_cm if var_cm and var_cm > 0 else float("inf"),
            "actual_orders_per_store_night": k["night_orders"] / nights if nights else float("nan"),
            "store_nights": nights}


def scenario(con, f: Filters, rider_cost_pct: float = 0.0, store_cost_pct: float = 0.0,
             night_fee: float | None = None, refund_treatment: str = "none",
             extra_orders_pct: float = 0.0) -> pd.DataFrame:
    """What-if on night & day CM per order.
    refund_treatment: 'none' (cost-sheet formula), 'margin' (lose 22% margin on refunded value),
                      'full' (refunded amount is a full cash loss).
    night_fee: replace every night order's delivery fee with this value.
    extra_orders_pct: scale night order volume (variable lines scale, store cost is fixed)."""
    w, p = f.order_where()
    gm = con.execute("select gross_margin from cost_params").fetchone()[0]
    d = con.execute(f"""
        select day_part, count(*) orders, sum(merch_margin) mm, sum(delivery_fee) fee, sum(rider_cost) rider,
               sum(packaging_cost) pack, sum(refund_amount) refunds
        from fct_orders where {w} group by day_part""", p).df().set_index("day_part")
    store = store_cost_total(con, f) * (1 + store_cost_pct / 100)
    out = []
    for part in d.index:
        r = d.loc[part]
        scale = 1 + extra_orders_pct / 100 if part == "Night" else 1.0
        fee = (night_fee * r.orders) if (part == "Night" and night_fee is not None) else r.fee
        refund_cost = {"none": 0.0, "margin": gm * r.refunds, "full": r.refunds}[refund_treatment]
        var = (r.mm + fee - r.rider * (1 + rider_cost_pct / 100) - r.pack - refund_cost) * scale
        fixed = store if part == "Night" else 0.0
        orders = r.orders * scale
        out.append({"day_part": part, "orders": orders, "contribution": var - fixed, "cm_per_order": (var - fixed) / orders})
    return pd.DataFrame(out)


def refund_sensitivity(con, f: Filters) -> pd.DataFrame:
    rows = []
    for t, label in [("none", "Cost-sheet formula (refunds not deducted) — headline"),
                     ("margin", "Deduct 22% margin lost on refunded goods"),
                     ("full", "Deduct full refunded amount (cash loss)")]:
        s = scenario(con, f, refund_treatment=t).set_index("day_part")
        rows.append({"refund_treatment": label,
                     "night_cm_per_order": s.loc["Night", "cm_per_order"] if "Night" in s.index else float("nan"),
                     "day_cm_per_order": s.loc["Day", "cm_per_order"] if "Day" in s.index else float("nan")})
    return pd.DataFrame(rows)


__all__ = ["bridge", "hourly_economics", "city_hour_heatmap", "store_night_economics", "breakeven",
           "scenario", "refund_sensitivity", "duckdb"]


def recommendation_plan(con, exp: dict, consolidate: dict[str, int] | None = None) -> pd.DataFrame:
    """Quantify the recommended actions on the 8-week since-launch base (illustrative, assumptions explicit).

    1. End the blanket night fee waiver: treated users revert to control behaviour. Measured by the
       experiment as the ITT change in night variable contribution per user x treated users.
       (Fewer orders, but each one pays the ₹25 fee.)
    2. Consolidate night stores in low-density cities: same night demand served from fewer stores.
       Saves (closed stores x nights x ₹2,300). Assumes demand and rider cost per order are unchanged,
       which must be piloted (longer delivery radius; the night on-time is measured against 15 min).
    """
    consolidate = consolidate or {"Hyderabad": 2, "Gurugram": 2}
    base = kpis(con, Filters(day_parts=["Night"]))
    base_total = base["night_var_contrib"] - base["night_store_cost"]
    eco = exp["economics"]
    rows = [{"step": "Baseline: night contribution since launch (8 weeks)", "change": 0.0, "night_contribution": base_total}]
    waiver = -eco["night_var_cm_change_total"]
    running = base_total + waiver
    rows.append({"step": "End blanket free night delivery (restore ₹25 fee for the treated half)", "change": waiver,
                 "night_contribution": running})
    sn = con.execute("""select city, count(distinct store_id) stores, count(distinct night_date) nights, max(store_night_cost) cost
                        from store_nights_enriched group by city""").df().set_index("city")
    for city, keep in consolidate.items():
        s = sn.loc[city]
        saving = (s.stores - keep) * s.nights * s.cost
        running += saving
        rows.append({"step": f"Consolidate {city} night stores {int(s.stores)} → {keep} (demand retained)", "change": saving,
                     "night_contribution": running})
    df = pd.DataFrame(rows)
    df["per_baseline_night_order"] = df.night_contribution / base["night_orders"]
    return df
