"""One read-only aggregate per cache lifetime; filters operate on daily/hourly groups."""

from datetime import timedelta
from collections import Counter, defaultdict
from threading import Lock
from time import monotonic

from sqlalchemy import text
from app.services.spatiotemporal import calendar_group, WORKDAY, WEEKEND, HOLIDAY

SQL = text("""
SELECT o.station_id,s.station_name,d.name district,s.wgs84_lng lng,s.wgs84_lat lat,
 o.charge_beg_time::date day,extract(hour from o.charge_beg_time)::int hour,
 count(*) n,sum(o.charge_degrees)::float energy,count(o.charge_degrees) measured,
 count(*) FILTER(WHERE elapsed>0 AND elapsed<1800) short,
 count(*) FILTER(WHERE elapsed>=1800 AND elapsed<3600) medium,
 count(*) FILTER(WHERE elapsed>=3600 AND elapsed<7200) long,
 count(*) FILTER(WHERE elapsed>=7200) extended
FROM public.charging_order o
LEFT JOIN public.charging_station s ON s.id=o.station_id
LEFT JOIN public.wh_district d ON d.id=s.district_id
CROSS JOIN LATERAL (SELECT extract(epoch from o.charge_end_time-o.charge_beg_time) elapsed) duration
GROUP BY 1,2,3,4,5,6,7
""")
_lock = Lock()
_rows = None
_expiry = 0


def groups(db):
    global _rows, _expiry
    with _lock:
        if _rows is None or monotonic() >= _expiry:
            db.execute(text("SET LOCAL statement_timeout='120s'"))
            _rows = db.execute(SQL).mappings().all()
            _expiry = monotonic() + 900
        return _rows


def summarize(rows, area="", year=0, calendar="", station=None):
    ranks = {}
    monthly = Counter()
    regional = defaultdict(Counter)
    hours = Counter()
    profiles = defaultdict(Counter)
    matrix = Counter()
    durations = Counter()
    dates = set()
    orders = energy = measured = missing_id = unlocated = undated = 0
    years = set()
    bounds = set()
    for r in rows:
        date = r["day"]
        if date:
            years.add(date.year)
        if area and r["district"] != area or year and (not date or date.year != year):
            continue
        sid = r["station_id"]
        selected = station is None or station == sid
        group = calendar_group(date) if date else None
        n = r["n"]
        if date and selected:
            bounds.add(date)
        if group and selected:
            profiles[group][r["hour"]] += n
        if calendar and group != calendar:
            continue
        located = (
            sid is not None
            and r["lng"] is not None
            and r["lat"] is not None
            and 113 <= r["lng"] <= 116
            and 29 <= r["lat"] <= 32
        )
        if located:
            item = ranks.setdefault(
                sid,
                dict(
                    id=sid,
                    name=r["station_name"],
                    district=r["district"],
                    lng=r["lng"],
                    lat=r["lat"],
                    orders=0,
                    energy=0,
                    measured=0,
                ),
            )
            item["orders"] += n
            item["energy"] += r["energy"] or 0
            item["measured"] += r["measured"]
        if not selected:
            continue
        orders += n
        measured += r["measured"]
        energy += r["energy"] or 0
        missing_id += n if sid is None else 0
        unlocated += n if sid is not None and not located else 0
        undated += n if not date else 0
        for key in ("short", "medium", "long", "extended"):
            durations[key] += r[key]
        if date:
            dates.add(date)
            month = date.strftime("%Y-%m")
            for counter in (monthly, regional[r["district"] or "未知区"]):
                counter[month, "orders"] += n
                if r["measured"]:
                    counter[month, "energy"] += r["energy"]
            hours[r["hour"]] += n
            matrix[date.weekday(), r["hour"]] += n

    def trend(counter):
        return [
            dict(
                month=m, orders=counter[m, "orders"], energy=counter.get((m, "energy"))
            )
            for m in sorted({k[0] for k in counter})
        ]

    span = 0
    if bounds:
        first, last = min(bounds), max(bounds)
        span = sum(
            1
            for i in range((last - first).days + 1)
            if not calendar or calendar_group(first + timedelta(days=i)) == calendar
        )
    for item in ranks.values():
        if not item["measured"]:
            item["energy"] = None
    return dict(
        years=sorted(years),
        orders=orders,
        energy=energy if measured else None,
        measured=measured,
        missing_id=missing_id,
        unlocated=unlocated,
        undated=undated,
        stations=list(ranks.values()),
        monthly=trend(monthly),
        regional={d: trend(c) for d, c in regional.items()},
        hourly=[hours[h] for h in range(24)],
        profiles={
            k: [profiles[k][h] for h in range(24)]
            for k in (WORKDAY, WEEKEND, HOLIDAY)
            if not calendar or calendar == k
        },
        matrix=[[matrix[w, h] for h in range(24)] for w in range(7)],
        duration=[durations[k] for k in ("short", "medium", "long", "extended")]
        + [orders - sum(durations.values())],
        active=len(dates),
        days=span,
        period=[min(bounds), max(bounds)] if bounds else [],
    )
