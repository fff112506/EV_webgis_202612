"""Directed, inbound service areas over the published PostGIS road source."""

from dataclasses import dataclass
from threading import Lock
from time import monotonic

import networkx as nx
from fastapi import HTTPException
from shapely import STRtree, from_wkb, reverse, union_all
from shapely.geometry import LineString, Point
from shapely.ops import substring
from sqlalchemy import text

from app.core.config import get_settings


@dataclass
class RoadNetwork:
    graph: nx.MultiDiGraph
    lines: list
    directions: list
    speeds: list
    tree: STRtree


_cache = {}
_cache_lock = Lock()


def _node(coordinate):
    return tuple(coordinate[:2])


def build_network(rows) -> RoadNetwork:
    graph = nx.MultiDiGraph()
    lines, directions, speeds = [], [], []
    invalid = 0
    for row in rows:
        line = from_wkb(bytes(row["geometry"]))
        direction = str(row["oneway"] or "").upper()
        speed = float(row["maxspeed"] or 0)
        if direction not in ("B", "F", "T") or speed <= 0:
            invalid += 1
            continue
        if line.is_empty or line.length <= 0:
            continue
        index = len(lines)
        lines.append(line)
        directions.append(direction)
        speeds.append(speed)
        # Reverse travel direction: find origins that can reach the station.
        oriented_lines = []
        if direction in ("B", "T"):
            oriented_lines.append(line)
        if direction in ("B", "F"):
            oriented_lines.append(reverse(line))
        for oriented in oriented_lines:
            graph.add_edge(
                _node(oriented.coords[0]), _node(oriented.coords[-1]),
                key=index, geometry=oriented, distance=oriented.length,
                time=oriented.length * 0.06 / speed,
            )
    if invalid:
        raise HTTPException(503, f"路网有 {invalid} 条道路缺少有效方向或限速，请先检查数据")
    if not lines:
        raise HTTPException(503, "cWH_road 中没有可用于分析的道路")
    return RoadNetwork(graph, lines, directions, speeds, STRtree(lines))


def get_network(db) -> RoadNetwork:
    settings = get_settings()
    cache_key = db.get_bind().url.render_as_string(hide_password=True)
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and monotonic() - cached[0] < settings.coverage_network_cache_seconds:
            return cached[1]
        rows = db.execute(text('''
            SELECT id, oneway, maxspeed,
                   ST_AsBinary(ST_Transform(parts.geom, 4547)) AS geometry
            FROM public."cWH_road" r
            CROSS JOIN LATERAL ST_Dump(r.geom) AS parts
            WHERE r.geom IS NOT NULL AND NOT ST_IsEmpty(r.geom)
        ''')).mappings().all()
        network = build_network(rows)
        _cache[cache_key] = (monotonic(), network)
        return network


def network_generation(network=None):
    """Identify the in-process road snapshot while its configured TTL is valid."""
    with _cache_lock:
        for loaded, graph in _cache.values():
            if (network is None or network is graph) and monotonic()-loaded < get_settings().coverage_network_cache_seconds:
                return loaded
    return None


def reachable_coverage(network, stations, cutoff, weight, *, snap_tolerance,
                       connector_speed, road_buffer, working_graph=None, demand=None, check=lambda: None):
    """Include partial edges; snapping and access connectors consume the budget."""
    # A multi-site request can reuse its own copy. Never mutate the cached graph.
    graph = network.graph.copy() if working_graph is None else working_graph
    origin = "coverage-origin"
    if origin in graph:
        graph.remove_node(origin)
    graph.add_node(origin)
    pieces, warnings = [], []
    snapped_count = 0

    def add_seed(node, cost):
        edge_data = graph.get_edge_data(origin, node) or {}
        previous = edge_data.get("seed", {}).get(weight)
        if cost <= cutoff and (previous is None or cost < previous):
            graph.add_edge(origin, node, key="seed", **{weight: cost})

    seeds = {}
    for station in stations:
        check()
        point = Point(station["x"], station["y"])
        index = int(network.tree.nearest(point))
        line = network.lines[index]
        snap = line.interpolate(line.project(point))
        offset = point.distance(snap)
        if offset > snap_tolerance:
            warnings.append(f"站点 {station['id']} 距最近道路 {offset:.0f} 米，超过吸附容差，已跳过")
            continue
        connector_cost = offset if weight == "distance" else offset * 0.06 / connector_speed
        if connector_cost > cutoff:
            warnings.append(f"站点 {station['id']} 的接入道路成本超过分析阈值，已跳过")
            continue
        snapped_count += 1
        if offset > 0:
            pieces.append(LineString([point, snap]))
        seeds.setdefault(index, []).append((line.project(snap), connector_cost))
        direction = network.directions[index]
        oriented_lines = []
        if direction in ("B", "T"):
            oriented_lines.append(line)
        if direction in ("B", "F"):
            oriented_lines.append(reverse(line))
        factor = 1 if weight == "distance" else 0.06 / network.speeds[index]
        for oriented in oriented_lines:
            position = oriented.project(snap)
            end = min(oriented.length, position + (cutoff - connector_cost) / factor)
            pieces.append(substring(oriented, position, end))
            add_seed(_node(oriented.coords[-1]),
                     connector_cost + (oriented.length - position) * factor)
            if position < 1e-7:
                add_seed(_node(oriented.coords[0]), connector_cost)

    def edge_cost(_source, _target, edges):
        check()
        return min(edge[weight] for edge in edges.values())

    distances = nx.single_source_dijkstra_path_length(
        graph, origin, cutoff=cutoff, weight=edge_cost,
    )
    for node, cost in distances.items():
        check()
        if node == origin:
            continue
        for _, _, edge in network.graph.out_edges(node, data=True):
            remaining = cutoff - cost
            if remaining > 0:
                ratio = min(1.0, remaining / edge[weight])
                pieces.append(substring(edge["geometry"], 0, ratio, normalized=True))

    # A road-corridor approximation, not an interpolated isochrone or convex hull.
    flags = []
    for point in demand or []:
        check()
        index = int(network.tree.nearest(point))
        line = network.lines[index]
        position = line.project(point)
        offset = point.distance(line.interpolate(position))
        if offset > snap_tolerance:
            flags.append(None)
            continue
        factor = 1 if weight == "distance" else .06 / network.speeds[index]
        connector = offset if weight == "distance" else offset*.06/connector_speed
        costs = []
        direction = network.directions[index]
        if direction in ("B","F"):
            costs.append(distances.get(_node(line.coords[-1]),float("inf"))+(line.length-position)*factor)
            costs.extend(cost+(p-position)*factor for p,cost in seeds.get(index,()) if p>=position)
        if direction in ("B","T"):
            costs.append(distances.get(_node(line.coords[0]),float("inf"))+position*factor)
            costs.extend(cost+(position-p)*factor for p,cost in seeds.get(index,()) if p<=position)
        flags.append(connector+min(costs)<=cutoff)
    coverage = union_all(pieces).buffer(road_buffer) if pieces else union_all([])
    return coverage, {
        **({"flags":flags} if demand is not None else {}),
        "snapped_station_count": snapped_count,
        "skipped_station_count": len(stations) - snapped_count,
        "road_count": len(network.lines),
        "road_buffer_meter": road_buffer,
        "snap_tolerance_meter": snap_tolerance,
        "connector_speed_kmh": connector_speed,
        "direction": "towards_station",
        "coverage_method": "reachable_road_buffer",
        "warnings": warnings,
    }
