"""Unit economics, experiment readout and bonus analyses. Usage: python analysis/analysis.py"""
import json, sys
import numpy as np, pandas as pd
from scipy import stats
import statsmodels.formula.api as smf
sys.path.insert(0, "analysis")
from common import load, LAUNCH

df = load()
post, pre = df[df.since_launch], df[~df.since_launch]
R = {}

def show(name, table):
    print(f"\n=== {name}\n{table.to_string()}")
    table.to_csv(f"out/{name}.csv")

# ---------- Unit economics ----------
df["hour_band"] = pd.cut(df.hr, [-1, 3, 11, 16, 21, 23],
                         labels=["00-04 night", "04-12", "12-17", "17-22", "22-24"])
post = df[df.since_launch]
cols = ["gmv", "discount", "delivery_fee", "net_revenue", "rider_cost", "packaging", "store_cost", "margin", "refunded_gmv"]
for name, key in [("margin_by_band", "band"), ("margin_by_hour_band", "hour_band"), ("margin_by_city_band", ["city", "band"])]:
    g = post.groupby(key, observed=True)
    t = g[cols].mean().round(2); t.insert(0, "orders", g.size())
    show(name, t)
night = post[post.band == "night"]
store_nights = len(night[["store_id", "day"]].drop_duplicates())
R["store_nights"] = store_nights
R["orders_per_store_night"] = len(night) / store_nights
R["breakeven_orders_per_store_night"] = 2300 / night.var_margin.mean()
R["night_total_margin"] = night.margin.sum()
R["night_margin"] = night.margin.mean()
R["day_margin"] = post[post.band == "day"].margin.mean()
for b in ["night", "day"]:
    x = post[post.band == b]
    R[f"{b}_margin_after_refunds"] = (x.margin - x.refunded_gmv).mean()
    R[f"{b}_promise"] = x.promised_minutes.mean()
    R[f"{b}_delivery_min"] = x.delivered_minutes.mean()
g = night.groupby("grp")
show("night_margin_by_group", g[["delivery_fee", "gmv", "discount", "var_margin", "store_cost", "margin"]].mean().round(2))
w = night.groupby("week").agg(orders=("order_id", "size"), margin=("margin", "mean"))
show("night_by_week", w.round(2))

# ---------- Experiment ----------
users = pd.read_csv("data/experiment_assignment.csv").merge(pd.read_csv("data/customers.csv"), on="customer_id")
n_c, n_f = (users.experiment_group == "control").sum(), (users.experiment_group == "free_delivery").sum()
R["users_control"], R["users_free"] = int(n_c), int(n_f)
R["srm_p"] = stats.chisquare([n_c, n_f]).pvalue
R["city_balance_p"] = stats.chi2_contingency(pd.crosstab(users.city, users.experiment_group)).pvalue

def per_user(frame, value=None):
    g = frame.groupby("customer_id")
    s = g.size() if value is None else g[value].sum()
    return s.reindex(users.customer_id, fill_value=0).to_numpy(float)

is_f = (users.experiment_group == "free_delivery").to_numpy()

def compare(label, y):
    a, b = y[is_f], y[~is_f]
    diff = a.mean() - b.mean()
    se = np.sqrt(a.var(ddof=1)/len(a) + b.var(ddof=1)/len(b))
    return dict(metric=label, control=b.mean(), free=a.mean(), diff=diff, ci_low=diff-1.96*se,
                ci_high=diff+1.96*se, lift_pct=100*diff/b.mean() if b.mean() else np.nan,
                p=stats.ttest_ind(a, b, equal_var=False).pvalue)

def ratio(label, frame, value):
    """Per-order average by group, standard error clustered by customer (delta method)."""
    num, den = per_user(frame, value), per_user(frame)
    out = []
    for m in (~is_f, is_f):
        x, n = num[m], den[m]
        r = x.sum() / n.sum()
        out.append((r, np.var(x - r*n, ddof=1) / (len(x) * n.mean()**2)))
    (c, vc), (f, vf) = out
    diff, se = f - c, np.sqrt(vc + vf)
    return dict(metric=label, control=c, free=f, diff=diff, ci_low=diff-1.96*se, ci_high=diff+1.96*se,
                lift_pct=100*diff/abs(c), p=2*stats.norm.sf(abs(diff/se)))

pre_u = pd.DataFrame([compare("pre-launch orders per user", per_user(pre)),
                      compare("pre-launch GMV per user", per_user(pre, "gmv")),
                      compare("pre-launch margin per user", per_user(pre, "var_margin")),
                      ratio("pre-launch AOV", pre, "gmv")]).set_index("metric")
show("balance_check", pre_u.round(4))

