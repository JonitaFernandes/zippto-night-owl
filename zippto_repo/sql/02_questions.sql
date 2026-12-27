-- Q1
SELECT count(*) AS delivered_orders, count(DISTINCT order_id) AS unique_ids FROM orders;
-- Q2
SELECT city, round(sum(gmv),2) AS gmv, round(sum(refunded_gmv),2) AS refunds,
       round(sum(gmv-refunded_gmv),2) AS net_gmv
FROM orders WHERE since_launch GROUP BY city ORDER BY net_gmv DESC;
-- Q3
SELECT count(*) FILTER (band='night') AS night, count(*) AS total,
       round(100.0*count(*) FILTER (band='night')/count(*),2) AS night_share_pct
FROM orders WHERE since_launch;
-- Q4
SELECT band, round(avg(gmv),2) AS aov FROM orders WHERE since_launch GROUP BY band ORDER BY band;
-- Q5
SELECT band, round(100.0*avg((delivered_minutes<=promised_minutes)::INT),2) AS on_time_pct,
       count(*) FILTER (delivered_minutes IS NULL) AS missing_minutes
FROM orders WHERE since_launch GROUP BY band ORDER BY band;
-- Q6 (night store cost covers every night-enabled store, every night since launch)
WITH nights AS (SELECT count(DISTINCT CAST(created_ist AS DATE)) AS n FROM orders WHERE since_launch AND band='night'),
store_cost AS (SELECT (SELECT count(*) FROM read_csv('data/stores.csv') WHERE night_enabled) * n * 2300.0 AS total FROM nights),
t AS (SELECT band, count(*) AS n, sum(net_revenue) AS rev, sum(c.rider_cost_per_order) AS rider, 7.0*count(*) AS pack
      FROM orders o JOIN read_csv('data/cost_rider_by_hour.csv') c ON c.hour=o.hr
      WHERE since_launch GROUP BY band)
SELECT band, n, round(rev/n,2) AS revenue, round(rider/n,2) AS rider, 7.0 AS packaging,
       round(CASE WHEN band='night' THEN total/n ELSE 0 END,2) AS store_cost,
       round((rev-rider-pack-CASE WHEN band='night' THEN total ELSE 0 END)/n,2) AS margin_per_order
FROM t, store_cost ORDER BY band;
-- Q7
WITH nights AS (SELECT count(DISTINCT CAST(created_ist AS DATE)) AS n FROM orders WHERE since_launch AND band='night'),
sc AS (SELECT city, count(*)*2300.0*(SELECT n FROM nights) AS store_cost
       FROM read_csv('data/stores.csv') WHERE night_enabled GROUP BY city),
t AS (SELECT city, count(*) AS n, sum(net_revenue - c.rider_cost_per_order - 7.0) AS var_margin
      FROM orders o JOIN read_csv('data/cost_rider_by_hour.csv') c ON c.hour=o.hr
      WHERE since_launch AND band='night' GROUP BY city)
SELECT city, n, round((var_margin-store_cost)/n,2) AS night_margin_per_order
FROM t JOIN sc USING (city) ORDER BY 3;
-- Q8
WITH c AS (SELECT customer_id, count(*) AS n FROM orders WHERE since_launch AND band='night' GROUP BY 1)
SELECT count(*) AS night_customers, count(*) FILTER (n>=2) AS repeaters,
       round(100.0*count(*) FILTER (n>=2)/count(*),2) AS repeat_pct FROM c;
-- Q9
SELECT band, round(100.0*sum(refunded_gmv)/sum(gmv),3) AS refund_rate_pct
FROM orders WHERE since_launch GROUP BY band ORDER BY band;
-- Q10
SELECT (SELECT count(*) FROM raw) - (SELECT count(*) FROM dedup) AS duplicate_rows_removed;
-- Q11
SELECT count(*) AS raw_utc_rows FROM raw WHERE ends_with(created_at,'Z');
-- Q12 (denominator = every assigned user, including those with zero orders)
WITH n AS (SELECT customer_id, count(*) AS orders FROM orders WHERE since_launch AND band='night' GROUP BY 1),
g AS (SELECT experiment_group, count(*) AS users, sum(coalesce(n.orders,0)) AS night_orders,
             sum(coalesce(n.orders,0))*1.0/count(*) AS per_user
      FROM read_csv('data/experiment_assignment.csv') e LEFT JOIN n USING (customer_id) GROUP BY 1)
SELECT experiment_group, users, night_orders, round(per_user,4) AS per_user,
       round(100*(per_user/(SELECT per_user FROM g WHERE experiment_group='control')-1),2) AS lift_pct
FROM g ORDER BY 1;
