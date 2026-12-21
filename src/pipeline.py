"""End-to-end, reproducible build:

    python -m src.pipeline

raw files -> cleaned model (+23 validation checks) -> 12 answers (from sql/answers/*.sql)
-> unit economics, experiment, forecast -> outputs/*.csv -> reports/*.md + reports/cfo_memo.pdf
"""
from __future__ import annotations

import json

import duckdb
import pandas as pd

from src import config, experiment as E, forecasting as F, unit_economics as UE
from src.cleaning import build_model, export
from src.insights import generate, night_users_day_behaviour
from src.metrics import Filters, by_dim, city_night_economics, kpis
from src.sqlutil import answer_sql
from src.validation import run_all_checks

log = config.get_logger(__name__)
OUT = config.OUTPUT_DIR


def run_answer(con, q: int) -> pd.DataFrame:
    return con.execute(answer_sql(q).read_text()).df()


def inr(x: float, d: int = 2) -> str:
    return f"−₹{abs(x):,.{d}f}" if x < 0 else f"₹{x:,.{d}f}"


def answer_table(con) -> tuple[pd.DataFrame, dict[int, pd.DataFrame]]:
    r = {q: run_answer(con, q) for q in range(1, 13)}
    from src.cleaning import cleaning_audit
    from src.sqlutil import query
    aud = cleaning_audit(con).set_index("step").rows_changed.abs().to_list()
    cross = int(query(con, "01_profiling.sql", "duplicate_groups").removed_cross_system.sum())
    a2 = r[2]
    a4, a5, a6, a9 = (r[i].set_index("day_part") for i in (4, 5, 6, 9))
    a7, a8, a10, a11 = r[7], r[8].iloc[0], r[10].iloc[0], r[11].iloc[0]
    a12 = r[12].set_index("experiment_group")
    rows = [
        (1, "Delivered orders after cleaning (all 16 weeks)", f"{r[1].delivered_orders[0]:,}",
         f"{con.execute('select count(*) from raw_orders').fetchone()[0]:,} raw rows − {aud[1]:,} duplicates − {aud[2]:,} test orders − "
         f"{aud[3]:,} refund rows − {aud[4]:,} cancelled = {r[1].delivered_orders[0]:,} delivered orders.",
         "Status DELIVERED; one row per order_id; is_test excluded; refunds held separately."),
        (2, "Net GMV by city since launch, ranked",
         "; ".join(f"{int(x['rank'])}. {x.city} {inr(x.net_gmv)}" for _, x in a2.iterrows()),
         f"Total net GMV {inr(a2.net_gmv.sum())}. Bengaluru and Mumbai are {(a2.net_gmv.iloc[:2].sum() / a2.net_gmv.sum()):.0%} of it.",
         "Refunds attributed to the parent order's city and date (not the refund timestamp)."),
        (3, "Share of orders since launch that are night orders", f"{r[3].night_share_pct[0]:.2f}%",
         f"{r[3].night_orders[0]:,} of {r[3].all_orders_since_launch[0]:,} delivered orders since launch were placed 00:00–04:00 IST.",
         "Night = hour of IST timestamp in [0,4). UTC rows converted before classifying."),
        (4, "AOV (GMV) night vs day since launch",
         f"Night {inr(a4.loc['Night', 'aov_gmv'])}; Day {inr(a4.loc['Day', 'aov_gmv'])}",
         f"Night baskets are {1 - a4.loc['Night', 'aov_gmv'] / a4.loc['Day', 'aov_gmv']:.1%} smaller. "
         f"Net of refunds: {inr(a4.loc['Night', 'aov_net_of_refunds'])} vs {inr(a4.loc['Day', 'aov_net_of_refunds'])}.",
         "AOV = mean gross GMV per delivered order (before discount and refunds)."),
        (5, "On-time % night vs day since launch",
         f"Night {a5.loc['Night', 'on_time_pct']:.2f}%; Day {a5.loc['Day', 'on_time_pct']:.2f}%",
         f"Night promises 15 min (avg delivered {a5.loc['Night', 'avg_delivered_minutes']:.1f}); day promises 10 min "
         f"(avg {a5.loc['Day', 'avg_delivered_minutes']:.1f}). The looser night promise explains the higher night score.",
         "On-time = delivered_minutes ≤ promised_minutes."),
        (6, "Contribution margin per order night vs day since launch",
         f"Night {inr(a6.loc['Night', 'cm_per_order'])}; Day {inr(a6.loc['Day', 'cm_per_order'])}",
         f"Night total {inr(a6.loc['Night', 'contribution_total'], 0)} incl. {a6.loc['Night', 'store_nights']:,} store-nights × ₹2,300 "
         f"({a6.loc['Night', 'zero_order_store_nights']} with zero orders). With refunds deducted in full: night "
         f"{inr(a6.loc['Night', 'cm_per_order_after_refunds'])}, day {inr(a6.loc['Day', 'cm_per_order_after_refunds'])}.",
         "CM = 22%×(GMV−discount) + fee − rider(hour) − ₹7 − night store cost (full calendar of night-enabled store-nights)."),
        (7, "City with most negative CM per night order",
         f"{a7.city[0]} ({inr(a7.cm_per_night_order[0])})",
         "Ranking: " + "; ".join(f"{c} {inr(v)}" for c, v in zip(a7.city, a7.cm_per_night_order)) +
         f". {a7.city[0]} has {a7.orders_per_store_night[0]:.1f} orders per store-night vs {a7.orders_per_store_night.iloc[-1]:.1f} in {a7.city.iloc[-1]}.",
         "Store cost per city = its night-enabled store-nights × ₹2,300."),
        (8, "Night repeat rate", f"{a8.night_repeat_rate_pct:.2f}%",
         f"{int(a8.two_plus_night_orders):,} of {int(a8.night_customers):,} night customers placed ≥2 night orders "
         f"({int(a8.one_night_order):,} placed exactly one).",
         "Customers with ≥1 delivered night order since launch."),
        (9, "Refund rate night vs day since launch",
         f"Night {a9.loc['Night', 'refund_rate_pct']:.2f}%; Day {a9.loc['Day', 'refund_rate_pct']:.2f}%",
         f"Night refunds run at {a9.loc['Night', 'refund_rate_pct'] / a9.loc['Day', 'refund_rate_pct']:.1f}× the day rate "
         f"({inr(a9.loc['Night', 'refunded_gmv'], 0)} on {inr(a9.loc['Night', 'gmv'], 0)}).",
         "Refund (−GMV of '<id>-R' row, deduplicated) takes the night/day class of its parent order."),
        (10, "Duplicate order rows removed", f"{int(a10.duplicate_rows_removed):,}",
         f"{int(a10.duplicated_order_ids):,} order_ids appeared twice: {int(a10.removed_delivered_real):,} delivered, "
         f"{int(a10.removed_refund_rows)} refund, {int(a10.removed_cancelled_real)} cancelled and {int(a10.removed_test_rows)} test rows. "
         f"{cross:,} pairs were the same order exported by both systems (UTC and IST copies).",
         "Duplicate = repeated order_id. Every group was checked to be identical after normalisation."),
        (11, "Raw rows with timestamps stamped in UTC", f"{int(a11.utc_rows):,}",
         f"All are legacy_pos rows ('…T…Z' format). The other {int(a11.naive_ist_rows):,} app rows are naive IST. "
         "Counted on the raw file, so it includes duplicates, test orders and refunds.",
         "UTC = raw string matches YYYY-MM-DDTHH:MM:SSZ."),
        (12, "Night orders per assigned user: free delivery vs control, % lift",
         f"Free delivery {a12.loc['free_delivery', 'night_orders_per_assigned_user']:.4f}; Control "
         f"{a12.loc['control', 'night_orders_per_assigned_user']:.4f}; Lift +{a12.loc['free_delivery', 'lift_vs_control_pct']:.2f}%",
         f"{int(a12.loc['free_delivery', 'night_orders']):,} / {int(a12.loc['free_delivery', 'assigned_users']):,} vs "
         f"{int(a12.loc['control', 'night_orders']):,} / {int(a12.loc['control', 'assigned_users']):,}. "
         "Statistically significant, but the lift fades over the weeks and it reduces contribution (see experiment report).",
         "ITT: denominator = every assigned user, including those who never ordered."),
    ]
    df = pd.DataFrame(rows, columns=["q", "question", "answer", "interpretation", "assumptions"])
    df["query"] = [answer_sql(q).relative_to(config.ROOT).as_posix() for q in df.q]
    return df, r