night, day = post[post.band == "night"], post[post.band == "day"]
effects = pd.DataFrame([
    compare("night conversion (share of users with 1+ night order)", (per_user(night) > 0).astype(float)),
    compare("night orders per user", per_user(night)),
    ratio("night AOV", night, "gmv"),
    ratio("night margin per order (before store cost)", night, "var_margin"),
    compare("night margin per user (before store cost)", per_user(night, "var_margin")),
    compare("day orders per user", per_user(day)),
    compare("all orders per user", per_user(post)),
    compare("total margin per user (before store cost)", per_user(post, "var_margin")),
]).set_index("metric")
show("experiment_effects", effects.round(4))

# Novelty: weekly lift in night orders per user
rows = []
for wk in range(1, 9):
    r = compare(f"week {wk}", per_user(night[night.week == wk])); rows.append(r)
weekly = pd.DataFrame(rows).set_index("metric")
show("experiment_weekly", weekly.round(4))
panel = pd.DataFrame({"customer_id": np.repeat(users.customer_id.to_numpy(), 8),
                      "free": np.repeat(is_f.astype(int), 8), "week": np.tile(np.arange(1, 9), len(users))})
cnt = night.groupby(["customer_id", "week"]).size().rename("y").reset_index()
panel = panel.merge(cnt, how="left").fillna({"y": 0})
m = smf.ols("y ~ free * week", panel).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(panel.customer_id)[0]})
R["novelty_slope"], R["novelty_p"] = m.params["free:week"], m.pvalues["free:week"]
R["novelty_ci"] = list(m.conf_int().loc["free:week"])

# ---------- Bonus 1: do night users order more in the day? ----------
nu = set(night.customer_id)
d = df[df.band == "day"].assign(seg=lambda x: np.where(x.customer_id.isin(nu), "night user", "day only"),
                                period=lambda x: np.where(x.since_launch, "after", "before"))
sizes = users.customer_id.isin(nu).map({True: "night user", False: "day only"}).value_counts()
t = d.groupby(["seg", "period"]).size().unstack()[["before", "after"]]
t = t.div(sizes, axis=0) / 8   # day orders per user per week
t["change_pct"] = 100 * (t.after / t.before - 1)
show("bonus_day_orders", t.round(4))

# ---------- Bonus 2: 4-week night demand forecast ----------
# Forecast demand WITH the delivery fee: control-group orders scaled up to all users.
s = (night[night.grp == "control"].groupby("day").size() * (len(users) / n_c)).rename("orders").reset_index()
s["t"] = (s.day - LAUNCH).dt.days
s["dow"] = s.day.dt.day_name()
train, test = s.iloc[:-14], s.iloc[-14:]
forms = {"weekday only": "np.log(orders) ~ C(dow)", "weekday + trend": "np.log(orders) ~ C(dow) + t"}
mape = {k: float(np.mean(np.abs(np.exp(smf.ols(f, train).fit().predict(test)) / test.orders - 1)) * 100) for k, f in forms.items()}
best = min(mape, key=mape.get)
fit = smf.ols(forms[best], s).fit()
fut = pd.DataFrame({"day": pd.date_range(s.day.max() + pd.Timedelta(days=1), periods=28)})
fut["t"], fut["dow"] = (fut.day - LAUNCH).dt.days, fut.day.dt.day_name()
p = fit.get_prediction(fut).summary_frame(alpha=0.2)
fut["forecast"], fut["low80"], fut["high80"] = np.exp(p["mean"]).round(), np.exp(p["obs_ci_lower"]).round(), np.exp(p["obs_ci_upper"]).round()
show("forecast", fut[["day", "forecast", "low80", "high80"]].set_index("day"))
R["forecast_model"], R["forecast_mape"] = best, mape

# ---------- Scenario: everyone pays the fee (demand = control group, scaled to all users) ----------
stores = pd.read_csv("data/stores.csv")
scale = len(users) / n_c
ctl = night[night.grp == "control"]
rows = []
for city, x in ctl.groupby("city"):
    n_st = int(((stores.city == city) & stores.night_enabled).sum())
    orders, vm = len(x) * scale, x.var_margin.mean()
    cost = n_st * 56 * 2300
    rows.append(dict(city=city, night_stores=n_st, orders_per_store_night=orders/(n_st*56),
                     breakeven=2300/vm, margin_per_order=vm - cost/orders,
                     margin_8wk=orders*vm - cost,
                     max_stores_to_breakeven=int(orders*vm // (56*2300))))
sc = pd.DataFrame(rows).set_index("city")
show("scenario_fee_for_all", sc.round(2))
R["scenario_total_8wk"] = sc.margin_8wk.sum()
R["within_10_min"] = {b: float(100*(post[post.band == b].delivered_minutes <= 10).mean()) for b in ["night", "day"]}
json.dump(R, open("out/summary.json", "w"), indent=1, default=float)
print(json.dumps(R, indent=1, default=float))
