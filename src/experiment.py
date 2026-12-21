"""Free-delivery night experiment: randomisation checks, ITT effect, inference, novelty, economics.

Design facts (from the data):
  * 42,000 customers assigned on 2026-09-28 (launch day): free_delivery (night fee ₹0) vs control (night fee ₹25).
  * Day delivery fee is ₹15 for both groups, so treatment only changes the NIGHT fee.
  * Primary outcome (pre-registered by the brief, Q12): night orders per assigned user since launch (ITT).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats

from src.config import N_BOOTSTRAP, RANDOM_SEED

T, C = "free_delivery", "control"


# --------------------------------------------------------------------------- data
def user_frame(con) -> pd.DataFrame:
    """One row per ASSIGNED user (zeros kept): pre-period covariates + post-launch outcomes."""
    return con.execute("""
        select c.customer_id, c.experiment_group, c.city, c.signup_date,
               date_diff('day', c.signup_date, date '2026-09-28') as tenure_days_at_launch,
               coalesce(sum(case when not o.is_since_launch then 1 end), 0)                     as pre_orders,
               coalesce(sum(case when not o.is_since_launch then o.gmv end), 0)                 as pre_gmv,
               coalesce(sum(case when o.is_since_launch and o.is_night then 1 end), 0)          as night_orders,
               coalesce(sum(case when o.is_since_launch and o.is_night then o.gmv end), 0)      as night_gmv,
               coalesce(sum(case when o.is_since_launch and o.is_night
                                 then o.net_revenue - o.rider_cost - o.packaging_cost end), 0)  as night_var_cm,
               coalesce(sum(case when o.is_since_launch and o.is_night then o.delivery_fee end), 0) as night_fees,
               coalesce(sum(case when o.is_since_launch and not o.is_night then 1 end), 0)      as day_orders_post,
               coalesce(sum(case when o.is_since_launch and not o.is_night
                                 then o.net_revenue - o.rider_cost - o.packaging_cost end), 0)  as day_var_cm,
               coalesce(sum(case when o.is_since_launch and o.is_night and o.is_on_time then 1 end), 0) as night_on_time
        from dim_customers c left join fct_orders o using (customer_id)
        group by all
    """).df()


def weekly_user_counts(con) -> pd.DataFrame:
    return con.execute("""
        select c.experiment_group, w.week_num, count(*) as assigned_users,
               sum(coalesce(k.n, 0)) as night_orders, avg(coalesce(k.n, 0)) as night_orders_per_user,
               var_samp(coalesce(k.n, 0)) as var_per_user
        from dim_customers c
        cross join (select distinct week_num from fct_orders where is_since_launch) w
        left join (select customer_id, week_num, count(*) n from fct_orders
                   where is_since_launch and is_night group by all) k
               on k.customer_id = c.customer_id and k.week_num = w.week_num
        group by all order by week_num, experiment_group
    """).df()


# --------------------------------------------------------------------------- stats helpers
def welch(y_t: np.ndarray, y_c: np.ndarray, alpha: float = 0.05) -> dict:
    """Difference in means with Welch t-test and CI; relative lift CI by the delta method."""
    mt, mc = y_t.mean(), y_c.mean()
    vt, vc = y_t.var(ddof=1) / len(y_t), y_c.var(ddof=1) / len(y_c)
    se = np.sqrt(vt + vc)
    df = (vt + vc) ** 2 / (vt ** 2 / (len(y_t) - 1) + vc ** 2 / (len(y_c) - 1))
    tcrit = stats.t.ppf(1 - alpha / 2, df)
    t_stat = (mt - mc) / se
    p = 2 * stats.t.sf(abs(t_stat), df)
    lift = mt / mc - 1 if mc else np.nan
    # delta method for ratio mt/mc
    se_ratio = np.sqrt(vt / mc ** 2 + mt ** 2 * vc / mc ** 4) if mc else np.nan
    z = stats.norm.ppf(1 - alpha / 2)
    return {"mean_t": mt, "mean_c": mc, "diff": mt - mc, "diff_ci_low": mt - mc - tcrit * se,
            "diff_ci_high": mt - mc + tcrit * se, "se": se, "t_stat": t_stat, "df": df, "p_value": p,
            "lift": lift, "lift_ci_low": lift - z * se_ratio, "lift_ci_high": lift + z * se_ratio,
            "n_t": len(y_t), "n_c": len(y_c)}


def bootstrap_lift(y_t: np.ndarray, y_c: np.ndarray, n_boot: int = N_BOOTSTRAP, seed: int = RANDOM_SEED) -> dict:
    """Percentile bootstrap of the relative lift (users resampled within group).
    Exact & fast for integer outcomes: resample the value histogram with a multinomial draw."""
    rng = np.random.default_rng(seed)

    def boot_means(y):
        vals, cnt = np.unique(y, return_counts=True)
        draws = rng.multinomial(len(y), cnt / cnt.sum(), size=n_boot)
        return draws @ vals / len(y)

    bt, bc = boot_means(y_t), boot_means(y_c)
    lifts, diffs = bt / bc - 1, bt - bc
    return {"lift_ci_low": float(np.percentile(lifts, 2.5)), "lift_ci_high": float(np.percentile(lifts, 97.5)),
            "diff_ci_low": float(np.percentile(diffs, 2.5)), "diff_ci_high": float(np.percentile(diffs, 97.5)),
            "n_boot": n_boot, "seed": seed}


def permutation_p(y_t: np.ndarray, y_c: np.ndarray, n_perm: int = N_BOOTSTRAP, seed: int = RANDOM_SEED) -> float:
    """Two-sided permutation p-value for the difference in means (re-randomising labels)."""
    rng = np.random.default_rng(seed)
    y = np.concatenate([y_t, y_c]).astype(float)
    nt = len(y_t)
    obs = y_t.mean() - y_c.mean()
    total = y.sum()
    hits = 0
    for _ in range(n_perm):
        idx = rng.permutation(len(y))[:nt]
        st = y[idx].sum()
        d = st / nt - (total - st) / (len(y) - nt)
        hits += abs(d) >= abs(obs) - 1e-12
    return (hits + 1) / (n_perm + 1)


def smd(a: np.ndarray, b: np.ndarray) -> float:
    """Standardised mean difference (balance diagnostic; |SMD| < 0.1 is conventionally balanced)."""
    s = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float((a.mean() - b.mean()) / s) if s else 0.0


# --------------------------------------------------------------------------- analyses
def srm_check(u: pd.DataFrame) -> dict:
    n_t, n_c = (u.experiment_group == T).sum(), (u.experiment_group == C).sum()
    chi2, p = stats.chisquare([n_t, n_c])
    return {"n_free_delivery": int(n_t), "n_control": int(n_c), "share_free_delivery": n_t / (n_t + n_c),
            "chi2": chi2, "p_value": p, "srm_detected": bool(p < 0.001)}


def balance_table(u: pd.DataFrame) -> pd.DataFrame:
    t, c = u[u.experiment_group == T], u[u.experiment_group == C]
    rows = []
    for col, label in [("pre_orders", "Orders per user, weeks 1-8 (pre-launch)"),
                       ("pre_gmv", "GMV per user, weeks 1-8 (₹)"),
                       ("tenure_days_at_launch", "Tenure at launch (days since signup)")]:
        _, p = stats.ttest_ind(t[col], c[col], equal_var=False)
        rows.append({"covariate": label, "free_delivery": t[col].mean(), "control": c[col].mean(),
                     "smd": smd(t[col].to_numpy(float), c[col].to_numpy(float)), "p_value": p})
    pa, pc = (t.pre_orders > 0).mean(), (c.pre_orders > 0).mean()
    _, p = stats.chi2_contingency(pd.crosstab(u.experiment_group, u.pre_orders > 0))[:2]
    rows.append({"covariate": "Share active pre-launch", "free_delivery": pa, "control": pc,
                 "smd": smd((t.pre_orders > 0).to_numpy(float), (c.pre_orders > 0).to_numpy(float)), "p_value": p})
    ct = pd.crosstab(u.city, u.experiment_group)
    chi2, p, *_ = stats.chi2_contingency(ct)
    for city in ct.index:
        rows.append({"covariate": f"Share in {city}", "free_delivery": ct.loc[city, T] / ct[T].sum(),
                     "control": ct.loc[city, C] / ct[C].sum(),
                     "smd": smd((t.city == city).to_numpy(float), (c.city == city).to_numpy(float)),
                     "p_value": p})
    return pd.DataFrame(rows)


def primary_effect(u: pd.DataFrame, seed: int = RANDOM_SEED, n_boot: int = N_BOOTSTRAP) -> dict:
    yt = u.loc[u.experiment_group == T, "night_orders"].to_numpy()
    yc = u.loc[u.experiment_group == C, "night_orders"].to_numpy()
    res = welch(yt, yc)
    res["totals_t"], res["totals_c"] = int(yt.sum()), int(yc.sum())
    res["bootstrap"] = bootstrap_lift(yt, yc, n_boot, seed)
    res["permutation_p"] = permutation_p(yt, yc, n_boot, seed)
    res["mann_whitney_p"] = float(stats.mannwhitneyu(yt, yc, alternative="two-sided").pvalue)
    # Count model: negative binomial GLM (overdispersed counts) -> rate ratio
    d = u.assign(treat=(u.experiment_group == T).astype(int))
    alpha = max(1e-6, (d.night_orders.var() - d.night_orders.mean()) / d.night_orders.mean() ** 2)
    nb = smf.glm("night_orders ~ treat", data=d, family=sm.families.NegativeBinomial(alpha=alpha)).fit()
    rr_ci = np.exp(nb.conf_int().loc["treat"].to_numpy())
    res["nb_rate_ratio"], res["nb_rr_ci"], res["nb_p"], res["nb_alpha"] = float(np.exp(nb.params["treat"])), rr_ci.tolist(), float(nb.pvalues["treat"]), alpha
    # CUPED variance reduction with the pre-launch order count as covariate
    theta = np.cov(d.night_orders, d.pre_orders)[0, 1] / d.pre_orders.var()
    d["y_cuped"] = d.night_orders - theta * (d.pre_orders - d.pre_orders.mean())
    cu = welch(d.loc[d.treat == 1, "y_cuped"].to_numpy(), d.loc[d.treat == 0, "y_cuped"].to_numpy())
    res["cuped"] = {"theta": theta, "diff": cu["diff"], "diff_ci_low": cu["diff_ci_low"], "diff_ci_high": cu["diff_ci_high"],
                    "p_value": cu["p_value"], "variance_reduction": 1 - cu["se"] ** 2 / res["se"] ** 2}
    # Regression adjustment (ANCOVA, HC1 robust SE): guards against the small chance imbalances
    # in tenure / pre-launch activity seen in the balance table.
    d["pre_active"] = (d.pre_orders > 0).astype(int)
    # city dummies built explicitly (patsy's C() would resolve to this module's C = "control")
    city_d = pd.get_dummies(d.city, prefix="city", drop_first=True, dtype=float)
    X = sm.add_constant(pd.concat([d[["treat", "pre_orders", "pre_active", "tenure_days_at_launch"]].astype(float), city_d], axis=1))
    ols = sm.OLS(d.night_orders.astype(float), X).fit(cov_type="HC1")
    ci = ols.conf_int().loc["treat"].tolist()
    res["ancova"] = {"diff": float(ols.params["treat"]), "diff_ci_low": ci[0], "diff_ci_high": ci[1],
                     "p_value": float(ols.pvalues["treat"]), "lift": float(ols.params["treat"] / res["mean_c"])}
    return res


def secondary_outcomes(u: pd.DataFrame) -> pd.DataFrame:
    """Each row: outcome, type (randomised ITT vs conditional/descriptive), group values, diff, CI, p."""
    t, c = u[u.experiment_group == T], u[u.experiment_group == C]
    rows = []

    def add(name, kind, yt, yc, note=""):
        r = welch(np.asarray(yt, float), np.asarray(yc, float))
        rows.append({"outcome": name, "type": kind, "free_delivery": r["mean_t"], "control": r["mean_c"],
                     "diff": r["diff"], "diff_ci_low": r["diff_ci_low"], "diff_ci_high": r["diff_ci_high"],
                     "lift": r["lift"], "p_value": r["p_value"], "note": note})

    add("Night orders per assigned user (PRIMARY)", "ITT, randomised", t.night_orders, c.night_orders)
    add("Night conversion (% users with ≥1 night order)", "ITT, randomised", t.night_orders > 0, c.night_orders > 0)
    add("Night repeat (% users with ≥2 night orders)", "ITT, randomised", t.night_orders >= 2, c.night_orders >= 2)
    tn, cn = t[t.night_orders > 0], c[c.night_orders > 0]
    add("Night orders per night customer (frequency)", "Conditional on ordering – descriptive", tn.night_orders, cn.night_orders,
        "Conditions on a post-treatment outcome; not a clean causal comparison")
    add("Night AOV per night customer (₹)", "Conditional on ordering – descriptive", tn.night_gmv / tn.night_orders,
        cn.night_gmv / cn.night_orders, "Customer-level average basket")
    add("Night GMV per assigned user (₹)", "ITT, randomised", t.night_gmv, c.night_gmv)
    add("Night delivery fee collected per assigned user (₹)", "ITT, randomised", t.night_fees, c.night_fees)
    add("Night variable contribution per assigned user (₹)", "ITT, randomised", t.night_var_cm, c.night_var_cm,
        "Net revenue − rider − packaging; store-night cost is fixed and identical for both groups")
    add("Day orders per assigned user (spill-over / cannibalisation)", "ITT, randomised", t.day_orders_post, c.day_orders_post)
    add("Total variable contribution per assigned user, night + day (₹)", "ITT, randomised",
        t.night_var_cm + t.day_var_cm, c.night_var_cm + c.day_var_cm)
    return pd.DataFrame(rows)


def weekly_effect(con, u: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """Per-week ITT lift with CI, plus a novelty test (does the lift shrink over weeks?)."""
    w = weekly_user_counts(con)
    rows = []
    for wk, g in w.groupby("week_num"):
        gt, gc = g[g.experiment_group == T].iloc[0], g[g.experiment_group == C].iloc[0]
        se = np.sqrt(gt.var_per_user / gt.assigned_users + gc.var_per_user / gc.assigned_users)
        diff = gt.night_orders_per_user - gc.night_orders_per_user
        rows.append({"week_num": int(wk), "rate_free_delivery": gt.night_orders_per_user,
                     "rate_control": gc.night_orders_per_user, "diff": diff,
                     "diff_ci_low": diff - 1.96 * se, "diff_ci_high": diff + 1.96 * se,
                     "lift": gt.night_orders_per_user / gc.night_orders_per_user - 1,
                     "lift_ci_low": (diff - 1.96 * se) / gc.night_orders_per_user,
                     "lift_ci_high": (diff + 1.96 * se) / gc.night_orders_per_user, "se_diff": se})
    wk = pd.DataFrame(rows)
    # Novelty test 1: weighted regression of the weekly absolute effect on week index
    X = sm.add_constant(wk.week_num - wk.week_num.min())
    fit = sm.WLS(wk["diff"], X, weights=1 / wk.se_diff ** 2).fit()
    # Novelty test 2: user-level difference-in-differences, first 4 vs last 4 launch weeks
    per_user = con.execute("""
        select c.customer_id, c.experiment_group,
               count(o.order_id) filter (where o.week_num between 9 and 12)  as early,
               count(o.order_id) filter (where o.week_num between 13 and 16) as late
        from dim_customers c left join fct_orders o
          on o.customer_id = c.customer_id and o.is_since_launch and o.is_night
        group by all""").df()
    dt = (per_user.late - per_user.early)[per_user.experiment_group == T].to_numpy(float)
    dc = (per_user.late - per_user.early)[per_user.experiment_group == C].to_numpy(float)
    did = welch(dt, dc)
    early = welch(per_user.early[per_user.experiment_group == T].to_numpy(float), per_user.early[per_user.experiment_group == C].to_numpy(float))
    late = welch(per_user.late[per_user.experiment_group == T].to_numpy(float), per_user.late[per_user.experiment_group == C].to_numpy(float))
    novelty = {"slope_per_week": float(fit.params.iloc[1]), "slope_p": float(fit.pvalues.iloc[1]),
               "slope_ci": fit.conf_int().iloc[1].tolist(),
               "early_lift": early["lift"], "early_lift_ci": [early["lift_ci_low"], early["lift_ci_high"]],
               "late_lift": late["lift"], "late_lift_ci": [late["lift_ci_low"], late["lift_ci_high"]],
               "did_effect_change": did["diff"], "did_ci": [did["diff_ci_low"], did["diff_ci_high"]], "did_p": did["p_value"]}
    return wk, novelty


def heterogeneity_by_city(u: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for city, g in u.groupby("city"):
        r = welch(g.loc[g.experiment_group == T, "night_orders"].to_numpy(float),
                  g.loc[g.experiment_group == C, "night_orders"].to_numpy(float))
        rows.append({"city": city, "users": len(g), "rate_free_delivery": r["mean_t"], "rate_control": r["mean_c"],
                     "lift": r["lift"], "lift_ci_low": r["lift_ci_low"], "lift_ci_high": r["lift_ci_high"], "p_value": r["p_value"]})
    return pd.DataFrame(rows)


def interference_check(con) -> pd.DataFrame:
    """Shared riders/stores could let treatment volume slow control deliveries (SUTVA).
    Compare night on-time and delivery minutes by group, and by store-night load."""
    return con.execute("""
        select experiment_group, count(*) night_orders, avg(case when is_on_time then 1.0 else 0 end) on_time_rate,
               avg(delivered_minutes) avg_minutes
        from fct_orders where is_since_launch and is_night group by 1 order by 1 desc""").df()


def economics(u: pd.DataFrame, prim: dict) -> dict:
    """Is free delivery profitable growth? Incremental orders vs fee revenue given away."""
    t, c = u[u.experiment_group == T], u[u.experiment_group == C]
    n_t = len(t)
    inc_orders = prim["diff"] * n_t
    fee_forgone = (c.night_fees.sum() / c.night_orders.sum()) * t.night_orders.sum()  # control fee level x treated orders
    var_cm_t, var_cm_c = t.night_var_cm.mean(), c.night_var_cm.mean()
    tot_t = (t.night_var_cm + t.day_var_cm).mean()
    tot_c = (c.night_var_cm + c.day_var_cm).mean()
    return {"incremental_night_orders": inc_orders,
            "treated_night_orders": int(t.night_orders.sum()),
            "share_of_treated_orders_incremental": inc_orders / t.night_orders.sum(),
            "control_night_fee_per_order": c.night_fees.sum() / c.night_orders.sum(),
            "fee_revenue_forgone": fee_forgone,
            "fee_forgone_per_incremental_order": fee_forgone / inc_orders if inc_orders > 0 else np.nan,
            "night_var_cm_per_user_t": var_cm_t, "night_var_cm_per_user_c": var_cm_c,
            "night_var_cm_change_total": (var_cm_t - var_cm_c) * n_t,
            "total_var_cm_per_user_t": tot_t, "total_var_cm_per_user_c": tot_c,
            "total_var_cm_change_total": (tot_t - tot_c) * n_t}


def run(con) -> dict:
    u = user_frame(con)
    prim = primary_effect(u)
    wk, nov = weekly_effect(con, u)
    return {"users": u, "srm": srm_check(u), "balance": balance_table(u), "primary": prim,
            "secondary": secondary_outcomes(u), "weekly": wk, "novelty": nov,
            "by_city": heterogeneity_by_city(u), "interference": interference_check(con),
            "economics": economics(u, prim)}
