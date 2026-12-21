"""Filterable metric layer shared by the pipeline, the dashboard and the ask-the-data chat.

All numbers are computed in DuckDB over the cleaned model (fct_orders, store_nights_enriched,
dim_customers). Filters are bound as parameters (never string-formatted user input).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import duckdb
import pandas as pd

from src.config import PROCESSED_DIR

HOUR_BANDS = ["00-04 Night", "06-12 Morning", "12-17 Afternoon", "17-22 Evening", "22-24 Late"]
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
GROUPS = ["free_delivery", "control"]
MODEL_TABLES = ["fct_orders", "fct_refunds", "store_nights_enriched", "dim_customers", "dim_stores",
                "cost_params", "cost_rider_by_hour"]


def connect_processed(processed_dir=PROCESSED_DIR) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with the cleaned parquet files loaded as tables (used by the app)."""
    con = duckdb.connect()
    for t in MODEL_TABLES:
        path = processed_dir / f"{t}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"{path} missing - run `python -m src.pipeline` first")
        con.execute(f"create table {t} as select * from read_parquet('{path.as_posix()}')")
    return con


@dataclass
class Filters:
    cities: list[str] = field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None
    weeks: list[int] = field(default_factory=list)
    day_parts: list[str] = field(default_factory=list)       # 'Night' / 'Day'
    groups: list[str] = field(default_factory=list)          # experiment groups
    stores: list[str] = field(default_factory=list)
    hour_bands: list[str] = field(default_factory=list)
    since_launch_only: bool = True

    # ---- order-level predicate -------------------------------------------------
    def order_where(self, alias: str = "") -> tuple[str, list]:
        a = f"{alias}." if alias else ""
        clauses, params = ["1=1"], []
        if self.since_launch_only:
            clauses.append(f"{a}is_since_launch")
        for col, vals in [("city", self.cities), ("week_num", self.weeks), ("day_part", self.day_parts),
                          ("experiment_group", self.groups), ("store_id", self.stores), ("hour_band", self.hour_bands)]:
            if vals:
                clauses.append(f"{a}{col} in ({','.join('?' * len(vals))})")
                params.extend(vals)
        if self.date_from:
            clauses.append(f"{a}order_date >= ?")
            params.append(self.date_from)
        if self.date_to:
            clauses.append(f"{a}order_date <= ?")
            params.append(self.date_to)
        return " and ".join(clauses), params

    # ---- store-night calendar predicate ------------------------------------------
    def includes_night(self) -> bool:
        return (not self.day_parts or "Night" in self.day_parts) and \
               (not self.hour_bands or "00-04 Night" in self.hour_bands)

    def store_night_where(self) -> tuple[str, list]:
        clauses, params = ["1=1"], []
        if not self.includes_night():
            clauses.append("1=0")
        for col, vals in [("city", self.cities), ("store_id", self.stores)]:
            if vals:
                clauses.append(f"{col} in ({','.join('?' * len(vals))})")
                params.extend(vals)
        if self.weeks:
            clauses.append(f"(cast(floor(date_diff('day', date '2026-08-03', night_date) / 7) as integer) + 1) in ({','.join('?' * len(self.weeks))})")
            params.extend(self.weeks)
        if self.date_from:
            clauses.append("night_date >= ?")
            params.append(self.date_from)
        if self.date_to:
            clauses.append("night_date <= ?")
            params.append(self.date_to)
        return " and ".join(clauses), params

    def describe(self) -> str:
        parts = ["Since launch (28 Sep 2026 →)" if self.since_launch_only else "All 16 weeks"]
        for label, vals in [("City", self.cities), ("Part", self.day_parts), ("Group", self.groups),
                            ("Store", self.stores), ("Band", self.hour_bands), ("Week", self.weeks)]:
            if vals:
                parts.append(f"{label}: {', '.join(map(str, vals))}")
        if self.date_from or self.date_to:
            parts.append(f"Dates: {self.date_from or '…'} → {self.date_to or '…'}")
        return " · ".join(parts)


def store_cost_total(con, f: Filters) -> float:
    """Night store cost for the filter. Uses the full store-night calendar (incl. zero-order
    nights). When an experiment-group filter is active the fixed cost is shared across groups,
    so we fall back to the per-order allocation of the filtered orders."""
    if f.groups:
        w, p = f.order_where()
        return float(con.execute(f"select coalesce(sum(store_night_cost_alloc),0) from fct_orders where {w}", p).fetchone()[0])
    w, p = f.store_night_where()
    return float(con.execute(f"select coalesce(sum(store_night_cost),0) from store_nights_enriched where {w}", p).fetchone()[0])