def run() -> dict:
    con = duckdb.connect()
    build_model(con)
    checks = run_all_checks(con, raise_on_fail=True)
    export(con)
    OUT.mkdir(exist_ok=True)
    checks.to_csv(OUT / "validation_checks.csv", index=False)

    at, raw = answer_table(con)
    at.to_csv(OUT / "answer_table.csv", index=False)
    for q, df in raw.items():
        df.to_csv(OUT / f"answer_q{q:02d}_detail.csv", index=False)

    f = Filters()
    city = by_dim(con, f, "city").merge(city_night_economics(con, f), on="city", how="left", suffixes=("", "_night"))
    city.to_csv(OUT / "city_performance.csv", index=False)
    ue_rows = pd.concat([UE.bridge(con, f, "Night").assign(day_part="Night"), UE.bridge(con, f, "Day").assign(day_part="Day")])
    ue_rows.to_csv(OUT / "unit_economics.csv", index=False)
    UE.hourly_economics(con, f).to_csv(OUT / "unit_economics_by_hour.csv", index=False)
    UE.store_night_economics(con, f).to_csv(OUT / "store_night_economics.csv", index=False)
    UE.refund_sensitivity(con, f).to_csv(OUT / "refund_sensitivity.csv", index=False)

    exp = E.run(con)
    p = exp["primary"]
    summary = {
        "srm": exp["srm"], "primary": {k: v for k, v in p.items() if k not in ("bootstrap", "cuped", "ancova")},
        "bootstrap": p["bootstrap"], "cuped": p["cuped"], "ancova": p["ancova"], "novelty": exp["novelty"],
        "economics": exp["economics"],
    }
    (OUT / "experiment_summary.json").write_text(json.dumps(summary, indent=2, default=float))
    exp["secondary"].to_csv(OUT / "experiment_results.csv", index=False)
    exp["balance"].to_csv(OUT / "experiment_balance.csv", index=False)
    exp["weekly"].to_csv(OUT / "experiment_weekly.csv", index=False)
    exp["by_city"].to_csv(OUT / "experiment_by_city.csv", index=False)

    fc = F.forecast(con)
    fc["forecast"].to_csv(OUT / "forecast_night_orders.csv", index=False)
    fc["accuracy"].to_csv(OUT / "forecast_accuracy.csv", index=False)
    fc["backtest"].to_csv(OUT / "forecast_backtest.csv", index=False)

    ins = generate(con, f, exp)
    pd.DataFrame(ins).to_csv(OUT / "insights.csv", index=False)
    day = night_users_day_behaviour(con)

    ctx = {"con": con, "answers": at, "raw": raw, "exp": exp, "fc": fc, "kpis": kpis(con, f),
           "breakeven": UE.breakeven(con, f), "insights": ins, "day": day, "checks": checks,
           "refund_sens": UE.refund_sensitivity(con, f), "plan": UE.recommendation_plan(con, exp), "store": UE.store_night_economics(con, f)}
    from src import reporting
    reporting.write_all(ctx)
    log.info("Pipeline complete: %d answers, %d checks", len(at), len(checks))
    return ctx


if __name__ == "__main__":
    run()
