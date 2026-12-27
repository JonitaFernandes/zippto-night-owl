-- Raw load: every column as read, nothing changed.
CREATE OR REPLACE TABLE raw AS
SELECT * FROM read_csv('data/orders.csv', header=true, types={'created_at':'VARCHAR'});

-- Fix time zone and city spelling.
-- legacy_pos stamps end in 'Z' (UTC): add 5h30m to get IST. app stamps are already IST.
CREATE OR REPLACE TABLE std AS
SELECT * EXCLUDE (city, created_at),
  CASE lower(trim(city))
    WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
    WHEN 'mumbai' THEN 'Mumbai' WHEN 'bombay' THEN 'Mumbai'
    WHEN 'gurugram' THEN 'Gurugram' WHEN 'gurgaon' THEN 'Gurugram'
    WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd' THEN 'Hyderabad'
  END AS city,
  CASE WHEN ends_with(created_at,'Z')
       THEN CAST(replace(replace(created_at,'T',' '),'Z','') AS TIMESTAMP) + INTERVAL 330 MINUTE
       ELSE CAST(created_at AS TIMESTAMP) END AS created_ist
FROM raw;

-- One row per (order_id, status). Copies differ only in time-zone format and city spelling.
CREATE OR REPLACE TABLE dedup AS
SELECT DISTINCT order_id, customer_id, store_id, rider_id, city, created_ist, status,
       gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test
FROM std;

-- Refunds are negative rows with id '<order_id>-R'.
CREATE OR REPLACE TABLE refunds AS
SELECT regexp_replace(order_id,'-R$','') AS order_id, -sum(gmv) AS refunded_gmv
FROM dedup WHERE status='REFUNDED' AND NOT is_test GROUP BY 1;

-- Final table: delivered, non-test orders. Night/day and launch follow the ORDER time,
-- so a refund is counted against the order it belongs to.
CREATE OR REPLACE TABLE orders AS
SELECT d.*, coalesce(r.refunded_gmv,0) AS refunded_gmv,
  hour(d.created_ist) AS hr,
  CASE WHEN hour(d.created_ist) < 4 THEN 'night' ELSE 'day' END AS band,
  d.created_ist >= TIMESTAMP '2026-09-28 00:00:00' AS since_launch,
  0.22*(d.gmv-d.discount) + d.delivery_fee AS net_revenue
FROM dedup d LEFT JOIN refunds r USING (order_id)
WHERE d.status='DELIVERED' AND NOT d.is_test;
