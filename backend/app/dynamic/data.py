"""Read-only snapshot and time-independent spatial features."""

from collections import Counter

import numpy as np
import pandas as pd
from legacy.demand import coordinates, prepare
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from sqlalchemy import text

SCENES = ("office", "commercial", "transport", "public")
DAYS = ("weekday", "weekend")
RADII = (500, 1000, 1500)
GRID = 500

# Aggregate on the server. Preserve counts for mutually exclusive rejection reasons.
ORDERS = """
WITH tagged AS (
 SELECT station_id, charge_beg_time::date AS day,
 extract(hour from charge_beg_time)::int AS hour,
 CASE WHEN station_id IS NULL THEN 'missing_id'
 WHEN charge_beg_time IS NULL THEN 'missing_time'
 WHEN trim(car_type::text) IN ('公交','公交车','公交汽车') OR
      trim(car_purpose::text) IN ('公交','公交车','公交运营') THEN 'bus'
 WHEN trim(car_purpose::text) IN ('私家车','私家') THEN 'private'
 ELSE 'other' END AS tag
 FROM public.charging_order
)
SELECT station_id,day,hour,tag,count(*) AS n FROM tagged GROUP BY 1,2,3,4
"""


def read(db):
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    db.execute(text("SET LOCAL TIME ZONE 'Asia/Shanghai'"))

    def spatial(table, fields, lng, lat):
        return (
            db.execute(
                text(f"""
        WITH src AS MATERIALIZED (
        SELECT id,district_id,{fields},{lng} AS longitude,{lat} AS latitude,
        CASE WHEN {lng} BETWEEN 113 AND 116 AND {lat} BETWEEN 29 AND 32
        THEN ST_Transform(ST_SetSRID(ST_MakePoint({lng},{lat}),4326),32650) END AS p
        FROM public.{table})
        SELECT *,ST_X(p) AS x,ST_Y(p) AS y FROM src ORDER BY id
        """)
            )
            .mappings()
            .all()
        )

    pois = spatial(
        "charging_demand",
        "poi_type,keyword,poi_name,district",
        "lng_wgs84",
        "lat_wgs84",
    )
    stations = spatial(
        "charging_station", "station_type,internal_station", "wgs84_lng", "wgs84_lat"
    )
    orders = pd.DataFrame(db.execute(text(ORDERS)).mappings().all())
    if orders.empty:
        raise ValueError("订单为空")
    orders["day"] = pd.to_datetime(orders.day)
    return pois, stations, orders


def screen(orders, stations):
    valid = {s["id"]: s for s in stations if coordinates(s)}
    dedicated = {
        i
        for i, s in valid.items()
        if any(
            str(s[k]).strip()
            in {"公交专用", "公交专用站", "公交专用充电站", "公交车专用"}
            for k in ("station_type", "internal_station")
        )
    }
    reason = np.select(
        [
            orders.station_id.isna(),
            orders.day.isna(),
            ~orders.station_id.isin(valid),
            orders.station_id.isin(dedicated),
            orders.tag.eq("bus"),
        ],
        ["missing_id", "missing_time", "unlocated", "dedicated", "bus"],
        default="eligible",
    )
    stats = orders.groupby(reason).n.sum().to_dict()
    stats["stations_by_reason"] = orders.groupby(reason).station_id.nunique().to_dict()
    stats["eligible_tags"] = (
        orders.loc[reason == "eligible"].groupby("tag").n.sum().to_dict()
    )
    stats.update(total=int(orders.n.sum()), stations=int(orders.station_id.nunique()))
    return orders.loc[reason == "eligible"].copy(), stats


def profiles(rows, minimum=100, days=30):
    """Trim both endpoint dates, count silent interior days in exposure."""
    out = {}
    audit = Counter()
    for sid, g in rows.groupby("station_id"):
        start = g.day.min() + pd.Timedelta(days=1)
        stop = g.day.max()
        inner = g[(g.day >= start) & (g.day < stop)]
        n = int(inner.n.sum())
        audit["edge_orders"] += int(g.n.sum()) - n
        span = (stop - start).days
        wd = int(np.busday_count(start.date(), stop.date()))
        counts = np.zeros((2, 24))
        np.add.at(
            counts,
            ((inner.day.dt.weekday >= 5).astype(int), inner.hour.astype(int)),
            inner.n,
        )
        reason = (
            "short"
            if span < days
            else "few"
            if n < minimum
            else "empty_day_type"
            if counts.sum(1).min() == 0
            else "kept"
        )
        audit[reason + "_stations"] += 1
        audit[reason + "_orders"] += n
        if reason == "kept":
            avg = counts / np.array([wd, span - wd])[:, None]
            out[int(sid)] = (avg / avg.sum(1, keepdims=True), avg.sum(1), n, span)
    return out, dict(audit)


def spatial_features(raw, stations, ids):
    frame = prepare(raw, stations, 0).demand
    original = {r["id"]: r for r in raw}
    points = []
    for r in frame.itertuples():
        p = original[r.id]
        scene = r.category if r.category in SCENES else "public"
        points.append(
            dict(
                id=int(r.id),
                category=r.category,
                scene=scene,
                weight=r.base_weight,
                district_id=p["district_id"],
                lng=r.lng,
                lat=r.lat,
                x=p["x"],
                y=p["y"],
            )
        )
    tree = station_tree(stations, ids)
    groups = spatial_groups(tree)
    poi_tree = cKDTree([[p["x"], p["y"]] for p in points])
    pairs = tree.sparse_distance_matrix(poi_tree, max(RADII), output_type="coo_matrix")
    weights = np.array([p["weight"] for p in points])[pairs.col]
    labels = np.array([SCENES.index(p["scene"]) for p in points])[pairs.col]
    features = {}
    report = {}
    for radius in RADII:
        use = pairs.data <= radius
        counts = np.bincount(pairs.row[use], minlength=len(ids))
        for sigma in (0, 0.5, 1):
            matrix = np.zeros((len(ids), 4))
            decay = (
                np.exp(-0.5 * (pairs.data[use] / (sigma * radius)) ** 2) if sigma else 1
            )
            np.add.at(matrix, (pairs.row[use], labels[use]), weights[use] * decay)
            matrix /= np.maximum(matrix.sum(1, keepdims=True), 1e-12)
            features[radius, sigma] = matrix
        report[radius] = dict(
            empty=int(sum(counts == 0)),
            unique_pois=len(set(pairs.col[use])),
            counts=counts.tolist(),
            composition=features[radius, 0.5].tolist(),
        )
    return points, features, groups, report


def station_tree(stations, ids):
    sites = {s["id"]: s for s in stations}
    centers = np.array([[sites[i]["x"], sites[i]["y"]] for i in ids])
    return cKDTree(centers)


def spatial_groups(tree):
    graph = tree.sparse_distance_matrix(tree, 50, output_type="coo_matrix")
    graph.data = (graph.data < 50).astype(float)
    graph.eliminate_zeros()
    return connected_components(graph, directed=False)[1]
