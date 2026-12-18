
"""原有武汉市供需平衡结果的多尺度空间聚合。"""

import json
from collections import defaultdict

from rasterio.warp import transform_geom
from shapely import STRtree, make_valid
from shapely.geometry import shape, mapping
from shapely.ops import unary_union
from sqlalchemy import text

from app.services.supply_demand_service import RESULT_DIR


def project(geometry):
    """统一使用原模型的米制坐标系。"""
    return make_valid(shape(
        transform_geom("EPSG:4326", "EPSG:32650", geometry)
    ))


def load_regions(db):
    """只读获取行政区与街道边界。"""
    sql = """
        SELECT id, name, 'district' AS level,
               ST_AsGeoJSON(ST_Transform(geom, 4326), 12) AS geometry
        FROM public.wh_district

        UNION ALL

        SELECT id, name, 'street' AS level,
               ST_AsGeoJSON(ST_Transform(geom, 4326), 12) AS geometry
        FROM public."cWH_administration"
        WHERE fclass IN ('admin_level8', 'admin_level9')
          AND id NOT IN (63, 94)
    """

    districts, streets = [], []

    for row in db.execute(text(sql)).mappings():
        item = {
            "id": row["id"],
            "name": row["name"],
            "geometry": project(json.loads(row["geometry"]))
        }
        if row["level"] == "district":
            districts.append(item)
        else:
            streets.append(item)

    return districts, streets


def build_partition(districts, streets):
    """建立互斥统计范围，并保留未划分区域。"""
    regions = []
    assigned_city = shape({"type": "Polygon", "coordinates": []})

    # 按ID固定处理顺序，避免边界重叠重复统计。
    districts = sorted(districts, key=lambda x: x["id"])

    for district in districts:
        dg = district["geometry"].difference(assigned_city)
        assigned_city = assigned_city.union(dg)
        district["geometry"] = dg

    groups = defaultdict(list)

    for street in streets:
        sg = street["geometry"]

        district = max(
            districts,
            key=lambda d: sg.intersection(d["geometry"]).area
        )

        if sg.intersection(district["geometry"]).area > 0:
            groups[district["id"]].append(street)

    for district in districts:
        dg = district["geometry"]
        remaining = dg

        for street in sorted(
            groups[district["id"]],
            key=lambda x: x["id"]
        ):
            sg = remaining.intersection(street["geometry"])

            if sg.area <= 0:
                continue

            regions.append({
                "id": f"street_{street['id']}",
                "name": street["name"],
                "district_id": district["id"],
                "geometry": sg,
                "is_unassigned": False
            })

            remaining = remaining.difference(sg)

        if remaining.area > 0:
            regions.append({
                "id": f"unassigned_{district['id']}",
                "name": "未划分区域",
                "district_id": district["id"],
                "geometry": remaining,
                "is_unassigned": True
            })

    return regions


def empty_stats():
    return {
        "demand": 0.0,
        "evaluated_demand": 0.0,
        "supply": 0.0,
        "unmet_demand": 0.0,
        "population": 0.0,
        "land_area_m2": 0.0,
        "evaluated_area_m2": 0.0,
        "missing_area_m2": 0.0,
        "priority_area_m2": 0.0,
        "status_area_m2": defaultdict(float)
    }


def accumulate(stats, props, weight):
    """累加原模型指标，不重新执行供需计算。"""
    area = props["area_m2"] * weight
    demand = props.get("demand")
    supply = props.get("supply")
    unmet = props.get("unmet_demand")

    stats["land_area_m2"] += area
    stats["status_area_m2"][props["status"]] += area

    if props.get("grid_population") is not None:
        stats["population"] += props["grid_population"] * weight

    if demand is not None:
        stats["demand"] += demand * weight

    if demand is not None and supply is not None:
        stats["evaluated_demand"] += demand * weight
        stats["supply"] += supply * weight
        stats["evaluated_area_m2"] += area

        if unmet is not None:
            stats["unmet_demand"] += unmet * weight
    else:
        stats["missing_area_m2"] += area

    if props.get("is_priority"):
        stats["priority_area_m2"] += area


