-- DBeaver: use the same connection and a new, read-only transaction.
-- Export each SELECT in full, UTF-8 CSV with headers, comma delimiter, NULL as empty.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'Asia/Shanghai';
SET LOCAL DateStyle = 'ISO, YMD';

-- charging_demand.csv
SELECT id, district_id, poi_type, keyword, poi_name, district,
       lng_wgs84 AS longitude, lat_wgs84 AS latitude,
       count(*) OVER () AS total_rows
FROM public.charging_demand
ORDER BY id;

-- charging_station.csv
SELECT id, district_id, station_type, internal_station,
       wgs84_lng AS longitude, wgs84_lat AS latitude,
       count(*) OVER () AS total_rows
FROM public.charging_station
ORDER BY id;

-- charging_order.csv (aggregated rows only)
WITH tagged AS (
  SELECT station_id, charge_beg_time::date AS day,
         extract(hour FROM charge_beg_time)::int AS hour,
         CASE WHEN station_id IS NULL THEN 'missing_id'
              WHEN charge_beg_time IS NULL THEN 'missing_time'
              WHEN trim(car_type::text) IN ('公交','公交车','公交汽车')
                OR trim(car_purpose::text) IN ('公交','公交车','公交运营') THEN 'bus'
              WHEN trim(car_purpose::text) IN ('私家车','私家') THEN 'private'
              ELSE 'other' END AS tag
  FROM public.charging_order
)
SELECT station_id, day, hour, tag, count(*) AS n, count(*) OVER () AS total_rows
FROM tagged
GROUP BY station_id, day, hour, tag;

ROLLBACK;
