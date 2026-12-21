"""Experiment maths: ITT denominator, lift, inference helpers."""
import numpy as np
import pytest
from scipy import stats

from src import experiment as E
from src.sqlutil import answer_sql


def test_q12_itt_denominator_includes_non_orderers(synth):
    d = synth.execute(answer_sql(12).read_text()).df().set_index("experiment_group")
    assert d.loc["free_delivery", "assigned_users"] == 2 and d.loc["control", "assigned_users"] == 2
    assert d.loc["free_delivery", "night_orders_per_assigned_user"] == 1.5     # C1: 2, C2: 1
    assert d.loc["control", "night_orders_per_assigned_user"] == 0.5           # C3: 0, C4: 1
    assert d.loc["free_delivery", "lift_vs_control_pct"] == pytest.approx(200.0)


def test_welch_matches_scipy():
    rng = np.random.default_rng(0)
    a, b = rng.poisson(0.8, 3000), rng.poisson(0.7, 2900)
    r = E.welch(a, b)
    t, p = stats.ttest_ind(a, b, equal_var=False)
    assert r["t_stat"] == pytest.approx(t) and r["p_value"] == pytest.approx(p)
    assert r["lift"] == pytest.approx(a.mean() / b.mean() - 1)


def test_bootstrap_is_seeded_and_brackets_estimate():
    rng = np.random.default_rng(1)
    a, b = rng.poisson(0.8, 5000), rng.poisson(0.7, 5000)
    r1, r2 = E.bootstrap_lift(a, b, 500, 42), E.bootstrap_lift(a, b, 500, 42)
    assert r1 == r2
    assert r1["lift_ci_low"] < a.mean() / b.mean() - 1 < r1["lift_ci_high"]


def test_permutation_null_is_not_significant():
    rng = np.random.default_rng(2)
    a, b = rng.poisson(0.7, 2000), rng.poisson(0.7, 2000)
    assert E.permutation_p(a, b, 300, 3) > 0.01


def test_real_experiment_reconciles(real):
    u = E.user_frame(real)
    assert len(u) == real.execute("select count(*) from raw_experiment_assignment").fetchone()[0]
    q12 = real.execute(answer_sql(12).read_text()).df().set_index("experiment_group")
    assert u.groupby("experiment_group").night_orders.sum().to_dict() == {
        g: int(q12.loc[g, "night_orders"]) for g in ["control", "free_delivery"]}
    p = E.primary_effect(u, n_boot=300)
    assert p["lift"] * 100 == pytest.approx(q12.loc["free_delivery", "lift_vs_control_pct"], abs=0.01)
    assert p["lift_ci_low"] < p["lift"] < p["lift_ci_high"]
    assert not E.srm_check(u)["srm_detected"]
