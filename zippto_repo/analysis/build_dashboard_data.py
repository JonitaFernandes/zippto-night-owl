"""Write the compact order file the dashboard reads. Usage: python analysis/build_dashboard_data.py"""
import sys
import pandas as pd
sys.path.insert(0, "analysis")
from common import load

df = load()
df["customer"] = pd.factorize(df.customer_id)[0].astype("int32")
df["on_time"] = (df.delivered_minutes <= df.promised_minutes)
df["week_start"] = df.day - pd.to_timedelta(df.day.dt.dayofweek, unit="D")
cols = ["week_start", "day", "hr", "city", "store_id", "grp", "customer", "gmv", "refunded_gmv",
        "net_revenue", "rider_cost", "packaging", "store_cost", "margin", "on_time", "since_launch"]
out = df[cols].copy()
for c in ["city", "store_id", "grp"]:
    out[c] = out[c].astype("category")
out.to_parquet("dashboard/orders.parquet", index=False, compression="zstd")
print(len(out))
