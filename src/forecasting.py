"""Bonus A - 4-week night-demand forecast with rolling-origin validation.

Only 8 weeks of night history exist (weeks 9-16), so every model is deliberately simple
and the prediction intervals are wide. Models compared:
  naive          last week's value
  ma3            mean of the last 3 weeks
  linear_trend   OLS on week index
  holt_damped    Holt's linear exponential smoothing with damped trend
  drift          random walk with drift (last value + mean weekly change)
(A daily model with day-of-week dummies + trend was tried; summed to weeks it gave forecasts
identical to linear_trend on these complete, balanced weeks, so it was dropped as redundant.)
Validation: rolling origin, training on >= 4 weeks, forecasting 1-4 weeks ahead; MAE and WAPE.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.tsa.holtwinters import ExponentialSmoothing

MIN_TRAIN_WEEKS = 4
HORIZON = 4


def weekly_series(con, city: str | None = None) -> pd.DataFrame:
    w = "and city = ?" if city else ""
    return con.execute(f"""select week_num, min(week_start) week_start, count(*) night_orders
                           from fct_orders where is_since_launch and is_night {w}
                           group by week_num order by week_num""", [city] if city else []).df()


def daily_series(con, city: str | None = None) -> pd.DataFrame:
    w = "and city = ?" if city else ""
    return con.execute(f"""select order_date, week_num, count(*) night_orders
                           from fct_orders where is_since_launch and is_night {w}
                           group by all order by order_date""", [city] if city else []).df()


def _fc_naive(y, h, **_):
    return np.repeat(y[-1], h)


def _fc_ma3(y, h, **_):
    return np.repeat(np.mean(y[-3:]), h)


def _fc_linear(y, h, **_):
    x = np.arange(len(y))
    b = np.polyfit(x, y, 1)
    return np.polyval(b, np.arange(len(y), len(y) + h))


def _fc_holt(y, h, **_):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = ExponentialSmoothing(np.asarray(y, float), trend="add", damped_trend=True,
                                 initialization_method="estimated").fit()
    return m.forecast(h)


def _fc_drift(y, h, **_):
    """Random walk with drift: last value + average historical weekly change."""
    drift = (y[-1] - y[0]) / (len(y) - 1)
    return y[-1] + drift * np.arange(1, h + 1)


MODELS = {"naive": _fc_naive, "ma3": _fc_ma3, "linear_trend": _fc_linear,
          "holt_damped": _fc_holt, "drift": _fc_drift}


def backtest(weekly: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    y = weekly.night_orders.to_numpy(float)
    rows = []
    for name, fn in MODELS.items():
        for origin in range(MIN_TRAIN_WEEKS, len(y)):
            h = min(HORIZON, len(y) - origin)
            pred = fn(y[:origin], h, daily=daily, n_weeks=origin)
            for k in range(h):
                rows.append({"model": name, "origin_week": int(weekly.week_num.iloc[origin - 1]), "horizon": k + 1,
                             "target_week": int(weekly.week_num.iloc[origin + k]), "actual": y[origin + k],
                             "forecast": float(pred[k])})
    return pd.DataFrame(rows).assign(error=lambda d: d.forecast - d.actual)


def accuracy(bt: pd.DataFrame) -> pd.DataFrame:
    g = bt.groupby("model")
    out = pd.DataFrame({"MAE": g.error.apply(lambda e: e.abs().mean()),
                        "WAPE": g.apply(lambda d: d.error.abs().sum() / d.actual.sum(), include_groups=False),
                        "bias": g.error.mean(), "n_forecasts": g.size()})
    return out.sort_values("WAPE").reset_index()


def forecast(con, city: str | None = None, model: str | None = None) -> dict:
    weekly, daily = weekly_series(con, city), daily_series(con, city)
    bt = backtest(weekly, daily)
    acc = accuracy(bt)
    best = model or acc.iloc[0].model
    y = weekly.night_orders.to_numpy(float)
    pred = MODELS[best](y, HORIZON, daily=daily, n_weeks=len(y))
    # Empirical prediction intervals: backtest error spread of the chosen model per horizon,
    # with a floor so the shortest horizons never get an implausibly narrow band.
    err = bt[bt.model == best]
    sd_all = err.error.std(ddof=1)
    rows, prev_sd = [], 0.0
    last_start = pd.to_datetime(weekly.week_start.iloc[-1])
    for k in range(HORIZON):
        e = err[err.horizon == k + 1].error
        sd = max(e.std(ddof=1) if len(e) > 2 else sd_all, sd_all * np.sqrt((k + 1) / 2), prev_sd)
        prev_sd = sd  # uncertainty never shrinks with horizon
        rows.append({"week_num": int(weekly.week_num.iloc[-1]) + k + 1,
                     "week_start": (last_start + pd.Timedelta(weeks=k + 1)).date(),
                     "forecast": pred[k], "pi80_low": pred[k] - 1.2816 * sd, "pi80_high": pred[k] + 1.2816 * sd,
                     "pi95_low": pred[k] - 1.96 * sd, "pi95_high": pred[k] + 1.96 * sd})
    return {"history": weekly, "forecast": pd.DataFrame(rows), "accuracy": acc, "backtest": bt, "model": best}
