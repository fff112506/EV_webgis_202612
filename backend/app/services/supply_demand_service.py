"""Commute model using imported population rasters or an explicit building proxy."""

import json
import math
import re
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from shapely import STRtree, from_wkb, prepare
from shapely.geometry import Point
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.supply_demand import SupplyDemandRequest
from app.services.activity_demand import activity_demand
from app.services.charging_network import allocate_capacity, road_connections
from app.services.population_service import raster_population
from app.services.residential_service import residential_context
from app.services.supply_demand_geometry import analysis_cells
from app.services.supply_demand_preview import save_city_preview
from app.services.water_service import city_water_mask, get_water_mask

RESULT_DIR = Path(__file__).resolve().parents[2] / "data" / "supply_demand_results"
CAPACITIES = {"reduced": 70, "conservative": 90, "baseline": 110, "optimistic": 130}
MAX_CELLS = 4000
COMPETITION_BUFFER_M = 3000
OUTSIDE_GRID_OFFSET = 100000


def balance_status(demand: float | None, supply: float) -> tuple[float | None, str]:
    if demand is None:
        return None, "missing_demand"
    if demand <= 0:
        return None, "zero_demand"
    ratio = supply / demand
    if supply <= 0:
        return ratio, "no_supply"
    return ratio, "insufficient" if ratio < 1 else "sufficient"


PRIORITY_STATUSES = {"high_insufficient", "high_no_supply"}


def classify_residential(demand, supply, grid_size, threshold):
    """Separate need intensity from access. A zero ratio alone is not a priority."""
    ratio, raw_status = balance_status(demand, supply)
    if demand is None or demand <= 0:
        return (
            ratio,
            raw_status,
            "missing" if demand is None else "zero",
            None if demand is None else 0.0,
        )
    # Use the full square as the reference, so thin shoreline/administrative
    # fragments do not acquire extreme density from a few raster pixel centres.
    density = demand / (grid_size * grid_size / 1_000_000)
    level = "high" if density >= threshold else "low"
    if level == "low":
        status = "low_sufficient" if ratio >= 1 else "low_insufficient"
    else:
        status = (
            "high_no_supply"
            if supply <= 0
            else "high_insufficient"
            if ratio < 1
            else "high_sufficient"
        )
    return ratio, status, level, density


