"""Shared Streamlit UI: design tokens, cached data access, global filters, KPI cards, chart template."""
from __future__ import annotations

import io
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from src.config import OUTPUT_DIR, PROCESSED_DIR
from src.metrics import CITIES, GROUPS, HOUR_BANDS, Filters, connect_processed

# ---- design tokens (validated reference palette, light mode) -------------------------------
INK, INK2, MUTED = "#0F172A", "#475569", "#94A3B8"
SURFACE, BG, BORDER, GRID = "#FFFFFF", "#F6F7FB", "#E5E7EB", "#EEF0F4"
NIGHT, DAY = "#257de0", "#f47230"            # categorical slot 1, 2
FREE, CONTROL = "#00b894", "#8A94A6"         # slot 3, neutral baseline
NEG, NEU, POS = "#ec4647", "#efefef", "#257de0"  # diverging red <-> gray <-> blue
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
PART_COLORS = {"Night": NIGHT, "Day": DAY}
GROUP_COLORS = {"free_delivery": FREE, "control": CONTROL}
GROUP_LABEL = {"free_delivery": "Free delivery", "control": "Control"}

pio.templates["zippto"] = go.layout.Template(layout=dict(
    font=dict(family="Inter, -apple-system, Segoe UI, sans-serif", size=13, color=INK2),
    paper_bgcolor=SURFACE, plot_bgcolor=SURFACE, colorway=[NIGHT, DAY, FREE, "#f2a600", "#ee7fac", "#008a17"],
    margin=dict(l=8, r=24, t=78, b=8), title=dict(font=dict(size=15, color=INK), x=0, xanchor="left", y=0.98, yanchor="top"),
    xaxis=dict(gridcolor=GRID, zerolinecolor=BORDER, linecolor=BORDER, ticks="", title=dict(font=dict(size=12, color=MUTED))),
    yaxis=dict(gridcolor=GRID, zerolinecolor="#CBD5E1", linecolor=BORDER, ticks="", title=dict(font=dict(size=12, color=MUTED))),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=12), title=None),
    hoverlabel=dict(bgcolor=SURFACE, bordercolor=BORDER, font=dict(color=INK, size=12)),
    bargap=0.35, hovermode="closest",
))
pio.templates.default = "zippto"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stText {{ font-family: Inter, -apple-system, 'Segoe UI', sans-serif; }}
.stApp {{ background: {BG}; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1320px; }}
h1, h2, h3 {{ color: {INK}; letter-spacing: -0.015em; }}
h1 {{ font-weight: 700; font-size: 1.75rem !important; }}
section[data-testid="stSidebar"] {{ background: #0F172A; }}
section[data-testid="stSidebar"] * {{ color: #E2E8F0; }}
section[data-testid="stSidebar"] [data-baseweb="select"] * , section[data-testid="stSidebar"] input {{ color: {INK} !important; }}
section[data-testid="stSidebar"] [data-baseweb="tag"] span {{ color: #fff !important; }}
.kpi {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; padding: 14px 16px 12px; height: 100%;
        box-shadow: 0 1px 2px rgba(15,23,42,.04); }}
.kpi .lbl {{ font-size: .74rem; font-weight: 600; color: {INK2}; text-transform: uppercase; letter-spacing: .04em; }}
.kpi .val {{ font-size: 1.55rem; font-weight: 700; color: {INK}; margin-top: 4px; font-variant-numeric: tabular-nums; }}
.kpi .sub {{ font-size: .78rem; color: {INK2}; margin-top: 2px; }}
.kpi .dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align: 1px; }}
.kpi.neg .val {{ color: #B42318; }}
.banner {{ border-radius: 12px; padding: 16px 20px; margin: 4px 0 18px; border: 1px solid {BORDER}; background: {SURFACE};
           border-left: 5px solid #B42318; }}
.banner .t {{ font-weight: 700; color: {INK}; font-size: 1.05rem; }}
.banner .b {{ color: {INK2}; margin-top: 4px; font-size: .92rem; line-height: 1.45; }}
.scope {{ display:inline-block; font-size:.76rem; color:{INK2}; background:#EEF2FF; border:1px solid #E0E7FF; border-radius: 999px;
          padding: 3px 10px; margin-bottom: 10px; }}
.card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; padding: 16px 18px; margin-bottom: 12px; }}
.card h4 {{ margin: 0 0 6px; font-size: 1rem; color: {INK}; }}
.card p {{ margin: 3px 0; color: {INK2}; font-size: .9rem; line-height: 1.45; }}
.card .ev {{ font-size: .78rem; color: {MUTED}; }}
div[data-testid="stPlotlyChart"], div[data-testid="stDataFrame"] {{ background:{SURFACE}; border:1px solid {BORDER}; border-radius: 12px; padding: 6px; }}
</style>
"""


def setup(title: str, subtitle: str | None = None) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.caption(subtitle)


# ---- data ---------------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading cleaned model…")
def con():
    return connect_processed(PROCESSED_DIR)


@st.cache_resource(show_spinner="Running experiment statistics…")
def experiment_results():
    from src import experiment as E
    return E.run(con())


@st.cache_resource(show_spinner="Backtesting forecast models…")
def forecast_results():
    from src.forecasting import forecast
    return forecast(con())


@st.cache_data
def output_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(OUTPUT_DIR / name)


def q(sql: str, params: list | None = None) -> pd.DataFrame:
    return con().execute(sql, params or []).df()


# ---- filters ------------------------------------------------------------------------------
def sidebar_filters(enabled: bool = True) -> Filters:
    sb = st.sidebar
    sb.markdown("### Filters")
    if not enabled:
        sb.caption("This page uses the full randomised population; filters do not apply.")
        return Filters()
    stores = q("select store_id, city from dim_stores order by store_id")
    since = sb.toggle("Since launch only (28 Sep →)", value=st.session_state.get("f_since", True), key="f_since",
                      help="Off = all 16 weeks. Night orders exist only since launch.")
    cities = sb.multiselect("City", CITIES, key="f_city")
    store_opts = stores[stores.city.isin(cities)].store_id.tolist() if cities else stores.store_id.tolist()
    sel_stores = sb.multiselect("Store", store_opts, key="f_store")
    parts = sb.multiselect("Night / Day", ["Night", "Day"], key="f_part")
    bands = sb.multiselect("Hour band", HOUR_BANDS, key="f_band")
    groups = sb.multiselect("Experiment group", GROUPS, format_func=GROUP_LABEL.get, key="f_group")
    lo, hi = (date(2026, 9, 28) if since else date(2026, 8, 3)), date(2026, 11, 22)
    rng = sb.date_input("Date range", value=(lo, hi), min_value=date(2026, 8, 3), max_value=hi, key=f"f_dates_{since}")
    wk_lo = 9 if since else 1
    weeks = sb.multiselect("Week", list(range(wk_lo, 17)), key=f"f_weeks_{since}")
    d_from, d_to = (rng if isinstance(rng, tuple) and len(rng) == 2 else (lo, hi))
    if sb.button("Reset filters", use_container_width=True):
        for k in list(st.session_state):
            if k.startswith("f_"):
                del st.session_state[k]
        st.rerun()
    return Filters(cities=cities, date_from=d_from if d_from != lo else None, date_to=d_to if d_to != hi else None,
                   weeks=weeks, day_parts=parts, groups=groups, stores=sel_stores, hour_bands=bands, since_launch_only=since)


def scope(f: Filters, extra: str = "") -> None:
    st.markdown(f'<span class="scope">Scope: {f.describe()}{" · " + extra if extra else ""}</span>', unsafe_allow_html=True)


# ---- components -----------------------------------------------------------------------------
def inr(x: float, d: int = 0) -> str:
    if x is None or pd.isna(x):
        return "–"
    s = f"₹{abs(x):,.{d}f}"
    return f"−{s}" if x < 0 else s


def inr_compact(x: float) -> str:
    if x is None or pd.isna(x):
        return "–"
    a = abs(x)
    s = f"₹{a / 1e7:,.2f} Cr" if a >= 1e7 else f"₹{a / 1e5:,.2f} L" if a >= 1e5 else f"₹{a:,.0f}"
    return f"−{s}" if x < 0 else s


def pct(x: float, d: int = 1) -> str:
    return "–" if x is None or pd.isna(x) else f"{x * 100:.{d}f}%"


def kpi(label: str, value: str, sub: str = "", color: str | None = None, negative: bool = False) -> str:
    dot = f'<span class="dot" style="background:{color}"></span>' if color else ""
    return (f'<div class="kpi{" neg" if negative else ""}"><div class="lbl">{dot}{label}</div>'
            f'<div class="val">{value}</div><div class="sub">{sub}</div></div>')


def kpi_row(cards: list[str]) -> None:
    cols = st.columns(len(cards))
    for c, html in zip(cols, cards):
        c.markdown(html, unsafe_allow_html=True)
    st.write("")


def download(df: pd.DataFrame, name: str, label: str = "Download CSV") -> None:
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    st.download_button(label, buf.getvalue(), file_name=name, mime="text/csv", key=f"dl_{name}")


def empty_state(msg: str = "No orders match these filters. Widen the filters in the sidebar.") -> None:
    st.info(msg)


def pad_hbar(fig: go.Figure, values) -> go.Figure:
    """Give horizontal bars room for outside labels on both sides of zero."""
    lo, hi = min(0, min(values)), max(0, max(values))
    span = (hi - lo) or 1
    fig.update_xaxes(range=[lo - 0.22 * span if lo < 0 else 0, hi + 0.22 * span if hi > 0 else 0.05 * span])
    fig.update_yaxes(automargin=True, ticksuffix="  ")
    return fig


def chart(fig: go.Figure, height: int = 360) -> None:
    fig.update_layout(height=height)
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]})