def finalize(stats):
    demand = stats["evaluated_demand"]
    area = stats["land_area_m2"]

    return {
        **stats,
        "ratio": stats["supply"] / demand if demand > 0 else None,
        "evaluation_coverage": (
            stats["evaluated_area_m2"] / area if area > 0 else None
        ),
        "status_area_m2": dict(stats["status_area_m2"])
    }


def merge_stats(target, source):
    for key in target:
        if key == "status_area_m2":
            for status, area in source[key].items():
                target[key][status] += area
        else:
            target[key] += source[key]


def aggregate(db, task_id):
    """从已有全域任务生成行政区及街道统计。"""
    result_path = RESULT_DIR / f"{task_id}.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))

    if result["parameters"]["district_id"] != 0:
        raise ValueError("仅支持武汉全域计算结果")

    districts, streets = load_regions(db)
    regions = build_partition(districts, streets)

    geometries = [r["geometry"] for r in regions]
    tree = STRtree(geometries)

    street_stats = [empty_stats() for _ in regions]
    district_stats = {d["id"]: empty_stats() for d in districts}
    city_stats = empty_stats()
    outside_stats = empty_stats()

    for feature in result["geojson"]["features"]:
        props = feature["properties"]

        # 跳过纯水域网格。
        if props.get("area_m2", 0) <= 0:
            continue

        grid = project(feature["geometry"])

        if grid.area <= 0:
            raise ValueError("发现无效陆地网格")

        accumulate(city_stats, props, 1.0)

        remaining = 1.0

        for index in sorted(tree.query(grid, predicate="intersects")):
            area = grid.intersection(geometries[index]).area

            if area <= 0:
                continue

            weight = min(remaining, area / grid.area)

            if weight > 0:
                accumulate(street_stats[index], props, weight)
                remaining -= weight

        # 保留行政区边界之外的原模型结果。
        if remaining > 0:
            accumulate(outside_stats, props, remaining)

    street_features = []

    for region, stats in zip(regions, street_stats):
        merge_stats(district_stats[region["district_id"]], stats)

        geometry = transform_geom(
            "EPSG:32650", "EPSG:4326",
            mapping(region["geometry"])
        )

        street_features.append({
            "type": "Feature",
            "geometry": geometry,
            "properties": {
                **{k: v for k, v in region.items() if k != "geometry"},
                **finalize(stats)
            }
        })

    district_features = []

    for district in districts:
        district_features.append({
            "type": "Feature",
            "geometry": transform_geom(
                "EPSG:32650", "EPSG:4326",
                mapping(district["geometry"])
            ),
            "properties": {
                "id": district["id"],
                "name": district["name"],
                **finalize(district_stats[district["id"]])
            }
        })

    return {
        "task_id": task_id,
        "method": "land_area_weighted_aggregation",
        "city": finalize(city_stats),
        "outside_districts": finalize(outside_stats),
        "districts": {
            "type": "FeatureCollection",
            "features": district_features
        },
        "streets": {
            "type": "FeatureCollection",
            "features": street_features
        }
    }
from threading import Lock
from uuid import uuid4
import re

CACHE_LOCK = Lock()
CACHE_VERSION = "v1"


def get_regional_result(db, task_id, refresh=False):
    if not re.fullmatch(r"[0-9a-f]{32}", task_id):
        raise ValueError("无效任务ID")

    source = RESULT_DIR / f"{task_id}.json"

    if not source.is_file():
        raise FileNotFoundError("原始分析结果不存在")

    cache = RESULT_DIR / (
        f"{task_id}.regional.{CACHE_VERSION}.json"
    )

    with CACHE_LOCK:
        if (
            not refresh
            and cache.is_file()
            and cache.stat().st_mtime_ns
            >= source.stat().st_mtime_ns
        ):
            return json.loads(
                cache.read_text(encoding="utf-8")
            )

        result = aggregate(db, task_id)

        temporary = cache.with_suffix(
            f".{uuid4().hex}.tmp"
        )

        temporary.write_text(
            json.dumps(result, ensure_ascii=False,
                       allow_nan=False),
            encoding="utf-8"
        )

        temporary.replace(cache)

        return result