"""Conserved origin demand, allocated to destinations; all shares are scenarios."""

import math
import re
from collections import Counter

from scipy.spatial import cKDTree
from shapely import STRtree, from_wkb
from shapely.geometry import Point
from sqlalchemy import text

MODEL_VERSION = "activity-conserved-demand-v1"
CATEGORIES = ("residential", "work", "leisure", "services")
PRESETS = {
    "weekday": dict(residential=0.4, work=0.4, leisure=0.1, services=0.1),
    "weekend": dict(residential=0.4, work=0.05, leisure=0.4, services=0.15),
}
PRESETS["weekly_average"] = {
    k: (5 * PRESETS["weekday"][k] + 2 * PRESETS["weekend"][k]) / 7 for k in CATEGORIES
}


def category(kind):
    # Parking and chargers are supporting facilities, not additional visitors.
    if any(w in kind for w in ("停车", "充电", "出入口", "住宅小区")):
        return None
    if any(w in kind for w in ("写字楼", "产业园", "公司企业")):
        return "work"
    if any(w in kind for w in ("购物服务", "餐饮服务", "体育休闲", "风景名胜")):
        return "leisure"
    if any(
        w in kind
        for w in ("医疗保健", "政府机构", "火车站", "长途汽车站", "机场", "客运港")
    ):
        return "services"
    return None


def prepare_destinations(rows, cells):
    """Unique land ownership; mall children suppressed; 100m category proxies."""
    shapes = [from_wkb(bytes(c["land_wkb"])) for c in cells]
    tree = STRtree(shapes)
    seen, records, excluded = set(), [], Counter()
    for row in rows:
        kind = row["poi_type"] or ""
        group = category(kind)
        if not group:
            excluded["parking" if "停车" in kind else "other"] += 1
            continue
        x, y = row["x"], row["y"]
        if x is None or y is None or not (math.isfinite(x) and math.isfinite(y)):
            excluded["invalid_location"] += 1
            continue
        key = (re.sub(r"\s+", "", row["poi_name"] or "").casefold(), round(x), round(y))
        if key in seen:
            excluded["duplicate"] += 1
            continue
        seen.add(key)
        point = Point(x, y)
        matches = sorted(
            int(i) for i in tree.query(point) if shapes[int(i)].covers(point)
        )
        if not matches:
            excluded["outside_land"] += 1
            continue
        records.append(
            dict(x=x, y=y, category=group, cell=matches[0], mall="商场" in kind)
        )
    malls = [r for r in records if r["mall"]]
    mall_tree = cKDTree([(r["x"], r["y"]) for r in malls]) if malls else None
    proxies = {}
    for r in records:
        if r["category"] == "leisure" and not r["mall"] and mall_tree is not None:
            if mall_tree.query([r["x"], r["y"]])[0] <= 200:
                excluded["near_mall_child_proxy"] += 1
                continue
        key = (r["category"], math.floor(r["x"] / 100), math.floor(r["y"] / 100))
        # Stable input id order determines the representative; each proxy counts once.
        if key not in proxies:
            proxies[key] = {**r, "attraction": 1.0}
        else:
            excluded["same_category_100m_proxy"] += 1
    return list(proxies.values()), dict(excluded)


def allocate(origins, destinations, shares, radius, beta):
    """Allocate each origin budget once. No destination => retain at origin."""
    parts = [{k: 0.0 for k in CATEGORIES} for _ in origins]
    fallback = [0.0 for _ in origins]
    by_kind = {
        k: [d for d in destinations if d["category"] == k] for k in CATEGORIES[1:]
    }
    trees = {
        k: cKDTree([(d["x"], d["y"]) for d in ds]) if ds else None
        for k, ds in by_kind.items()
    }
    for i, origin in enumerate(origins):
        budget = origin["budget"]
        if budget is None:
            continue
        parts[i]["residential"] += budget * shares["residential"]
        for k in CATEGORIES[1:]:
            amount = budget * shares[k]
            ids = (
                trees[k].query_ball_point([origin["x"], origin["y"]], radius)
                if trees[k]
                else []
            )
            if not ids:
                parts[i]["residential"] += amount
                fallback[i] += amount
                continue
            ds = by_kind[k]
            weights = [
                ds[j]["attraction"]
                / max(
                    250, math.hypot(origin["x"] - ds[j]["x"], origin["y"] - ds[j]["y"])
                )
                ** beta
                for j in ids
            ]
            total = sum(weights)
            for j, weight in zip(ids, weights):
                parts[ds[j]["cell"]][k] += amount * weight / total
    return parts, fallback


