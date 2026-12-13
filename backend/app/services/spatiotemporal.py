from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from threading import Lock
from time import monotonic

from sqlalchemy import text
from sqlalchemy.orm import Session

ALL = "\u5168\u90e8"
WORKDAY = "\u5de5\u4f5c\u65e5"
WEEKEND = "\u5468\u672b"
HOLIDAY = "\u8282\u5047\u65e5"
UNKNOWN = "\u672a\u77e5"

HOLIDAYS = {
    date(2023, 1, 1), date(2023, 1, 2),
    *(date(2023, 1, day) for day in range(21, 28)),
    date(2023, 4, 5), *(date(2023, 4, day) for day in range(29, 31)),
    *(date(2023, 5, day) for day in range(1, 4)),
    *(date(2023, 6, day) for day in range(22, 25)),
    date(2023, 9, 29), date(2023, 9, 30),
    *(date(2023, 10, day) for day in range(1, 7)),
    date(2024, 1, 1), *(date(2024, 2, day) for day in range(10, 18)),
    *(date(2024, 4, day) for day in range(4, 7)),
    *(date(2024, 5, day) for day in range(1, 6)),
    *(date(2024, 6, day) for day in range(8, 11)),
    *(date(2024, 9, day) for day in range(15, 18)),
    *(date(2024, 10, day) for day in range(1, 8)),
    date(2025, 1, 1), *(date(2025, 1, day) for day in range(28, 32)),
    *(date(2025, 2, day) for day in range(1, 5)),
    *(date(2025, 4, day) for day in range(4, 7)),
    *(date(2025, 5, day) for day in range(1, 6)),
    date(2025, 5, 31), date(2025, 6, 1), date(2025, 6, 2),
}
MAKEUP_WORKDAYS = {
    date.fromisoformat(value) for value in {
        "2023-01-28", "2023-01-29", "2023-04-23", "2023-05-06",
        "2023-06-25", "2023-10-07", "2023-10-08", "2024-02-04",
        "2024-02-18", "2024-04-07", "2024-04-28", "2024-05-11",
        "2024-09-14", "2024-09-29", "2024-10-12", "2025-01-26",
        "2025-02-08", "2025-04-27",
    }
}

DAILY_SQL = text("""
WITH base AS MATERIALIZED (
    SELECT o.charge_beg_time::date AS order_date,
           CASE WHEN btrim(COALESCE(o.equipment_power_type, '')) IN ('\u5feb\u5145','\u6162\u5145','\u8d85\u5145')
                THEN btrim(o.equipment_power_type) ELSE '\u672a\u77e5' END AS power_type,
           COALESCE(NULLIF(CASE WHEN btrim(d.name) LIKE '%\u6c49\u5357\u533a%' THEN '\u6c49\u5357\u533a' ELSE btrim(d.name) END, ''), CASE s.station_region_id
             WHEN 'cfc536ce2f254aba9607692e123cb97d' THEN '\u8521\u7538\u533a'
             WHEN 'e7ef47d64bc54a3aa101cdc789149dca' THEN '\u6b66\u660c\u533a'
             WHEN 'b497fa4c86684f179240bbd66d0fc065' THEN '\u6c5f\u6c49\u533a'
             WHEN '7454bc0bb60d496bb3d130d91fb8d048' THEN '\u6c5f\u5cb8\u533a'
             WHEN 'ff76a79abf144690a4f92f82a21290a1' THEN '\u9752\u5c71\u533a'
             WHEN '1eb6539e221745ddb22c03d3eabd402f' THEN '\u9102\u5dde\u845b\u5e97'
             ELSE '\u672a\u77e5' END) AS district,
           COALESCE(o.charge_degrees, 0)::double precision AS energy_kwh,
           CASE WHEN o.charge_end_time > o.charge_beg_time
                THEN EXTRACT(EPOCH FROM o.charge_end_time - o.charge_beg_time)
                WHEN o.charge_time > 0 THEN o.charge_time::double precision END AS duration_seconds
    FROM public.charging_order o
    JOIN public.charging_station s ON s.id = o.station_id
    LEFT JOIN public.wh_district d ON d.id = s.district_id
    WHERE o.charge_beg_time IS NOT NULL
)
SELECT order_date, power_type, district, COUNT(*)::bigint AS orders,
       SUM(energy_kwh)::double precision AS energy_kwh,
       COUNT(*) FILTER (WHERE duration_seconds > 0 AND duration_seconds < 1800)::bigint AS duration_lt_30,
       COUNT(*) FILTER (WHERE duration_seconds >= 1800 AND duration_seconds < 3600)::bigint AS duration_30_60,
       COUNT(*) FILTER (WHERE duration_seconds >= 3600 AND duration_seconds < 7200)::bigint AS duration_60_120,
       COUNT(*) FILTER (WHERE duration_seconds >= 7200 AND duration_seconds <= 86400)::bigint AS duration_120_1440,
       COUNT(*) FILTER (WHERE duration_seconds > 86400)::bigint AS duration_gt_1440
FROM base GROUP BY order_date, power_type, district ORDER BY order_date, power_type, district
""")

