"""The 12 answers on synthetic data with hand-computed expectations, and the filter layer."""
import pytest

from src.metrics import Filters, by_dim, kpis
from src.sqlutil import answer_sql


def run(con, q):
    return con.execute(answer_sql(q).read_text()).df()


def test_q2_net_gmv_subtracts_refunds(synth):
    df = run(synth, 2)
    # since launch: O1,O2,O6,O8 (100 each) + O4 200 + O7 50 = 650 GMV; refund 50
    assert df.gmv.iloc[0] == 650 and df.refunds.iloc[0] == 50 and df.net_gmv.iloc[0] == 600


def test_q3_night_share(synth):
    assert run(synth, 3).night_share_pct.iloc[0] == pytest.approx(66.67, abs=0.01)   # 4 of 6


def test_q4_aov(synth):
    d = run(synth, 4).set_index("day_part")
    assert d.loc["Night", "aov_gmv"] == 100 and d.loc["Day", "aov_gmv"] == 125


def test_q5_on_time(synth):
    d = run(synth, 5).set_index("day_part")
    assert d.loc["Night", "on_time_orders"] == 3 and d.loc["Night", "late_orders"] == 1   # O2: 20 > 15


def test_q8_repeat_rate(synth):
    d = run(synth, 8).iloc[0]
    assert d.night_customers == 3 and d.two_plus_night_orders == 1


def test_q9_refund_rate_uses_parent_order_class(synth):
    d = run(synth, 9).set_index("day_part")
    assert d.loc["Day", "refunded_gmv"] == 50 and d.loc["Night", "refunded_gmv"] == 0   # refund at 10:00, parent at 04:00 (day)


def test_kpis_reconcile_with_sql_answers(real):
    k = kpis(real, Filters())
    q6 = run(real, 6).set_index("day_part")
    assert k["night_cm_per_order"] == pytest.approx(q6.loc["Night", "cm_per_order"], abs=0.005)
    assert k["day_cm_per_order"] == pytest.approx(q6.loc["Day", "cm_per_order"], abs=0.005)
    assert k["orders"] == run(real, 3).all_orders_since_launch.iloc[0]
    assert k["net_gmv"] == pytest.approx(run(real, 2).net_gmv.sum(), abs=1)


def test_city_breakdown_sums_to_total(real):
    f = Filters()
    c = by_dim(real, f, "city")
    k = kpis(real, f)
    assert c.orders.sum() == k["orders"] and c.gmv.sum() == pytest.approx(k["gmv"])


def test_night_plus_day_equals_total(real):
    k = kpis(real, Filters())
    n = kpis(real, Filters(day_parts=["Night"]))["orders"]
    d = kpis(real, Filters(day_parts=["Day"]))["orders"]
    assert n + d == k["orders"]


def test_filters_are_parameterised_not_injected(real):
    evil = Filters(cities=["Mumbai' or 1=1 --"])
    assert kpis(real, evil)["orders"] == 0


def test_invalid_dimension_rejected(real):
    with pytest.raises(ValueError):
        by_dim(real, Filters(), "city; drop table fct_orders")