def activity_demand(db, district_id, cells, populations, request, buffer_m=0, boundary=None):
    rows = (
        db.execute(
            text("""
        WITH scope AS MATERIALIZED (
            SELECT ST_Transform(ST_Buffer(COALESCE(ST_GeomFromWKB(:boundary,32650),
                (SELECT ST_Transform(ST_MakeValid(geom),32650)
                 FROM public.wh_district WHERE id=:district)),:buffer),4326) AS geom
        )
        SELECT p.id,p.poi_name,p.poi_type,
            ST_X(ST_Transform(p.geom,32650)) AS x,
            ST_Y(ST_Transform(p.geom,32650)) AS y
        FROM public.charging_demand p CROSS JOIN scope d
        WHERE p.geom IS NOT NULL AND NOT ST_IsEmpty(p.geom)
            AND ST_Intersects(p.geom,d.geom)
        ORDER BY p.id
    """),
            {"boundary": boundary, "district": district_id, "buffer": buffer_m},
        )
        .mappings()
        .all()
    )
    destinations, excluded = prepare_destinations(rows, cells)
    shares = (
        request.activity_shares.model_dump()
        if request.activity_shares
        else PRESETS[request.activity_scenario]
    )
    origins = [
        dict(
            x=c["x"],
            y=c["y"],
            budget=(
                None
                if p is None
                else p
                * request.ev_per_person
                * request.charges_per_vehicle_day
                * (1 - request.internal_charging_share)
            ),
        )
        for c, p in zip(cells, populations)
    ]
    parts, fallback = allocate(
        origins,
        destinations,
        shares,
        request.activity_radius_m,
        request.activity_distance_beta,
    )
    counts = [Counter() for _ in cells]
    for d in destinations:
        counts[d["cell"]][d["category"]] += 1
    details = {}
    for i, c in enumerate(cells):
        known = sum(parts[i].values())
        details[(c["i"], c["j"])] = dict(
            **{f"demand_{k}": parts[i][k] for k in CATEGORIES},
            demand=known if populations[i] is not None else None,
            allocated_known_demand=known,
            demand_complete=populations[i] is not None,
            retained_at_origin=fallback[i],
            activity_poi_counts=dict(counts[i]),
        )
    origin_total = sum(o["budget"] or 0 for o in origins)
    allocated_total = sum(sum(p.values()) for p in parts)
    return details, dict(
        version=MODEL_VERSION,
        shares=shares,
        scenario=request.activity_scenario,
        source="public.charging_demand",
        source_poi_count=len(rows),
        destination_proxy_count=len(destinations),
        excluded_poi_counts=excluded,
        category_counts=dict(Counter(d["category"] for d in destinations)),
        origin_public_demand=origin_total,
        allocated_known_demand=allocated_total,
        conservation_error=allocated_total - origin_total,
        retained_at_origin=sum(fallback),
        missing_population_grid_count=sum(p is None for p in populations),
        allocated_to_missing_population_grids=sum(
            sum(parts[i].values()) for i, p in enumerate(populations) if p is None
        ),
        radius_m=request.activity_radius_m,
        distance_beta=request.activity_distance_beta,
        time_basis="calendar_day_average_no_extra_5_over_7",
        scope_policy=("wuhan_citywide" if district_id == 0 else
                      "district_and_surrounding_buffer" if buffer_m else
                      "origins_and_destinations_within_selected_district_only"),
        scope_buffer_m=buffer_m,
        attraction_basis="equal_100m_category_proxies_no_observed_visits",
        observed=False,
    )
