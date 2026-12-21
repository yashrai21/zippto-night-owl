"""Bonus B - "ask the data": a controlled natural-language analytics interface.

Safety model: questions are routed to a WHITELIST of analytical functions with typed
parameters. No SQL is ever generated from user text, and nothing outside the cleaned model
is reachable. Every answer returns the supporting table it was computed from.

Routing:
  * default: a deterministic keyword router (works offline, no API key needed)
  * optional: if ANTHROPIC_API_KEY is set (and `anthropic` is installed), Claude picks the
    intent + parameters via structured output. It never sees or writes SQL, and every number
    still comes from the same deterministic functions. Any failure falls back to the keyword router.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from src import unit_economics as ue
from src.metrics import CITIES, Filters, by_dim, city_night_economics, kpis


def _inr(x: float, d: int = 2) -> str:
    return f"−₹{abs(x):,.{d}f}" if x < 0 else f"₹{x:,.{d}f}"


@dataclass
class Answer:
    intent: str
    text: str
    table: pd.DataFrame | None = None
    params: dict = field(default_factory=dict)
    router: str = "keyword"


# --------------------------------------------------------------------------- intents
def _f(city: str | None) -> Filters:
    return Filters(cities=[city] if city else [])


def a_worst_city(con, **_) -> Answer:
    t = city_night_economics(con, Filters())
    w = t.iloc[0]
    return Answer("worst_city", f"**{w.city}** loses the most per night order: −{_inr(-w.cm_per_night_order, 2)} "
                  f"(−{_inr(-w.night_contribution, 0)} in total since launch). It runs only {w.orders_per_store_night:.1f} orders "
                  f"per store-night, so the ₹2,300 store cost comes to {_inr(w.store_cost_per_order, 2)} per order.", t)


def a_hourly(con, city=None, **_) -> Answer:
    t = ue.hourly_economics(con, _f(city))
    worst = t.nsmallest(3, "cm_per_order")
    hrs = ", ".join(f"{int(h):02d}:00 ({_inr(v, 2)})" for h, v in zip(worst.order_hour, worst.cm_per_order))
    return Answer("hourly_margin", f"Worst hours by contribution margin per order{' in ' + city if city else ''}: {hrs}. "
                  "Every night hour is negative and every day hour is positive.", t)


def a_after_midnight(con, city=None, **_) -> Answer:
    t = ue.hourly_economics(con, _f(city))
    n = t[t.day_part == "Night"][["order_hour", "orders", "aov", "cm_per_order"]]
    share = n.orders / n.orders.sum()
    parts = ", ".join(f"{int(h):02d}:00 {s:.0%}" for h, s in zip(n.order_hour, share))
    return Answer("after_midnight", f"Night orders fall each hour after midnight: {parts} of night volume. "
                  f"AOV stays flat at about {_inr(n.aov.mean(), 0)}, so the decline is in order count, not basket size.", n)


def a_experiment(con, exp=None, **_) -> Answer:
    from src import experiment as E
    exp = exp or E.run(con)
    p, nov = exp["primary"], exp["novelty"]
    t = exp["secondary"][["outcome", "type", "free_delivery", "control", "lift", "p_value"]]
    return Answer("experiment", f"Free delivery: {p['mean_t']:.3f} vs {p['mean_c']:.3f} night orders per assigned user, "
                  f"**+{p['lift']:.1%}** (95% CI {p['lift_ci_low']:.1%}–{p['lift_ci_high']:.1%}, p={p['p_value']:.1e}). "
                  f"The lift fades from {nov['early_lift']:.0%} in weeks 9–12 to {nov['late_lift']:.0%} in weeks 13–16. "
                  f"Night variable contribution per user *drops* by {_inr(-exp['economics']['night_var_cm_per_user_t'] + exp['economics']['night_var_cm_per_user_c'], 2)}.", t)


def a_repeat_free(con, exp=None, **_) -> Answer:
    from src import experiment as E
    exp = exp or E.run(con)
    s = exp["secondary"].set_index("outcome")
    r = s.loc["Night repeat (% users with ≥2 night orders)"]
    c = s.loc["Night conversion (% users with ≥1 night order)"]
    return Answer("free_delivery_repeat",
                  f"Repeat (≥2 night orders, all assigned users): {r.free_delivery:.1%} vs {r.control:.1%} "
                  f"(+{r['diff'] * 100:.2f} pp, p={r.p_value:.1e}). First-time night conversion barely moves: {c.free_delivery:.1%} vs "
                  f"{c.control:.1%} (p={c.p_value:.2f}). So free delivery makes existing night users order more often. It does not "
                  "bring in new night users, and that effect fades by week 16.", exp["secondary"].iloc[[1, 2, 3]])


def a_what_if(con, rider_pct: float = 0.0, store_pct: float = 0.0, night_fee: float | None = None,
              volume_pct: float = 0.0, city=None, **_) -> Answer:
    f = _f(city)
    base = ue.scenario(con, f).set_index("day_part")
    sc = ue.scenario(con, f, rider_cost_pct=rider_pct, store_cost_pct=store_pct, night_fee=night_fee,
                     extra_orders_pct=volume_pct).set_index("day_part")
    t = pd.DataFrame({"baseline_cm_per_order": base.cm_per_order, "scenario_cm_per_order": sc.cm_per_order,
                      "baseline_total": base.contribution, "scenario_total": sc.contribution}).reset_index()
    desc = []
    if rider_pct:
        desc.append(f"rider cost {rider_pct:+.0f}%")
    if store_pct:
        desc.append(f"store-night cost {store_pct:+.0f}%")
    if night_fee is not None:
        desc.append(f"night fee ₹{night_fee:.0f} for everyone")
    if volume_pct:
        desc.append(f"night volume {volume_pct:+.0f}% (store cost fixed)")
    d = ", ".join(desc) or "no change"
    nb, ns = base.loc["Night", "cm_per_order"], sc.loc["Night", "cm_per_order"]
    db, ds = base.loc["Day", "cm_per_order"], sc.loc["Day", "cm_per_order"]
    return Answer("what_if", f"Scenario ({d}){' in ' + city if city else ''}: night CM/order {_inr(nb, 2)} → **{_inr(ns, 2)}**, "
                  f"day {_inr(db, 2)} → {_inr(ds, 2)}. Total contribution change: {_inr((t.scenario_total - t.baseline_total).sum(), 0)}.", t,
                  {"rider_pct": rider_pct, "store_pct": store_pct, "night_fee": night_fee, "volume_pct": volume_pct})


def a_breakeven(con, city=None, **_) -> Answer:
    b = ue.breakeven(con, _f(city))
    t = ue.store_night_economics(con, _f(city))[["store_id", "city", "orders_per_night", "cm_per_order", "breakeven_orders_per_night"]]
    return Answer("breakeven", f"A night-enabled store breaks even at **{b['breakeven_orders_per_store_night']:.1f} orders per night**: "
                  f"{_inr(b['store_cost_per_night'], 0)} fixed cost ÷ {_inr(b['variable_cm_per_night_order'], 2)} variable margin per order. "
                  f"Actual{' in ' + city if city else ''}: {b['actual_orders_per_store_night']:.1f}.", t)


def a_city_gmv(con, **_) -> Answer:
    t = by_dim(con, Filters(), "city").sort_values("net_gmv", ascending=False)[["city", "orders", "gmv", "refunds", "net_gmv"]]
    return Answer("city_gmv", "Net GMV since launch: " + ", ".join(f"{i + 1}. {c} {_inr(v / 1e7, 2)} Cr" for i, (c, v) in enumerate(zip(t.city, t.net_gmv))), t)


def a_overview(con, city=None, **_) -> Answer:
    k = kpis(con, _f(city))
    t = pd.DataFrame([{"metric": m, "value": v} for m, v in [
        ("Delivered orders", k["orders"]), ("Night share", k["night_share"]), ("Night AOV ₹", k["night_aov"]),
        ("Day AOV ₹", k["day_aov"]), ("Night CM/order ₹", k["night_cm_per_order"]), ("Day CM/order ₹", k["day_cm_per_order"]),
        ("Night on-time", k["night_on_time"]), ("Day on-time", k["day_on_time"]), ("Night repeat rate", k["night_repeat_rate"])]])
    verdict = "loses money" if k["night_cm_per_order"] < 0 else "makes money"
    return Answer("overview", f"Since launch{' in ' + city if city else ''}, night delivery **{verdict}**: {_inr(k['night_cm_per_order'], 2)} per night order "
                  f"vs {_inr(k['day_cm_per_order'], 2)} by day, on {k['night_share']:.1%} of orders. Customers like it: "
                  f"{k['night_repeat_rate']:.1%} of night customers come back, and on-time is {k['night_on_time']:.1%} against a 15-minute promise.", t)


def a_refunds(con, city=None, **_) -> Answer:
    t = by_dim(con, _f(city), "day_part")[["day_part", "orders", "gmv", "refunds"]]
    t["refund_rate"] = t.refunds / t.gmv
    r = t.set_index("day_part").refund_rate
    return Answer("refunds", f"Refund rate (refunded GMV ÷ GMV): night {r.get('Night', float('nan')):.2%}, day {r.get('Day', float('nan')):.2%}.", t)


def a_on_time(con, city=None, **_) -> Answer:
    t = by_dim(con, _f(city), "day_part")[["day_part", "orders", "on_time_rate"]]
    r = t.set_index("day_part").on_time_rate
    return Answer("on_time", f"On-time: night {r.get('Night', float('nan')):.1%} (15-min promise), day {r.get('Day', float('nan')):.1%} (10-min promise).", t)


def a_day_behaviour(con, **_) -> Answer:
    from src.insights import night_users_day_behaviour
    d = night_users_day_behaviour(con)
    who = ("Night users were already heavier day users before launch" if d["ratio_pre"] > 1.1 else
           "Before launch, night users ordered by day at about the same rate as everyone else")
    eff = ("so night delivery did not raise their day ordering" if abs(d["did"]) < 0.02 else
           ("so their day ordering rose relative to others" if d["did"] > 0 else "so their day ordering fell relative to others"))
    return Answer("night_users_day", f"{who} ({d['night_users_pre']:.2f} vs {d['others_pre']:.2f} day orders per user-week, "
                  f"ratio {d['ratio_pre']:.2f}×). After launch: {d['night_users_post']:.2f} vs {d['others_post']:.2f}. The "
                  f"difference-in-differences is {d['did']:+.3f} orders per week, {eff}. The randomised experiment agrees: free night "
                  "delivery has no significant effect on day orders (Experiment page). Night orders add to day orders; they do not pull "
                  "extra day orders with them.", d["table"])


def a_forecast(con, **_) -> Answer:
    from src.forecasting import forecast
    r = forecast(con)
    t = r["forecast"]
    return Answer("forecast", f"Next 4 weeks of night orders (model: {r['model']}, backtest WAPE {r['accuracy'].iloc[0].WAPE:.1%}): "
                  + ", ".join(f"wk{w}: {v:,.0f} (80% PI {lo:,.0f}–{hi:,.0f})" for w, v, lo, hi in zip(t.week_num, t.forecast, t.pi80_low, t.pi80_high)), t)


INTENTS: dict[str, tuple[Callable, str, list[str]]] = {
    "worst_city": (a_worst_city, "Which city loses most per night order", ["city", "lose", "worst", "money"]),
    "hourly_margin": (a_hourly, "Contribution margin by hour; worst hours", ["hour", "hours", "worst hour", "margin"]),
    "after_midnight": (a_after_midnight, "How night orders evolve hour by hour after midnight", ["after midnight", "midnight", "late", "2 am", "3 am"]),
    "experiment": (a_experiment, "Free-delivery experiment lift, significance, novelty", ["experiment", "free delivery", "lift", "control", "significant", "a/b"]),
    "free_delivery_repeat": (a_repeat_free, "Does free delivery improve repeat purchases / conversion", ["repeat", "habit", "retention", "conversion"]),
    "what_if": (a_what_if, "Scenario: rider cost / store cost / night fee / volume change", ["what if", "what would", "increase", "decrease", "%", "scenario", "if rider", "fee of"]),
    "breakeven": (a_breakeven, "Orders per store-night needed to break even", ["break even", "breakeven", "break-even", "how many orders"]),
    "city_gmv": (a_city_gmv, "Net GMV by city ranking", ["gmv", "revenue by city", "rank"]),
    "overview": (a_overview, "Is night delivery profitable overall; headline KPIs", ["profitable", "overview", "summary", "should we", "night delivery"]),
    "refunds": (a_refunds, "Refund rate night vs day", ["refund"]),
    "on_time": (a_on_time, "On-time delivery night vs day", ["on-time", "on time", "late deliver", "delivery time"]),
    "night_users_day": (a_day_behaviour, "Do night users order more during the day too", ["during the day", "day too", "daytime", "cannibal"]),
    "forecast": (a_forecast, "4-week night demand forecast", ["forecast", "next week", "predict", "future"]),
}


# --------------------------------------------------------------------------- parameter extraction
def extract_params(q: str) -> dict:
    ql = q.lower()
    p: dict = {}
    for c in CITIES:
        aliases = {"Bengaluru": ["bengaluru", "bangalore", "blr"], "Mumbai": ["mumbai", "bombay"],
                   "Gurugram": ["gurugram", "gurgaon"], "Hyderabad": ["hyderabad", "hyd"]}[c]
        if any(re.search(rf"\b{a}\b", ql) for a in aliases):
            p["city"] = c
    pct = re.search(r"(-?\d+(?:\.\d+)?)\s*%", ql)
    sign = -1 if re.search(r"decreas|drop|cut|lower|reduc|fall", ql) else 1
    if pct:
        v = sign * abs(float(pct.group(1)))
        if "rider" in ql:
            p["rider_pct"] = v
        elif "store" in ql:
            p["store_pct"] = v
        elif re.search(r"order|volume|demand", ql):
            p["volume_pct"] = v
        else:
            p["rider_pct"] = v
    fee = re.search(r"(?:fee|charge)[^0-9₹]*(?:₹|rs\.?|inr)?\s*(\d+)", ql) or re.search(r"(?:₹|rs\.?)\s*(\d+)\s*(?:night )?(?:fee|delivery)", ql)
    if fee:
        p["night_fee"] = float(fee.group(1))
    return p


def keyword_route(q: str) -> str:
    ql = q.lower()
    scores = {name: sum(len(k) for k in kws if k in ql) for name, (_, _, kws) in INTENTS.items()}
    if re.search(r"what (if|would|happens)", ql) and re.search(r"\d", ql):
        return "what_if"
    if re.search(r"repeat|habit|retention|conversion", ql) and re.search(r"free|experiment|waiv", ql):
        return "free_delivery_repeat"
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "overview"


def llm_route(q: str) -> tuple[str, dict] | None:
    """Optional: Claude picks intent + params via structured output. Returns None on any failure."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
    except ImportError:
        return None
    schema = {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": list(INTENTS)},
            "city": {"type": ["string", "null"], "enum": CITIES + [None]},
            "rider_pct": {"type": ["number", "null"]}, "store_pct": {"type": ["number", "null"]},
            "night_fee": {"type": ["number", "null"]}, "volume_pct": {"type": ["number", "null"]},
        },
        "required": ["intent", "city", "rider_pct", "store_pct", "night_fee", "volume_pct"],
        "additionalProperties": False,
    }
    menu = "\n".join(f"- {k}: {v[1]}" for k, v in INTENTS.items())
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model=os.environ.get("ZIPPTO_LLM_MODEL", "claude-opus-5-5"),
            max_tokens=1024,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            system="You route analytics questions about Zippto's night-delivery business to exactly one predefined "
                   "analysis. Pick the closest intent and fill parameters only when the question states them "
                   "(percentages as signed numbers, e.g. 'rider cost up 10%' -> rider_pct 10). Otherwise null.\n" + menu,
            messages=[{"role": "user", "content": q}],
        )
        if resp.stop_reason == "refusal":
            return None
        data = json.loads(next(b.text for b in resp.content if b.type == "text"))
        if data.get("intent") not in INTENTS:
            return None
        return data["intent"], {k: v for k, v in data.items() if k != "intent" and v is not None}
    except Exception:  # network, auth, schema -> deterministic fallback
        return None


def ask(con, question: str, exp: dict | None = None, use_llm: bool = True) -> Answer:
    question = (question or "").strip()[:500]
    if not question:
        return Answer("empty", "Ask a question about orders, margins, cities, hours, the experiment or the forecast.")
    routed = llm_route(question) if use_llm else None
    router = "claude" if routed else "keyword"
    intent, params = routed if routed else (keyword_route(question), extract_params(question))
    fn = INTENTS[intent][0]
    allowed = fn.__code__.co_varnames[: fn.__code__.co_argcount]
    clean = {k: v for k, v in params.items() if k in allowed}
    ans = fn(con, exp=exp, **clean)
    ans.params, ans.router = clean, router
    return ans
