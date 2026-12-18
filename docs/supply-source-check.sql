BEGIN READ ONLY;
SELECT count(*) AS facility_candidates FROM public.charging_poi WHERE poi_type LIKE '%充电站%';
SELECT count(*) AS station_catalog FROM public.charging_station;
SELECT count(*) AS entered FROM ev_input.stations;
SELECT count(*) AS orders,count(DISTINCT o.station_id) AS distinct_ids,
 count(*) FILTER(WHERE o.station_id IS NULL) AS missing_id,
 count(*) FILTER(WHERE o.station_id IS NOT NULL AND s.id IS NULL) AS unmatched,
 count(*) FILTER(WHERE o.charge_degrees IS NULL) AS missing_energy,
 min(o.charge_beg_time), max(o.charge_beg_time)
FROM public.charging_order o LEFT JOIN public.charging_station s ON s.id=o.station_id;
SELECT percentile_cont(0.5) WITHIN GROUP(ORDER BY extract(epoch FROM charge_end_time-charge_beg_time)/charge_time) AS seconds_per_recorded_unit
FROM public.charging_order WHERE charge_time>0 AND charge_end_time>charge_beg_time;
SELECT id,name,ST_SRID(geom),ST_Area(ST_Transform(geom,4326)::geography)/1e6 AS km2 FROM public.wh_district;
SELECT s.id,s.station_name,count(p.id) AS same_name_candidates FROM public.charging_station s
LEFT JOIN public.charging_poi p ON trim(p.poi_name)=trim(s.station_name) AND p.poi_type LIKE '%充电站%'
GROUP BY s.id,s.station_name ORDER BY s.id;
ROLLBACK;