OCCUPANCY_SQL = text("""
SELECT
    o.charge_beg_time::date AS slot_date,
    EXTRACT(HOUR FROM o.charge_beg_time)::integer AS hour,
    CASE WHEN btrim(COALESCE(o.equipment_power_type, '')) IN ('快充','慢充','超充')
         THEN btrim(o.equipment_power_type) ELSE '未知' END AS power_type,
    COUNT(*)::double precision AS active_hours
FROM public.charging_order o
WHERE o.charge_beg_time IS NOT NULL
GROUP BY slot_date, hour, power_type
ORDER BY slot_date, hour, power_type
""")

STATIONS_SQL = text("""
SELECT
    s.id::text AS station_key,
    COALESCE(NULLIF(btrim(s.station_name), ''), '未知站点') AS station_name,
    COALESCE(NULLIF(btrim(d.name), ''), '未知') AS district,
    COALESCE(s.wgs84_lat, ST_Y(s.geom), s.station_lat) AS wgs84_lat,
    COALESCE(s.wgs84_lng, ST_X(s.geom), s.station_lng) AS wgs84_lng
FROM public.charging_station s
LEFT JOIN public.wh_district d ON d.id = s.district_id
WHERE EXISTS (
    SELECT 1 FROM public.charging_order o
    WHERE o.station_id = s.id AND o.charge_beg_time IS NOT NULL
)
ORDER BY s.id
""")

STATION_DAILY_SQL = text("""
SELECT
    o.charge_beg_time::date AS order_date,
    CASE WHEN btrim(COALESCE(o.equipment_power_type, '')) IN ('快充','慢充','超充')
         THEN btrim(o.equipment_power_type) ELSE '未知' END AS power_type,
    o.station_id::text AS station_key,
    COALESCE(NULLIF(btrim(d.name), ''), '未知') AS district,
    COUNT(*)::bigint AS orders,
    SUM(COALESCE(o.charge_degrees, 0))::double precision AS energy_kwh,
    COUNT(*) FILTER (WHERE COALESCE(
        CASE WHEN o.charge_end_time > o.charge_beg_time
             THEN EXTRACT(EPOCH FROM o.charge_end_time - o.charge_beg_time)
             WHEN o.charge_time > 0 THEN o.charge_time::double precision END, 0
    ) > 0 AND COALESCE(
        CASE WHEN o.charge_end_time > o.charge_beg_time
             THEN EXTRACT(EPOCH FROM o.charge_end_time - o.charge_beg_time)
             WHEN o.charge_time > 0 THEN o.charge_time::double precision END, 0
    ) < 1800)::bigint AS duration_lt_30,
    COUNT(*) FILTER (WHERE COALESCE(o.charge_time, 0) >= 1800 AND COALESCE(o.charge_time, 0) < 3600)::bigint AS duration_30_60,
    COUNT(*) FILTER (WHERE COALESCE(o.charge_time, 0) >= 3600 AND COALESCE(o.charge_time, 0) < 7200)::bigint AS duration_60_120,
    COUNT(*) FILTER (WHERE COALESCE(o.charge_time, 0) >= 7200 AND COALESCE(o.charge_time, 0) <= 86400)::bigint AS duration_120_1440,
    COUNT(*) FILTER (WHERE COALESCE(o.charge_time, 0) > 86400)::bigint AS duration_gt_1440
FROM public.charging_order o
JOIN public.charging_station s ON s.id = o.station_id
LEFT JOIN public.wh_district d ON d.id = s.district_id
WHERE o.charge_beg_time IS NOT NULL
GROUP BY order_date, power_type, o.station_id, d.name
ORDER BY order_date, station_key, power_type
""")

