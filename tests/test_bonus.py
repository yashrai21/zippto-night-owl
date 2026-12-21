"""Forecast and ask-the-data."""
import numpy as np

from src import forecasting as F
from src.ask_data import ask, extract_params, keyword_route


def test_naive_and_drift_models():
    y = np.array([10.0, 12, 14])
    assert list(F._fc_naive(y, 2)) == [14, 14]
    assert list(F._fc_drift(y, 2)) == [16, 18]


def test_forecast_backtest_is_time_ordered(real):
    r = F.forecast(real)
    bt = r["backtest"]
    assert (bt.target_week > bt.origin_week).all()
    assert len(r["forecast"]) == 4 and (r["forecast"].pi95_low <= r["forecast"].forecast).all()


def test_param_extraction():
    assert extract_params("What if rider costs increased by 10%?") == {"rider_pct": 10.0}
    assert extract_params("cut store cost 20% in Gurgaon") == {"city": "Gurugram", "store_pct": -20.0}
    assert extract_params("what if the night fee is ₹15")["night_fee"] == 15.0


def test_routing():
    assert keyword_route("Which city loses the most money at night?") == "worst_city"
    assert keyword_route("Is free delivery improving repeat purchases?") == "free_delivery_repeat"
    assert keyword_route("What would happen if rider costs increased by 10%?") == "what_if"


def test_ask_answers_from_data_without_llm(real):
    a = ask(real, "Which city loses the most money at night?", use_llm=False)
    assert a.intent == "worst_city" and a.table is not None and "Hyderabad" in a.text
