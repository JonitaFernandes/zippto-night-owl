"""Zippto Night Owl dashboard. Run: streamlit run dashboard/app.py"""
import re
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", layout="wide")
BANDS = {"Night (00-04)": range(0, 4), "Morning (04-12)": range(4, 12), "Afternoon (12-17)": range(12, 17),
         "Evening (17-22)": range(17, 22), "Late (22-24)": range(22, 24)}
GROUPS = {"Control": "control", "Free delivery": "free_delivery"}

@st.cache_data
def load():
    df = pd.read_parquet(Path(__file__).parent / "orders.parquet")
    for c in ["city", "store_id", "grp"]:
        df[c] = df[c].astype(str)
    df["hour_band"] = df.hr.map({h: k for k, v in BANDS.items() for h in v})
    return df

def metrics(x):
    n = len(x)
    if n == 0:
        return None
    per_customer = x.customer.value_counts()
    return {"Orders": n, "GMV": x.gmv.sum(), "Net GMV": x.gmv.sum() - x.refunded_gmv.sum(), "AOV": x.gmv.mean(),
            "Margin / order": x.margin.mean(), "Repeat rate %": 100 * (per_customer >= 2).mean(),
            "On-time %": 100 * x.on_time.mean()}

def table(x, by):
    return pd.DataFrame([{by: k, **metrics(g)} for k, g in x.groupby(by)])

df = load()
st.title("Zippto Night Owl: are late-night orders making money?")

with st.sidebar:
    st.header("Filters")
    period = st.radio("Period", ["Since launch (28 Sep)", "Before launch", "All 16 weeks"])
    cities = st.multiselect("City", sorted(df.city.unique()), placeholder="All cities")
    bands = st.multiselect("Hour band (IST)", list(BANDS), placeholder="All hours")
    weeks = st.multiselect("Week starting", sorted(df.week_start.dt.date.unique()), placeholder="All weeks")
    groups = st.multiselect("Experiment group", list(GROUPS), placeholder="Both groups")

x = df
if period.startswith("Since"):
    x = x[x.since_launch]
elif period == "Before launch":
    x = x[~x.since_launch]
if cities:
    x = x[x.city.isin(cities)]
if bands:
    x = x[x.hour_band.isin(bands)]
if weeks:
    x = x[x.week_start.dt.date.isin(weeks)]
if groups:
    x = x[x.grp.isin([GROUPS[g] for g in groups])]

m = metrics(x)
if m is None:
    st.info("No orders match these filters.")
    st.stop()

cols = st.columns(6)
for c, (label, value) in zip(cols, [
        ("Orders", f"{m['Orders']:,}"), ("GMV", f"₹{m['GMV']/1e7:,.2f} cr"), ("AOV", f"₹{m['AOV']:,.0f}"),
        ("Margin / order", f"₹{m['Margin / order']:,.2f}"), ("Repeat rate", f"{m['Repeat rate %']:.1f}%"),
        ("On-time", f"{m['On-time %']:.1f}%")]):
    c.metric(label, value)
st.caption("Margin = 22% of (GMV − discount) + delivery fee − rider − packaging − night store cost. "
           "Refunds are not deducted. Repeat rate = customers in this selection with 2+ orders.")

overview, drill, ask = st.tabs(["Trends", "Drill-down", "Ask the data"])

with overview:
    wk = x.groupby(["week_start", "hour_band"], as_index=False).agg(orders=("gmv", "size"), margin=("margin", "mean"))
    a, b = st.columns(2)
    a.plotly_chart(px.bar(wk, x="week_start", y="orders", color="hour_band", title="Orders by week",
                          category_orders={"hour_band": list(BANDS)}), width="stretch")
    b.plotly_chart(px.line(wk, x="week_start", y="margin", color="hour_band", title="Margin per order by week (₹)",
                           category_orders={"hour_band": list(BANDS)}, markers=True), width="stretch")
    by = table(x, "city")
    st.plotly_chart(px.bar(by, x="city", y="Margin / order", title="Margin per order by city (₹)"), width="stretch")

with drill:
    st.write("City → store → hour. Pick a city, then a store.")
    fmt = {"GMV": "{:,.0f}", "Net GMV": "{:,.0f}", "AOV": "{:,.0f}", "Margin / order": "{:,.2f}",
           "Repeat rate %": "{:.1f}", "On-time %": "{:.1f}", "Orders": "{:,}"}
    st.dataframe(table(x, "city").style.format(fmt), hide_index=True, width="stretch")
    city = st.selectbox("City to open", sorted(x.city.unique()))
    cx = x[x.city == city]
    st.dataframe(table(cx, "store_id").style.format(fmt), hide_index=True, width="stretch")
    store = st.selectbox("Store to open", sorted(cx.store_id.unique()))
    st.dataframe(table(cx[cx.store_id == store], "hr").style.format(fmt), hide_index=True, width="stretch")

with ask:
    st.write("Simple keyword search over the data (no AI model). Name a metric, and optionally a city, "
             "night or day, a group, and 'by city / week / hour / group'.")
    q = st.text_input("Question", "margin per order at night by city").lower()
    names = {"margin": "Margin / order", "aov": "AOV", "average order": "AOV", "net gmv": "Net GMV", "gmv": "GMV",
             "on-time": "On-time %", "on time": "On-time %", "repeat": "Repeat rate %", "orders": "Orders"}
    metric = next((v for k, v in names.items() if k in q), None)
    y = df if re.search(r"all (16 )?weeks", q) else df[~df.since_launch] if "before" in q else df[df.since_launch]
    named = [c for c in df.city.unique() if c.lower() in q]
    if named:
        y = y[y.city.isin(named)]
    if "night" in q:
        y = y[y.hr < 4]
    elif re.search(r"\bday\b", q):
        y = y[y.hr >= 4]
    if "free" in q:
        y = y[y.grp == "free_delivery"]
    elif "control" in q:
        y = y[y.grp == "control"]
    by = next((col for k, col in {"by city": "city", "by week": "week_start", "by hour": "hr",
                                  "by group": "grp", "by store": "store_id"}.items() if k in q), None)
    if metric is None:
        st.warning("Try: orders, GMV, net GMV, AOV, margin, repeat rate or on-time.")
    elif len(y) == 0:
        st.info("No orders match.")
    elif by:
        st.dataframe(table(y, by)[[by, metric]], hide_index=True)
    else:
        st.metric(metric, f"{metrics(y)[metric]:,.2f}")