_lock = Lock()
_cache = None
_cache_expires = 0.0


def calendar_group(day: date) -> str:
    if day in HOLIDAYS:
        return HOLIDAY
    return WORKDAY if day in MAKEUP_WORKDAYS or day.weekday() < 5 else WEEKEND


def _months(start: date, end: date) -> list[str]:
    current, result = start.replace(day=1), []
    while current <= end.replace(day=1):
        result.append(current.strftime('%Y-%m'))
        current = (current.replace(day=28) + timedelta(days=4)).replace(day=1)
    return result


def _get_source(db: Session) -> dict:
    global _cache, _cache_expires
    now = monotonic()
    if _cache is not None and now < _cache_expires:
        return _cache
    with _lock:
        if _cache is None or monotonic() >= _cache_expires:
            occupancy = [dict(row._mapping) for row in db.execute(OCCUPANCY_SQL)]
            stations = [dict(row._mapping) for row in db.execute(STATIONS_SQL)]
            station_daily = [dict(row._mapping) for row in db.execute(STATION_DAILY_SQL)]
            daily_facts = defaultdict(lambda: {
                "orders": 0, "energy_kwh": 0,
                "duration_lt_30": 0, "duration_30_60": 0,
                "duration_60_120": 0, "duration_120_1440": 0,
                "duration_gt_1440": 0,
            })
            for row in station_daily:
                fact = daily_facts[(row["order_date"], row["power_type"], row["district"])]
                for field in fact:
                    fact[field] += float(row[field] or 0) if field == "energy_kwh" else int(row[field] or 0)
            daily = [
                {"order_date": day, "power_type": power, "district": district, **values}
                for (day, power, district), values in daily_facts.items()
            ]
            if station_daily:
                dates = [row['order_date'] for row in station_daily]
                meta = {"first_order": min(dates), "last_order": max(dates),
                        "source_order_count": sum(int(row['orders']) for row in station_daily),
                        "station_count": len({row['station_key'] for row in station_daily})}
            else:
                meta = {}
            _cache = {
                "daily": daily,
                "occupancy": occupancy,
                "stations": stations,
                "station_daily": station_daily,
                "meta": meta,
            }
            _cache_expires = monotonic() + 1800
    return _cache