def select_stations(rows):
    """POI candidates only; public access cannot be certified from POI labels."""
    result, seen = [], set()
    for row in rows:
        kind = row["poi_type"] or ""
        name = row["poi_name"] or ""
        if "充电站" not in kind or any(
            word in kind + name for word in ("专用", "私人", "换电", "内部", "私有")
        ):
            continue
        if row["lng_wgs84"] is None or row["lat_wgs84"] is None:
            continue
        key = (
            re.sub(r"\s+", "", name).casefold(),
            round(row["lng_wgs84"], 5),
            round(row["lat_wgs84"], 5),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def get_regions(db: Session):
    return [
        dict(r)
        for r in db.execute(
            text("""
        WITH regions AS (
            SELECT id, name, round((ST_Area(geom::geography)/1000000)::numeric, 2) AS area_km2,
                ST_Transform(ST_MakeValid(geom),32650) AS projected
            FROM public.wh_district WHERE geom IS NOT NULL
        )
        SELECT id, name, area_km2,
            CASE WHEN (floor(ST_XMax(projected)/500)-floor(ST_XMin(projected)/500)+1)
                    * (floor(ST_YMax(projected)/500)-floor(ST_YMin(projected)/500)+1)
                    <= :max_cells THEN 500 ELSE 1000 END AS recommended_grid_size
        FROM regions ORDER BY area_km2, id
    """),
            {"max_cells": MAX_CELLS},
        ).mappings()
    ]


def analyze(db: Session, request: SupplyDemandRequest, task_id: str | None = None,
            report_stage: Callable[[str], None] | None = None):
    # UTM 50N provides metre units for Wuhan.
    citywide = request.district_id == 0
    db.execute(text("SET LOCAL statement_timeout = '90000'"))
    region = db.execute(text("""
        SELECT id,name, ST_AsBinary(ST_Transform(ST_MakeValid(geom),32650)) AS boundary
        FROM public.wh_district WHERE id=:district AND geom IS NOT NULL
        UNION ALL
        SELECT 0, '武汉全域',
            ST_AsBinary(ST_UnaryUnion(ST_Collect(ST_Transform(ST_MakeValid(geom),32650))))
        FROM public.wh_district WHERE :district=0 AND geom IS NOT NULL
        HAVING count(*) > 0
    """), {"district": request.district_id}).mappings().first()
    if region is None:
        raise ValueError("所选行政区不存在或缺少边界")
    size = request.grid_size
    boundary = bytes(region["boundary"])
    region_shape = from_wkb(boundary)
    xmin, ymin, xmax, ymax = region_shape.bounds
    bounding_cells = (math.floor(xmax / size) - math.floor(xmin / size) + 1) * (
        math.floor(ymax / size) - math.floor(ymin / size) + 1
    )
    if not citywide and bounding_cells > MAX_CELLS:
        raise ValueError("本版最多计算4000个区级包围框网格，请选择更大网格")
    competition_buffer = 0 if citywide else COMPETITION_BUFFER_M
    road_buffer = 2 * COMPETITION_BUFFER_M
    params = {"boundary": boundary, "buffer": competition_buffer, "road_buffer": road_buffer}
    if report_stage:
        report_stage("grid")
    water_mask = (city_water_mask(db, region_shape) if citywide
                  else get_water_mask(db, request.district_id, competition_buffer))
    water_shape = from_wkb(water_mask["wkb"])
    cells = analysis_cells(db, region_shape, water_shape, size, competition_buffer, OUTSIDE_GRID_OFFSET)
    visible_cells = [cell for cell in cells if cell["visible"]]
    visible_land_cells = [cell for cell in visible_cells if cell["area_m2"] > 0]
    buildings, residential, tree = [], [], None
    land_cells = [cell for cell in cells if cell["area_m2"] > 0]
    population_source, population_values = None, {}
    if report_stage:
        report_stage("demand")
    if request.population_method == "raster":
        population_source, population_values = raster_population(
            db,
            land_cells,
            request.population_source_id,
            include_circles=False,
        )
    else:
        buildings = (
            db.execute(
                text("""
            WITH region AS MATERIALIZED (
                SELECT ST_Transform(ST_Buffer(ST_GeomFromWKB(:boundary,32650),:buffer),4326) AS geom
            )
            SELECT ST_AsBinary(ST_Transform(ST_MakeValid(b.geom),32650)) AS wkb
            FROM public."cWH_buildings" b,region r
            WHERE b.type IN ('apartments','residential','house','dormitory','detached')
              AND ST_Intersects(b.geom,r.geom) AND NOT ST_IsEmpty(b.geom)
        """),
                params,
            )
            .mappings()
            .all()
        )
        if not buildings:
            raise ValueError("所选区域周边没有可识别的住宅建筑，不能将缺失需求填为零")
        residential = [from_wkb(bytes(r["wkb"])) for r in buildings]
        tree = STRtree(residential)
    prepare(water_shape)
    candidates = (
        db.execute(
            text("""
        WITH region AS MATERIALIZED (
            SELECT ST_Transform(ST_Buffer(ST_GeomFromWKB(:boundary,32650),:buffer),4326) AS geom
        )
        SELECT p.id,p.poi_name,p.poi_type,p.lng_wgs84,p.lat_wgs84,
            ST_X(ST_Transform(p.geom,32650)) AS x,
            ST_Y(ST_Transform(p.geom,32650)) AS y
        FROM public.charging_poi p,region r
        WHERE ST_Intersects(p.geom,r.geom) AND NOT ST_IsEmpty(p.geom)
        ORDER BY p.id
    """),
            params,
        )
        .mappings()
        .all()
    )
    selected_candidates = select_stations(candidates)
    stations = [
        r for r in selected_candidates if not water_shape.covers(Point(r["x"], r["y"]))
    ]
    capacity = (
        request.custom_capacity_per_station_day or CAPACITIES[request.capacity_scenario]
    )
    if citywide:
        residential_stats, residential_metadata = {}, None
        residential_geojson = None
    else:
        residential_stats, residential_metadata, residential_geojson = residential_context(
            db, request.district_id, visible_land_cells
        )
    activity_details, activity_model = {}, None
    population_inputs = {}
    for cell in land_cells:
        key = (cell["i"], cell["j"])
        if population_source:
            entry = population_values[(*key, "grid")]
            population_inputs[key] = (entry["population"], None, entry["valid_pixels"])
        else:
            land = from_wkb(bytes(cell["land_wkb"]))
            footprint = sum(residential[int(i)].intersection(land).area for i in tree.query(land))
            population = footprint * request.persons_per_footprint_m2 if footprint > 0 else None
            population_inputs[key] = (population, footprint, None)
    if request.demand_model == "activity":
        activity_details, activity_model = activity_demand(
            db, request.district_id, land_cells,
            [population_inputs[(c["i"], c["j"])][0] for c in land_cells],
            request, buffer_m=competition_buffer, boundary=boundary,
        )
    if report_stage:
        report_stage("routing")
    roads = db.execute(text("""
        WITH scope AS MATERIALIZED (
            SELECT ST_Transform(ST_Buffer(ST_GeomFromWKB(:boundary,32650),:road_buffer),4326) AS geom
        )
        SELECT r.fclass,r.oneway,r.maxspeed,
            ST_AsBinary(ST_Transform(ST_Force2D(r.geom),32650)) AS wkb
        FROM public."cWH_road" r,scope
        WHERE ST_Intersects(r.geom,scope.geom)
        ORDER BY r.id
    """), params).mappings().all()
    connections, origin_access, station_access = road_connections(
        roads, land_cells, stations, water_shape, request.drive_time_minutes
    )
    demands = []
    for cell in land_cells:
        key = (cell["i"], cell["j"])
        if activity_model:
            demands.append(activity_details[key]["allocated_known_demand"])
        else:
            demands.append((population_inputs[key][0] or 0) * request.ev_per_person
                           * request.charges_per_vehicle_day * 5 / 7
                           * (1 - request.internal_charging_share))
    if report_stage:
        report_stage("allocation")
    served, station_used, allocations = allocate_capacity(
        demands, connections, len(stations), capacity
    )
    land_indices = {(cell["i"], cell["j"]): i for i, cell in enumerate(land_cells)}
    visible_indices = [index for index, cell in enumerate(land_cells) if cell["visible"]]
    if activity_model:
        activity_model["selected_district_allocated_known_demand"] = sum(
            demands[index] for index in visible_indices
        )
    network_warnings = [
        "先最大化分配次数，再最小化按次数加权的驾车时间。区内外网格共享各站的容量上限，单站70/90/110/130次/天为情景参数。",
        "驾车时间按本地有向道路和限速估算，缺失限速用25 km/h。网格和站点在250米内接入道路，接入线避开水域。拥堵、禁转和真实入口尚未建模。",
        ("全域由现有13个区级边界合并，所有网格统一竞争站点容量。市界外需求和候选站未纳入。"
         if citywide else "区外3公里内人口和候选站参与分配，地图和区级指标仅统计所选区。范围以外的出行与站点竞争可能遗漏。"),
    ]
    features, water_features, counts, areas = [], [], {}, {}
    for cell in visible_cells:
        if cell["water_geometry"] is not None:
            water_features.append(
                {
                    "type": "Feature",
                    "geometry": json.loads(cell["water_geometry"]),
                    "properties": {
                        "id": f"{cell['i']}_{cell['j']}",
                        "status": "water",
                        "water_area_m2": cell["water_area_m2"],
                    },
                }
            )
        if cell["area_m2"] <= 0:
            features.append(
                {
                    "type": "Feature",
                    "geometry": json.loads(cell["geometry"]),
                    "properties": {
                        "id": f"{cell['i']}_{cell['j']}",
                        "status": "water",
                        "area_m2": 0,
                        "total_area_m2": cell["total_area_m2"],
                        "water_area_m2": cell["water_area_m2"],
                        "demand": None,
                        "supply": None,
                        "ratio": None,
                        "station_count": None,
                        "capacity_total": None,
                        "nearest_station_m": None,
                        "residential_footprint_m2": None,
                        "estimated_population": None,
                        "grid_population": None,
                        "population_valid_pixels": None,
                        "demand_level": "water",
                        "demand_density": None,
                        "is_priority": False,
                        "unmet_demand": None,
                    },
                }
            )
            continue
        key = (cell["i"], cell["j"])
        population, footprint, valid_pixels = population_inputs[key]
        demand = (
            population * request.ev_per_person * request.charges_per_vehicle_day * 5 / 7
            if population is not None
            else None
        )
        total_demand = demand
        demand = (
            total_demand * (1 - request.internal_charging_share)
            if total_demand is not None
            else None
        )
        activity = activity_details.get((cell["i"], cell["j"]))
        if activity is not None:
            total_demand = (
                population * request.ev_per_person * request.charges_per_vehicle_day
                if population is not None
                else None
            )
            demand = activity["demand"]
        index = land_indices[key]
        routes = connections[index]
        supply = min(float(served[index]), demands[index])
        if demands[index] - supply <= 1e-7:
            supply = demands[index]
        ratio, status, demand_level, demand_density = classify_residential(
            demand, supply, size, request.high_demand_threshold_per_km2
        )
        service_status = status
        if demand is not None and demand > 0:
            if not origin_access[index]:
                service_status = "missing_network"
                ratio, status = None, service_status
            elif not routes:
                service_status = "no_supply"
            elif supply < demand:
                service_status = "insufficient"
                if demand_level == "high":
                    status = "high_insufficient"
            else:
                service_status = "sufficient"
        counts[status] = counts.get(status, 0) + 1
        areas[status] = areas.get(status, 0) + cell["area_m2"]
        features.append(
            {
                "type": "Feature",
                "geometry": json.loads(cell["geometry"]),
                "properties": {
                    "id": f"{cell['i']}_{cell['j']}",
                    "area_m2": cell["area_m2"],
                    "total_area_m2": cell["total_area_m2"],
                    "water_area_m2": cell["water_area_m2"],
                    "demand": demand,
                    "total_resident_demand": total_demand,
                    "internal_charging_demand": total_demand
                    * request.internal_charging_share
                    if total_demand is not None
                    else None,
                    "residential": residential_stats.get((cell["i"], cell["j"])),
                    "supply": supply if origin_access[index] else None,
                    "ratio": ratio,
                    "status": status,
                    "service_status": service_status,
                    "demand_level": demand_level,
                    "demand_density": demand_density,
                    "is_priority": status in PRIORITY_STATUSES,
                    "unmet_demand": max(0, demand - supply)
                    if demand is not None and origin_access[index]
                    else None,
                    "station_count": len(routes) if origin_access[index] else None,
                    "stations_with_remaining_capacity": int(sum(
                        capacity - station_used[station] > 1e-7 for station, _ in routes
                    )) if origin_access[index] else None,
                    "station_allocations": [
                        {"station_id": stations[station]["id"], "minutes": minutes,
                         "sessions": sessions}
                        for station, minutes, sessions in sorted(allocations[index], key=lambda row: -row[2])
                    ] if demand is not None and origin_access[index] else None,
                    "capacity_total": capacity * len(routes) if origin_access[index] else None,
                    "nearest_station_m": None,
                    "nearest_station_minutes": min((t for _, t in routes), default=None),
                    "residential_footprint_m2": footprint,
                    "estimated_population": population,
                    "grid_population": population,
                    "population_valid_pixels": valid_pixels,
                    **(activity or {}),
                },
            }
        )
    result = {
        "task_id": task_id or uuid4().hex,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model_version": "road-network-capacity-allocation-v1",
        "network": {
            "source": 'public.cWH_road',
            "drive_time_minutes": request.drive_time_minutes,
            "competition_buffer_m": competition_buffer,
            "outside_grid_size_m": max(size, 250) if competition_buffer else None,
            "road_query_buffer_m": road_buffer,
            "snap_limit_m": 250,
            "travel_time_basis": "free_flow_speed_limit_or_25_kmh",
            "assignment": "maximize_sessions_then_minimize_session_minutes",
            "outside_grid_count": len(land_cells) - len(visible_land_cells),
            "unconnected_grid_count": origin_access.count(False),
            "unconnected_station_count": station_access.count(False),
            "assigned_sessions": float(station_used.sum()),
            "known_demand_in_competition_area": sum(demands),
            "assigned_outside_district": sum(
                float(served[i]) for i, cell in enumerate(land_cells) if not cell["visible"]
            ),
        },
        "activity_model": activity_model,
        "residential_context": residential_metadata,
        "residential_geojson": residential_geojson,
        "capacity_assumption": {
            "basis": "user_defined_research_assumption",
            "unit": "charging_sessions/station/day",
            "observed": False,
        },
        "classification": {
            "version": "demand-level-and-supply-v1",
            "high_demand_threshold_per_km2": request.high_demand_threshold_per_km2,
            "density_reference": "full_square_grid_area",
            "threshold_basis": "Configurable research assumption; default 20 is not a validated policy threshold",
            "priority_statuses": sorted(PRIORITY_STATUSES),
        },
        "water_mask": {
            "source": "public.WHwater",
            "classes": ["water", "riverbank", "reservoir"],
            "source_features": water_mask["source_features"],
            "sha256": water_mask["sha256"],
            "policy": "Exclude permanent water from demand cells, station points and off-road snap links",
        },
        "water_geojson": {"type": "FeatureCollection", "features": water_features},
        "population_source": (
            {
                "id": population_source["id"],
                "filename": population_source["filename"],
                "metadata": population_source["metadata"],
            }
            if population_source
            else None
        ),
        "output_crs": "EPSG:4326",
        "stations": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [r["lng_wgs84"], r["lat_wgs84"]],
                    },
                    "properties": {
                        "id": r["id"], "name": r["poi_name"],
                        "road_connected": station_access[index],
                        "allocated_sessions": float(station_used[index]),
                        "capacity": capacity,
                    },
                }
                for index, r in enumerate(stations)
            ],
        },
        "parameters": {
            **request.model_dump(),
            "activity_shares": activity_model["shares"]
            if activity_model
            else (
                request.activity_shares.model_dump()
                if request.activity_shares
                else None
            ),
            "population_source_id": population_source["id"]
            if population_source
            else None,
        },
        "district": {"id": region["id"], "name": region["name"]},
        "capacity_per_station_day": capacity,
        "service_radius_m": None,
        "statistics": {
            "demand_components": {
                k: sum(f["properties"].get("demand_" + k, 0) for f in features)
                for k in ("residential", "work", "leisure", "services")
            }
            if activity_model
            else None,
            "priority_grid_count": sum(
                f["properties"].get("is_priority", False) for f in features
            ),
            "priority_area_m2": sum(
                f["properties"]["area_m2"]
                for f in features
                if f["properties"].get("is_priority")
            ),
            "low_demand_shortage_count": counts.get("low_insufficient", 0),
            "low_demand_shortage_area_m2": areas.get("low_insufficient", 0),
            "total_residential_demand": sum(
                f["properties"].get("total_resident_demand") or 0 for f in features
            ),
            "total_internal_charging_demand": sum(
                f["properties"].get("internal_charging_demand") or 0 for f in features
            ),
            "total_public_charging_demand": sum(
                f["properties"]["demand"] or 0 for f in features
            ),
            "grid_count": len(features),
            "evaluated_grid_count": len(visible_land_cells),
            "excluded_water_grid_count": len(visible_cells) - len(visible_land_cells),
            "mixed_grid_count": sum(
                c["area_m2"] > 0 and c["water_area_m2"] > 0.01 for c in visible_cells
            ),
            "land_area_m2": sum(c["area_m2"] for c in visible_cells),
            "water_area_m2": sum(c["water_area_m2"] for c in visible_cells),
            "total_area_m2": sum(c["total_area_m2"] for c in visible_cells),
            "excluded_water_station_count": len(selected_candidates) - len(stations),
            "counts": counts,
            "area_m2": areas,
            "selected_station_count": len(stations),
            "residential_building_count": len(buildings)
            if request.population_method == "building"
            else None,
            "population_in_grids": sum(
                f["properties"]["grid_population"] or 0 for f in features
            )
            if population_source
            else None,
            "priority_population": sum(
                f["properties"]["grid_population"] or 0
                for f in features
                if f["properties"].get("is_priority")
            )
            if population_source
            else None,
        },
        "warnings": [
            "住宅属性仅用于解释与统计，不叠加到栅格人口。小区按点归属唯一陆地网格，住宅用地重叠面去重后计算覆盖率；OSM用地不是物业边界。",
            "户数、停车位缺失不填零；极端户数及偏高停车位标记的值不计入有效合计。覆盖率分母为归属小区数，不代表人口覆盖率。",
            "公共需求＝居民总需求×(1－内部充电分担比例)。默认分担0%，比例为用户情景假设，未从停车位推算，未单独建模单位等其他充电去向。",
            "供需统一为次/天，容量表示假设充电服务次数/站/天，非观测运营数据；居民对照模式按5/7折算，容量按日历日均输入。",
            *(
                []
                if citywide or residential_metadata["available"]
                else ["住宅数据表不可用，本次仅计算原人口供需，住宅统计保留缺失。"]
            ),
            (
                "人口采用导入栅格的原始人/像元值，按像元中心落入陆地网格汇总，不重复乘以面积；WorldPop为人口估计，不是人口普查。"
                if population_source
                else "住宅建筑占地面积×人口系数估计人口；默认0.08人/平方米为项目假设。"
            ),
            "默认0.05辆/人、0.2次/辆/天为演示假设，请按研究依据调整。",
            "居民需求＝本格陆地人口×人均新能源车×日充电频次×5/7。",
            "先分需求高低，再判断供给。默认高需求分界20次/平方公里/天为待校准研究设定，不是论文或政策标准；可调参数并做敏感性分析。",
            "需求密度按完整规则网格面积标准化，避免岸边或区界碎片密度被放大；高需求且供给不足才进入优先列表。低需求无站仍标记为覆盖盲区。",
            *network_warnings,
            "按POI类型筛选充电站，排除已标记的专用、私人、换电和内部站，按名称及五位小数坐标去重；公共开放属性及近邻异名重复仍待核验。",
            "按WHwater的water、riverbank、reservoir面排除水域，湿地不一概视为水面；纯水域不评价，混合网格只在陆地选点、汇总人口和统计面积。",
            "网格人口范围扣除水面；落在水面内的站点候选不计入本次供给，需核查其位置精度。水体边界与人口栅格分辨率不同，岸边人口可能受影响。",
            "网格没有有效人口像元（或建筑模式未识别住宅）时标记为数据不足；有效零人口保留为零。本版为简化分组，不是论文七级分类。",
        ],
        "geojson": {"type": "FeatureCollection", "features": features},
    }
    if activity_model:
        result["warnings"] = [
            f"需求总量由{'全域' if citywide else '所选区及周边3公里'}内的已知人口×人均新能源车×日充电频次×(1－内部分担)估算，再按居住、工作、消费休闲和其他到访分配；不是在人口需求上额外叠加POI需求。",
            "工作日、周末和周均只改变活动份额；总量按日历日均输入，不再额外乘5/7。默认份额为未校准演示情景，不代表武汉出行调查。",
            "目的地采用同类100米POI代理单元等吸引力，按距离倒幂归一化竞争；250米内距离封底。没有面积或客流依据，不能将其解释为真实到访人数。",
            "停车场、充电站和出入口不产生额外需求。商场200米内消费休闲POI采用商场代表的去重近似，可能合并相邻独立场所，非真实物业关联。",
            "某类用途在出行半径内没有目的地时，份额保留在来源网格并单列；不等于该格真实存在对应到访活动。",
            ("跨区活动在全域内统一分配。市界外的流入和流出暂未估计。" if citywide
             else "跨区活动在所选区及周边3公里内分配，区域外的流动缺少数据；各区独立计算的结果不能直接拼接。"),
            "人口缺失不填零；到访已知分量保留为下界，该格总需求仍标记数据不足。源人口缺失也会使其他格的到访估计偏低。POI覆盖不完整不等于没有到访需求。",
            "总量守恒核验包含分到人口缺失格的已知分量；守恒指标按需求分配的完整计算范围汇总。",
            "高低需求按综合需求/完整方格面积划分；阈值须重新校准。覆盖盲区独立于需求等级，高需求阈值只用于重点核查。",
            *network_warnings,
            "来源public.charging_demand带有站点关联字段，可能偏向已有站点周边；本次使用区域内全部记录，不按关联站点或距离筛选，仍需补充完整POI以核验空间覆盖。",
        ]
    if report_stage:
        report_stage("saving")
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    target = RESULT_DIR / f"{result['task_id']}.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    temporary.replace(target)
    if citywide:
        save_city_preview(RESULT_DIR, result)
    return result
