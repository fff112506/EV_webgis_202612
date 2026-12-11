"""Directed road travel times and capacity-constrained charging allocation."""

from collections import defaultdict

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import dijkstra
from shapely import STRtree, from_wkb, get_parts
from shapely.geometry import LineString, Point


def road_connections(roads, origins, stations, water, limit_minutes):
    segments, access_segments, access_ids = [], [], []
    for road in roads:
        geometry = from_wkb(bytes(road["wkb"]))
        for line in geometry.geoms:
            coords = [(round(x, 2), round(y, 2)) for x, y in line.coords]
            for start, end in zip(coords, coords[1:]):
                if start == end:
                    continue
                segment = LineString((start, end))
                if road["fclass"] not in {"motorway", "motorway_link"}:
                    access_ids.append(len(segments))
                    access_segments.append(segment)
                # Posted limits approximate free-flow speeds and are not traffic observations.
                speed = road["maxspeed"]
                segments.append(
                    (
                        start,
                        end,
                        segment,
                        speed if speed and speed > 0 else 25,
                        road["oneway"],
                    )
                )

    tree = STRtree(access_segments)
    water_parts = get_parts(water)
    water_tree = STRtree(water_parts)
    cuts = defaultdict(list)

    def snap(row):
        point = Point(row["x"], row["y"])
        candidates = tree.query(point, predicate="dwithin", distance=250)
        for index in sorted(
            candidates, key=lambda i: (point.distance(access_segments[i]), i)
        ):
            segment = access_segments[index]
            offset = segment.project(point)
            projected = segment.interpolate(offset)
            distance = point.distance(projected)
            if distance:
                connector = LineString((point, projected))
                if any(
                    connector.relate_pattern(water_parts[i], "T********")
                    for i in water_tree.query(connector, predicate="intersects")
                ):
                    continue
            segment_id = access_ids[index]
            node = (segment_id, round(offset, 4))
            cuts[segment_id].append((offset, node))
            return node, distance * 0.06 / 15
        return None

    origin_access = [snap(row) for row in origins]
    station_access = [snap(row) for row in stations]
    node_ids, reverse = {}, {}
    for index, (start, end, segment, speed, oneway) in enumerate(segments):
        points = [(0.0, start), *sorted(cuts.get(index, ())), (segment.length, end)]
        for (left, first), (right, second) in zip(points, points[1:]):
            a = node_ids.setdefault(first, len(node_ids))
            b = node_ids.setdefault(second, len(node_ids))
            if a == b:
                continue
            minutes = (right - left) * 0.06 / speed
            if oneway != "T":
                reverse[b, a] = min(minutes, reverse.get((b, a), minutes))
            if oneway != "F":
                reverse[a, b] = min(minutes, reverse.get((a, b), minutes))

    connections = [[] for _ in origins]
    snapped_origins = [
        (i, *access) for i, access in enumerate(origin_access) if access is not None
    ]
    snapped_stations = [
        (i, *access) for i, access in enumerate(station_access) if access is not None
    ]
    if snapped_origins and snapped_stations:
        rows, columns = zip(*reverse)
        network = csr_matrix(
            (list(reverse.values()), (rows, columns)),
            shape=(len(node_ids), len(node_ids)),
        )
        origin_ids, origin_nodes, access_times = zip(*snapped_origins)
        origin_nodes = [node_ids[node] for node in origin_nodes]
        # Keep the dense distance workspace bounded while traversing the sparse network.
        batch_size = max(1, min(32, 4_000_000 // len(node_ids)))
        for start in range(0, len(snapped_stations), batch_size):
            batch = snapped_stations[start : start + batch_size]
            distances = dijkstra(
                network,
                indices=[node_ids[node] for _, node, _ in batch],
                limit=limit_minutes,
            )[:, origin_nodes]
            for (station, _, connector), times in zip(batch, distances):
                totals = times + access_times + connector
                for origin in np.flatnonzero(totals <= limit_minutes):
                    connections[origin_ids[origin]].append(
                        (station, float(totals[origin]))
                    )
    return (
        connections,
        [access is not None for access in origin_access],
        [access is not None for access in station_access],
    )


def allocate_capacity(demands, connections, station_count, capacity):
    served = np.zeros(len(demands))
    used = np.zeros(station_count)
    allocations = [[] for _ in demands]
    edges = [
        (origin, station, minutes)
        for origin, routes in enumerate(connections)
        if demands[origin] > 0
        for station, minutes in routes
    ]
    if not edges:
        return served, used, allocations

    origin_ids, station_ids, times = map(np.asarray, zip(*edges))
    origin_ids = origin_ids.astype(int)
    station_ids = station_ids.astype(int)
    columns = np.arange(len(edges))
    constraints = coo_matrix(
        (
            np.ones(2 * len(edges)),
            (np.r_[origin_ids, station_ids + len(demands)], np.tile(columns, 2)),
        ),
        shape=(len(demands) + station_count, len(edges)),
    ).tocsr()
    limits = np.r_[demands, np.full(station_count, capacity)]
    ones = np.ones(len(edges))
    maximum = linprog(-ones, A_ub=constraints, b_ub=limits, method="highs")
    if not maximum.success:
        raise ValueError("未能求得充电需求的最大可分配量")
    closest = linprog(
        times,
        A_ub=constraints,
        b_ub=limits,
        A_eq=csr_matrix(ones.reshape(1, -1)),
        b_eq=[-maximum.fun],
        method="highs",
    )
    if not closest.success:
        raise ValueError("未能求得最大服务量下的出行时间分配")
    np.add.at(served, origin_ids, closest.x)
    np.add.at(used, station_ids, closest.x)
    for index in np.flatnonzero(closest.x > 0):
        origin, station, minutes = edges[index]
        allocations[origin].append((station, minutes, float(closest.x[index])))
    return served, used, allocations