def build_dashboard(source: dict, year: str, calendar: str, power: str) -> dict:
    meta = source['meta']
    if not meta:
        return {"meta": {"available_months": [], "month_count": 0, "station_count": 0}, "kpi": None,
                "profile": [], "heatmap": [], "monthly": [], "duration": [], "district_monthly": [],
                "stations": [], "station_monthly": []}
    start, end = meta['first_order'], meta['last_order']
    if year != ALL:
        start, end = max(start, date(int(year), 1, 1)), min(end, date(int(year), 12, 31))
    selected = [] if start > end else [start + timedelta(days=i) for i in range((end - start).days + 1)]
    selected = [day for day in selected if calendar == ALL or calendar_group(day) == calendar]
    date_set = set(selected)
    def power_ok(row): return power == ALL or row['power_type'] == power
    daily = [row for row in source['daily'] if row['order_date'] in date_set and power_ok(row)]
    occupancy = [row for row in source['occupancy'] if row['slot_date'] in date_set and power_ok(row)]
    station_daily = [row for row in source['station_daily'] if row['order_date'] in date_set and power_ok(row)]
    orders = sum(int(row['orders']) for row in daily)
    energy = sum(float(row['energy_kwh'] or 0) for row in daily)
    days = len(selected)
    hourly = Counter()
    for row in occupancy:
        hourly[int(row['hour'])] += float(row['active_hours'] or 0)
    averages = {hour: hourly[hour] / days if days else 0 for hour in range(24)}
    peak = max(averages, key=lambda hour: (averages[hour], -hour)) if occupancy else None
    groups = [WORKDAY, WEEKEND, HOLIDAY] if calendar == ALL else [calendar]
    profile = []
    for group in groups:
        group_dates = {day for day in selected if calendar_group(day) == group}
        totals = Counter(row['hour'] for row in [])
        for row in occupancy:
            if row['slot_date'] in group_dates:
                totals[int(row['hour'])] += float(row['active_hours'] or 0)
        for hour in range(24):
            profile.append({"calendar_scope": group, "hour": hour,
                            "avg_active_sessions": totals[hour] / len(group_dates) if group_dates else 0})
    weekday_counts = Counter(day.isoweekday() for day in selected)
    weekday_totals = Counter()
    for row in occupancy:
        weekday_totals[(row['slot_date'].isoweekday(), int(row['hour']))] += float(row['active_hours'] or 0)
    heatmap = [{"weekday_number": weekday, "hour": hour,
                "avg_active_sessions": weekday_totals[(weekday, hour)] / weekday_counts[weekday]}
               for weekday in range(1, 8) if weekday_counts[weekday] for hour in range(24)]
    monthly_facts = defaultdict(lambda: {"orders": 0, "energy_kwh": 0})
    district_facts = Counter()
    station_facts = defaultdict(lambda: {"orders": 0, "energy_kwh": 0})
    duration_columns = {"<30min": "duration_lt_30", "30-60min": "duration_30_60",
                        "60-120min": "duration_60_120", "120-1440min": "duration_120_1440",
                        ">1440min_anomaly": "duration_gt_1440"}
    durations = Counter()
    for row in daily:
        month = row['order_date'].strftime('%Y-%m')
        monthly_facts[month]['orders'] += int(row['orders'])
        monthly_facts[month]['energy_kwh'] += float(row['energy_kwh'] or 0)
        if row['district'] != UNKNOWN:
            district_facts[(month, row['district'].strip())] += int(row['orders'])
        for bucket, column in duration_columns.items():
            durations[bucket] += int(row[column] or 0)
    for row in station_daily:
        key = (row['station_key'], row['order_date'].strftime('%Y-%m'), row['district'])
        station_facts[key]['orders'] += int(row['orders'])
        station_facts[key]['energy_kwh'] += float(row['energy_kwh'] or 0)
    months = _months(start, end) if start <= end else []
    valid_duration = sum(durations.values())
    scope = {"year_scope": year, "power_scope": power, "calendar_scope": calendar}
    return {
        "meta": {"first_order": meta['first_order'].isoformat(), "last_order": meta['last_order'].isoformat(),
                 "first_month": meta['first_order'].strftime('%Y.%m'), "last_month": meta['last_order'].strftime('%Y.%m'),
                 "available_months": months, "month_count": len(months),
                 "source_order_count": meta['source_order_count'], "station_count": meta.get('station_count', 0)},
        "kpi": {"avg_daily_orders": orders / days if days else 0, "total_orders": orders,
                "avg_daily_energy_kwh": energy / days if days else 0, "peak_hour": peak,
                "peak_avg_active_sessions": averages[peak] if peak is not None else 0, "days_observed": days},
        "profile": [{**scope, **row} for row in profile],
        "heatmap": [{**scope, **row} for row in heatmap],
        "monthly": [{**scope, "month": month, **monthly_facts[month]} for month in months],
        "duration": [{**scope, "duration_bucket": bucket, "order_count": durations[bucket],
                      "order_share": durations[bucket] / valid_duration if valid_duration else 0} for bucket in duration_columns],
        "district_monthly": [{"month": month, "district": district, "orders": count}
                             for (month, district), count in sorted(district_facts.items())],
        "stations": [
            {
                **row,
                "has_coord": row['wgs84_lat'] is not None and row['wgs84_lng'] is not None,
            }
            for row in source['stations']
        ],
        "station_monthly": [
            {"station_key": station_key, "month": month, "district": district, **values}
            for (station_key, month, district), values in sorted(station_facts.items())
        ],
    }


def get_spatiotemporal_dashboard(db: Session, year: str, calendar: str, power: str) -> dict:
    return build_dashboard(_get_source(db), year, calendar, power)
