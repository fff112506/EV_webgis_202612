"""Read-only snapshot and time-independent spatial features."""

from collections import Counter, defaultdict

import numpy as np
import pandas as pd
from legacy.demand import coordinates, demand_frame
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

SCENES = ("office", "commercial", "transport", "public")
DAYS = ("weekday", "weekend")
RADIUS = 1000
SIGMA = 500
GROUP_DISTANCE = 50
MINIMUM = 100
MIN_DAYS = 30
GRID = 500


def screen(orders, stations, excluded=()):
    valid = {s["id"]: s for s in stations if coordinates(s)}
    dedicated = set(excluded) | {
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


def profiles(rows, minimum=MINIMUM, days=MIN_DAYS):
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
    occupied = {point for row in stations if (point := coordinates(row)) is not None}
    frame, _ = demand_frame(raw, occupied)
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
    if not ids:
        return points, np.zeros((0, 4)), np.array([], dtype=int)
    tree = station_tree(stations, ids)
    groups = spatial_groups(tree)
    poi_tree = cKDTree([[p["x"], p["y"]] for p in points])
    pairs = tree.sparse_distance_matrix(poi_tree, RADIUS, output_type="coo_matrix")
    weights = np.array([p["weight"] for p in points])[pairs.col]
    labels = np.array([SCENES.index(p["scene"]) for p in points])[pairs.col]
    matrix = np.zeros((len(ids), len(SCENES)))
    decay = np.exp(-0.5 * (pairs.data / SIGMA) ** 2)
    np.add.at(matrix, (pairs.row, labels), weights * decay)
    matrix /= np.maximum(matrix.sum(1, keepdims=True), 1e-12)
    return points, matrix, groups


def station_tree(stations, ids):
    sites = {s["id"]: s for s in stations}
    centers = np.array([[sites[i]["x"], sites[i]["y"]] for i in ids])
    return cKDTree(centers)


def spatial_groups(tree):
    graph = tree.sparse_distance_matrix(tree, GROUP_DISTANCE, output_type="coo_matrix")
    graph.data = (graph.data < GROUP_DISTANCE).astype(float)
    graph.eliminate_zeros()
    return connected_components(graph, directed=False)[1]


def aggregate_cells(points):
    cells = defaultdict(float)
    for p in points:
        a, b = p.pop("x"), p.pop("y")
        cells[int(a // GRID), int(b // GRID), p["district_id"], p["scene"]] += p[
            "weight"
        ]
    return [[*key, value] for key, value in cells.items()]