def kpis(con, f: Filters) -> dict:
    w, p = f.order_where()
    r = con.execute(f"""
        select count(*) orders, sum(gmv) gmv, sum(refund_amount) refunds, sum(discount) discount,
               sum(delivery_fee) delivery_fee, sum(merch_margin) merch_margin, sum(net_revenue) net_revenue,
               sum(rider_cost) rider_cost, sum(packaging_cost) packaging_cost,
               avg(case when is_on_time then 1.0 else 0 end) on_time,
               count(*) filter (where is_night) night_orders,
               avg(gmv) filter (where is_night) night_aov, avg(gmv) filter (where not is_night) day_aov,
               avg(case when is_on_time then 1.0 else 0 end) filter (where is_night) night_on_time,
               avg(case when is_on_time then 1.0 else 0 end) filter (where not is_night) day_on_time,
               count(distinct customer_id) customers,
               sum(net_revenue - rider_cost - packaging_cost) filter (where is_night) night_var_contrib,
               sum(net_revenue - rider_cost - packaging_cost) filter (where not is_night) day_var_contrib
        from fct_orders where {w}""", p).df().iloc[0].to_dict()
    r = {k: (0 if pd.isna(v) else v) for k, v in r.items()}
    store = store_cost_total(con, f)
    r["night_store_cost"] = store
    r["net_gmv"] = r["gmv"] - r["refunds"]
    r["contribution"] = r["net_revenue"] - r["rider_cost"] - r["packaging_cost"] - store
    r["cm_per_order"] = r["contribution"] / r["orders"] if r["orders"] else float("nan")
    day_orders = r["orders"] - r["night_orders"]
    r["night_cm_per_order"] = (r["night_var_contrib"] - store) / r["night_orders"] if r["night_orders"] else float("nan")
    r["day_cm_per_order"] = r["day_var_contrib"] / day_orders if day_orders else float("nan")
    r["night_share"] = r["night_orders"] / r["orders"] if r["orders"] else float("nan")
    r["aov"] = r["gmv"] / r["orders"] if r["orders"] else float("nan")
    rr = con.execute(f"""
        select avg(case when n >= 2 then 1.0 else 0 end), count(*)
        from (select customer_id, count(*) n from fct_orders where {w} and is_night group by 1)""", p).fetchone()
    r["night_repeat_rate"] = rr[0] if rr[0] is not None else float("nan")
    r["night_customers"] = rr[1]
    return r


def by_dim(con, f: Filters, dim: str) -> pd.DataFrame:
    """Orders, GMV, net GMV, AOV, on-time and variable contribution by one dimension."""
    allowed = {"city", "day_part", "hour_band", "week_num", "week_start", "store_id", "experiment_group",
               "order_hour", "order_date"}
    if dim not in allowed:
        raise ValueError(f"dimension {dim!r} not allowed")
    w, p = f.order_where()
    return con.execute(f"""
        select {dim}, count(*) orders, sum(gmv) gmv, sum(refund_amount) refunds, sum(gmv) - sum(refund_amount) net_gmv,
               avg(gmv) aov, avg(case when is_on_time then 1.0 else 0 end) on_time_rate,
               count(*) filter (where is_night) night_orders,
               sum(net_revenue) net_revenue, sum(rider_cost) rider_cost, sum(packaging_cost) packaging_cost,
               sum(store_night_cost_alloc) store_cost_alloc,
               sum(contribution_margin) contribution, avg(contribution_margin) cm_per_order,
               count(distinct customer_id) customers
        from fct_orders where {w} group by {dim} order by {dim}""", p).df()


def city_night_economics(con, f: Filters) -> pd.DataFrame:
    """Night CM per order by city with the full store-night calendar cost (Q7 logic, filterable)."""
    w, p = f.order_where("o")
    sw, sp = f.store_night_where()
    return con.execute(f"""
        with ord as (select city, count(*) night_orders, sum(net_revenue) net_revenue, sum(rider_cost) rider_cost,
                            sum(packaging_cost) packaging_cost, sum(store_night_cost_alloc) alloc
                     from fct_orders o where {w} and o.is_night group by city),
             st as (select city, sum(store_night_cost) store_cost, count(*) store_nights
                    from store_nights_enriched where {sw} group by city)
        select o.city, o.night_orders, st.store_nights, o.night_orders / st.store_nights orders_per_store_night,
               o.net_revenue / o.night_orders net_rev_per_order, o.rider_cost / o.night_orders rider_per_order,
               o.packaging_cost / o.night_orders packaging_per_order,
               {'o.alloc' if f.groups else 'st.store_cost'} / o.night_orders store_cost_per_order,
               (o.net_revenue - o.rider_cost - o.packaging_cost - {'o.alloc' if f.groups else 'st.store_cost'}) / o.night_orders cm_per_night_order,
               o.net_revenue - o.rider_cost - o.packaging_cost - {'o.alloc' if f.groups else 'st.store_cost'} night_contribution
        from ord o join st using (city) order by cm_per_night_order""", p + sp).df()


def weekly(con, f: Filters) -> pd.DataFrame:
    """Weekly trend by day part. Ignores since_launch_only so the pre-launch baseline is visible."""
    g = Filters(**{**f.__dict__, "since_launch_only": False})
    w, p = g.order_where()
    return con.execute(f"""
        select week_num, week_start, day_part, count(*) orders, sum(gmv) gmv, sum(gmv)-sum(refund_amount) net_gmv,
               avg(gmv) aov, avg(contribution_margin) cm_per_order_alloc,
               avg(case when is_on_time then 1.0 else 0 end) on_time_rate
        from fct_orders where {w} group by all order by week_num, day_part""", p).df()


def filtered_orders(con, f: Filters, columns: str = "*", limit: int | None = None) -> pd.DataFrame:
    w, p = f.order_where()
    lim = f" limit {int(limit)}" if limit else ""
    return con.execute(f"select {columns} from fct_orders where {w}{lim}", p).df()
