from __future__ import annotations

from collections import defaultdict
from threading import Lock
from time import monotonic

from sqlalchemy import text
from sqlalchemy.orm import Session


MONTHLY_SQL = text("""
SELECT
    COALESCE(o.station_id::text, 'name:' || COALESCE(NULLIF(btrim(o.station_name), ''), '未知站点')) AS station_key,
    COALESCE(NULLIF(btrim(s.station_name), ''), NULLIF(btrim(o.station_name), ''), '未知站点') AS station_name,
    to_char(date_trunc('month', o.charge_beg_time), 'YYYY-MM') AS month,
    COUNT(*)::bigint AS orders,
    SUM(COALESCE(o.charge_degrees, 0))::double precision AS energy,
    SUM(COALESCE(o.order_amount, 0))::double precision AS revenue,
    MIN(o.charge_beg_time)::date AS first_day,
    MAX(o.charge_beg_time)::date AS last_day,
    COUNT(DISTINCT date_trunc('hour', o.charge_beg_time))::bigint AS active_hours
FROM public.charging_order o
LEFT JOIN public.charging_station s ON s.id = o.station_id
WHERE o.charge_beg_time IS NOT NULL
GROUP BY
    COALESCE(o.station_id::text, 'name:' || COALESCE(NULLIF(btrim(o.station_name), ''), '未知站点')),
    COALESCE(NULLIF(btrim(s.station_name), ''), NULLIF(btrim(o.station_name), ''), '未知站点'),
    date_trunc('month', o.charge_beg_time)
ORDER BY station_key, month
""")

HOURLY_SQL = text("""
SELECT
    COALESCE(o.station_id::text, 'name:' || COALESCE(NULLIF(btrim(o.station_name), ''), '未知站点')) AS station_key,
    EXTRACT(HOUR FROM o.charge_beg_time)::integer AS hour,
    COUNT(*)::bigint AS orders
FROM public.charging_order o
WHERE o.charge_beg_time IS NOT NULL
GROUP BY station_key, EXTRACT(HOUR FROM o.charge_beg_time)
ORDER BY station_key, hour
""")

POWER_SQL = text("""
SELECT
    COALESCE(o.station_id::text, 'name:' || COALESCE(NULLIF(btrim(o.station_name), ''), '未知站点')) AS station_key,
    COALESCE(NULLIF(btrim(o.equipment_power_type), ''), '未知') AS power_type,
    COUNT(*)::bigint AS orders
FROM public.charging_order o
WHERE o.charge_beg_time IS NOT NULL
GROUP BY station_key, power_type
ORDER BY station_key, power_type
""")

GAP_SQL = text("""
WITH sessions AS MATERIALIZED (
    SELECT
        COALESCE(o.station_id::text, 'name:' || COALESCE(NULLIF(btrim(o.station_name), ''), '未知站点')) AS station_key,
        o.charge_beg_time AS started_at,
        LEAST(
            CASE
                WHEN o.charge_end_time > o.charge_beg_time THEN o.charge_end_time
                WHEN o.charge_time > 0 THEN o.charge_beg_time + o.charge_time * INTERVAL '1 second'
                ELSE o.charge_beg_time
            END,
            o.charge_beg_time + INTERVAL '12 hours'
        ) AS ended_at
    FROM public.charging_order o
    WHERE o.charge_beg_time IS NOT NULL
      AND o.station_id = :station_id
), ordered AS (
    SELECT
        station_key,
        started_at,
        MAX(ended_at) OVER (
            PARTITION BY station_key
            ORDER BY started_at, ended_at
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
        ) AS previous_end
    FROM sessions
), ranked AS (
    SELECT
        station_key,
        previous_end AS gap_start,
        started_at AS gap_end,
        EXTRACT(EPOCH FROM started_at - previous_end) / 3600.0 AS gap_hours,
        ROW_NUMBER() OVER (
            PARTITION BY station_key
            ORDER BY started_at - previous_end DESC
        ) AS gap_rank
    FROM ordered
    WHERE previous_end IS NOT NULL
      AND started_at >= previous_end + INTERVAL '12 hours'
)
SELECT station_key, gap_start, gap_end, gap_hours
FROM ranked
WHERE gap_rank <= 5
ORDER BY station_key, gap_rank
""")

_cache: dict | None = None
_cache_expires = 0.0
_cache_lock = Lock()


def _round(value, digits=2) -> float:
    return round(float(value or 0), digits)


def _month_range(start, end) -> list[str]:
    if not start or not end:
        return []
    current = start.replace(day=1)
    months = []
    while current <= end.replace(day=1):
        months.append(current.strftime("%Y-%m"))
        current = (current.replace(day=28) + __import__("datetime").timedelta(days=4)).replace(day=1)
    return months


