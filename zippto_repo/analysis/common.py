"""Shared loader: cleaned orders (from the SQL) joined to experiment group, rider cost and store cost."""
import duckdb
import pandas as pd

LAUNCH = pd.Timestamp("2026-09-28")

def load():
    con = duckdb.connect()
    con.execute(open("sql/01_clean.sql").read())
    df = con.execute("""
      SELECT o.*, c.rider_cost_per_order AS rider_cost, 7.0 AS packaging, e.experiment_group AS grp,
             CASE WHEN o.band='night' AND o.since_launch
                  THEN 2300.0 / count(*) OVER (PARTITION BY o.store_id, CAST(o.created_ist AS DATE), o.band)
                  ELSE 0 END AS store_cost
      FROM orders o
      JOIN read_csv('data/cost_rider_by_hour.csv') c ON c.hour = o.hr
      JOIN read_csv('data/experiment_assignment.csv') e USING (customer_id)
    """).df()
    df["var_margin"] = df.net_revenue - df.rider_cost - df.packaging
    df["margin"] = df.var_margin - df.store_cost
    df["day"] = df.created_ist.dt.normalize()
    df["week"] = (df.day - LAUNCH).dt.days // 7 + 1   # week 1 = first week after launch
    return df