def _build_dashboard(db: Session) -> dict:
    monthly_by_station: dict[str, dict] = defaultdict(dict)
    monthly_totals = defaultdict(lambda: {"orders": 0, "energy": 0.0, "revenue": 0.0, "stations": 0})
    station_totals = defaultdict(lambda: {
        "name": "未知站点", "orders": 0, "energy": 0.0, "revenue": 0.0,
        "first_day": None, "last_day": None, "active_hours": 0,
    })
    for row in db.execute(MONTHLY_SQL).mappings():
        station_key, month = str(row["station_key"]), row["month"]
        fact = {"orders": int(row["orders"]), "energy": _round(row["energy"], 1), "revenue": _round(row["revenue"], 1)}
        monthly_by_station[station_key][month] = fact
        monthly_totals[month]["orders"] += fact["orders"]
        monthly_totals[month]["energy"] += fact["energy"]
        monthly_totals[month]["revenue"] += fact["revenue"]
        monthly_totals[month]["stations"] += 1
        total = station_totals[station_key]
        total["name"] = row["station_name"]
        total["orders"] += fact["orders"]
        total["energy"] += fact["energy"]
        total["revenue"] += fact["revenue"]
        total["active_hours"] += int(row["active_hours"] or 0)
        total["first_day"] = min(filter(None, (total["first_day"], row["first_day"])), default=row["first_day"])
        total["last_day"] = max(filter(None, (total["last_day"], row["last_day"])), default=row["last_day"])

    if not station_totals:
        return {"meta": {"start": None, "end": None, "observedDays": 0, "months": [], "orders": 0,
                         "energy": 0, "revenue": 0, "stations": 0, "dailyOrders": 0,
                         "dailyEnergy": 0, "dailyRevenue": 0}, "monthly": [], "stations": []}

    first_day = min(item["first_day"] for item in station_totals.values())
    last_day = max(item["last_day"] for item in station_totals.values())
    observed_days = (last_day - first_day).days + 1
    months = _month_range(first_day, last_day)

    hourly = defaultdict(lambda: [0] * 24)
    for row in db.execute(HOURLY_SQL).mappings():
        hourly[str(row["station_key"])][int(row["hour"])] = int(row["orders"])

    power_mix = defaultdict(dict)
    for row in db.execute(POWER_SQL).mappings():
        power_mix[str(row["station_key"])][row["power_type"]] = int(row["orders"])

    stations = []
    for key, row in station_totals.items():
        orders = int(row["orders"])
        station_days = (row["last_day"] - row["first_day"]).days + 1
        stations.append({
            "id": key,
            "name": row["name"],
            "orders": orders,
            "dailyOrders": _round(orders / observed_days),
            "avgEnergy": _round(float(row["energy"] or 0) / orders if orders else 0),
            "avgRevenue": _round(float(row["revenue"] or 0) / orders if orders else 0),
            "dailyRevenue": _round(float(row["revenue"] or 0) / observed_days),
            "utilization": _round(row["active_hours"] / max(station_days * 24, 1) * 100, 1),
            "activeDays": station_days,
            "totalEnergy": _round(row["energy"], 1),
            "totalRevenue": _round(row["revenue"], 1),
            "powerMix": power_mix[key],
            "monthly": monthly_by_station[key],
            "hourly": hourly[key],
            "gaps": [],
            "gapHours": 0,
            "health": 0,
        })

    stations.sort(key=lambda item: (-item["dailyRevenue"], item["name"]))
    monthly = [{"month": month, **{key: _round(value, 1) if key in {"energy", "revenue"} else value
                                    for key, value in monthly_totals[month].items()}} for month in months]
    total_orders = sum(item["orders"] for item in station_totals.values())
    total_energy = sum(item["energy"] for item in station_totals.values())
    total_revenue = sum(item["revenue"] for item in station_totals.values())
    return {
        "meta": {
            "start": first_day.isoformat(), "end": last_day.isoformat(), "observedDays": observed_days,
            "months": months, "orders": total_orders, "energy": _round(total_energy, 1),
            "revenue": _round(total_revenue, 1), "stations": len(station_totals),
            "dailyOrders": _round(total_orders / observed_days, 1),
            "dailyEnergy": _round(total_energy / observed_days, 1),
            "dailyRevenue": _round(total_revenue / observed_days, 1),
        },
        "monthly": monthly,
        "stations": stations,
    }


def get_operations_dashboard(db: Session) -> dict:
    global _cache, _cache_expires
    now = monotonic()
    if _cache is not None and now < _cache_expires:
        return _cache
    with _cache_lock:
        if _cache is None or monotonic() >= _cache_expires:
            _cache = _build_dashboard(db)
            _cache_expires = monotonic() + 300
    return _cache


def get_station_continuity(db: Session, station_id: int) -> dict:
    gaps = [{
        "start": row["gap_start"].strftime("%Y-%m-%d %H:%M"),
        "end": row["gap_end"].strftime("%Y-%m-%d %H:%M"),
        "hours": _round(row["gap_hours"], 1),
    } for row in db.execute(GAP_SQL, {"station_id": station_id}).mappings()]
    return {"gaps": gaps, "gapHours": max((item["hours"] for item in gaps), default=0)}
