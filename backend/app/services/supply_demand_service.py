"""Commute model using imported population rasters or an explicit building proxy."""

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from scipy.spatial import cKDTree
from shapely import STRtree, from_wkb
from shapely.geometry import Point
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.supply_demand import SupplyDemandRequest
from app.services.activity_demand import MODEL_VERSION, activity_demand
from app.services.population_service import raster_population
from app.services.residential_service import residential_context
from app.services.water_service import get_water_mask

RESULT_DIR = Path(__file__).resolve().parents[2] / "data" / "supply_demand_results"
CAPACITIES = {"conservative": 90, "baseline": 110, "optimistic": 130}
MAX_CELLS = 4000
RADIUS = 1000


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
        SELECT id, name, round((ST_Area(geom::geography)/1000000)::numeric, 2) AS area_km2
        FROM public.wh_district WHERE geom IS NOT NULL ORDER BY area_km2, id
    """)
        ).mappings()
    ]


def analyze(db: Session, request: SupplyDemandRequest):
    # UTM 50N gives metre units for Wuhan. All input geometries declare WGS84.
    db.execute(text("SET LOCAL statement_timeout = '30000'"))
    region = (
        db.execute(
            text("""
        SELECT id, name, ST_XMin(ST_Transform(geom,32650)) AS xmin,
            ST_XMax(ST_Transform(geom,32650)) AS xmax,
            ST_YMin(ST_Transform(geom,32650)) AS ymin,
            ST_YMax(ST_Transform(geom,32650)) AS ymax
        FROM public.wh_district WHERE id=:district AND geom IS NOT NULL
    """),
            {"district": request.district_id},
        )
        .mappings()
        .first()
    )
    if region is None:
        raise ValueError("所选行政区不存在或缺少边界")
    size = request.grid_size
    bounding_cells = (
        math.floor(region["xmax"] / size) - math.floor(region["xmin"] / size) + 1
    ) * (math.floor(region["ymax"] / size) - math.floor(region["ymin"] / size) + 1)
    if bounding_cells > MAX_CELLS:
        raise ValueError("本版最多计算4000个包围框网格，请选择更大网格或更小行政区")
    params = {"district": request.district_id, "size": size}
    water_mask = get_water_mask(db, request.district_id)
    water_shape = from_wkb(water_mask["wkb"])
    params["water_wkb"] = water_mask["wkb"]
    cells = (
        db.execute(
            text("""
        WITH region AS MATERIALIZED (
            SELECT ST_Transform(ST_MakeValid(geom),32650) AS geom
            FROM public.wh_district WHERE id=:district
        ), clipped AS MATERIALIZED (
            SELECT g.i,g.j,ST_Intersection(g.geom,r.geom) AS geom
            FROM region r CROSS JOIN LATERAL ST_SquareGrid(:size,r.geom) g
            WHERE ST_Intersects(g.geom,r.geom)
        ), masked AS MATERIALIZED (
            SELECT i,j,geom,ST_CollectionExtract(ST_Difference(
                geom,ST_GeomFromWKB(:water_wkb,32650)),3) AS land FROM clipped
        )
        SELECT i,j,ST_Area(geom) AS total_area_m2,ST_Area(land) AS area_m2,
            ST_AsBinary(land) AS land_wkb,
            ST_Area(geom)-ST_Area(land) AS water_area_m2,
            CASE WHEN ST_Area(land)>0 THEN ST_X(ST_PointOnSurface(land)) END AS x,
            CASE WHEN ST_Area(land)>0 THEN ST_Y(ST_PointOnSurface(land)) END AS y,
            ST_AsGeoJSON(ST_Transform(CASE WHEN ST_Area(land)>0 THEN land ELSE geom END,4326)) AS geometry,
            ST_AsGeoJSON(ST_Transform(ST_CollectionExtract(ST_Intersection(
                geom,ST_GeomFromWKB(:water_wkb,32650)),3),4326)) AS water_geometry
        FROM masked WHERE ST_Area(geom)>0 ORDER BY i,j
    """),
            params,
        )
        .mappings()
        .all()
    )
    buildings, residential, tree = [], [], None
    land_cells = [cell for cell in cells if cell["area_m2"] > 0]
    population_source, population_values = None, {}
    if request.population_method == "raster":
        population_source, population_values = raster_population(
            db,
            land_cells,
            request.population_source_id,
            water_mask["geometry"],
            include_circles=False,
        )
    else:
        buildings = (
            db.execute(
                text("""
            WITH region AS MATERIALIZED (
                SELECT ST_Transform(ST_Buffer(ST_Transform(geom,32650),1100),4326) AS geom
                FROM public.wh_district WHERE id=:district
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
    candidates = (
        db.execute(
            text("""
        WITH region AS MATERIALIZED (
            SELECT ST_Transform(ST_Buffer(ST_Transform(geom,32650),1100),4326) AS geom
            FROM public.wh_district WHERE id=:district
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
    station_tree = cKDTree([(r["x"], r["y"]) for r in stations]) if stations else None
    capacity = (
        request.custom_capacity_per_station_day or CAPACITIES[request.capacity_scenario]
    )
    residential_stats, residential_metadata, residential_geojson = residential_context(
        db, request.district_id, land_cells
    )
    activity_details, activity_model = {}, None
    if request.demand_model == "activity":
        populations = []
        for cell in land_cells:
            if population_source:
                populations.append(
                    population_values[(cell["i"], cell["j"], "grid")]["population"]
                )
            else:
                land = from_wkb(bytes(cell["land_wkb"]))
                area = sum(
                    residential[int(i)].intersection(land).area
                    for i in tree.query(land)
                )
                populations.append(
                    area * request.persons_per_footprint_m2 if area > 0 else None
                )
        activity_details, activity_model = activity_demand(
            db, request.district_id, land_cells, populations, request
        )
    features, water_features, counts, areas = [], [], {}, {}
    for cell in cells:
        if cell["water_area_m2"] > 0:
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
        center = Point(cell["x"], cell["y"])
        cell_land = (
            from_wkb(bytes(cell["land_wkb"]))
            if request.population_method == "building"
            else None
        )
        footprint = None
        grid_population = None
        valid_pixels = None
        if request.population_method == "raster":
            entry = population_values[(cell["i"], cell["j"], "grid")]
            population = entry["population"]
            valid_pixels = entry["valid_pixels"]
            grid_population = population_values[(cell["i"], cell["j"], "grid")][
                "population"
            ]
        else:
            footprint = sum(
                residential[int(i)].intersection(cell_land).area
                for i in tree.query(cell_land)
            )
            population = (
                footprint * request.persons_per_footprint_m2 if footprint > 0 else None
            )
            grid_population = population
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
        indices = (
            station_tree.query_ball_point([center.x, center.y], RADIUS)
            if station_tree
            else []
        )
        distances = [
            math.hypot(stations[i]["x"] - center.x, stations[i]["y"] - center.y)
            for i in indices
        ]
        supply = sum(capacity * max(0, 1 - d / RADIUS) for d in distances)
        ratio, status, demand_level, demand_density = classify_residential(
            demand, supply, size, request.high_demand_threshold_per_km2
        )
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
                    "supply": supply,
                    "ratio": ratio,
                    "status": status,
                    "demand_level": demand_level,
                    "demand_density": demand_density,
                    "is_priority": status in PRIORITY_STATUSES,
                    "unmet_demand": max(0, demand - supply)
                    if demand is not None
                    else None,
                    "station_count": len(indices),
                    "capacity_total": capacity * len(indices),
                    "nearest_station_m": min(distances) if distances else None,
                    "residential_footprint_m2": footprint,
                    "estimated_population": population,
                    "grid_population": grid_population,
                    "population_valid_pixels": valid_pixels,
                    **(activity or {}),
                },
            }
        )
    result = {
        "task_id": uuid4().hex,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model_version": MODEL_VERSION
        if activity_model
        else "residential-context-public-demand-v5",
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
            "policy": "Exclude permanent water; representative points and statistics use land only; no network routing",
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
                    "properties": {"id": r["id"], "name": r["poi_name"]},
                }
                for r in stations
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
        "service_radius_m": RADIUS,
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
            "evaluated_grid_count": len(land_cells),
            "excluded_water_grid_count": len(cells) - len(land_cells),
            "mixed_grid_count": sum(
                c["area_m2"] > 0 and c["water_area_m2"] > 0.01 for c in cells
            ),
            "land_area_m2": sum(c["area_m2"] for c in cells),
            "water_area_m2": sum(c["water_area_m2"] for c in cells),
            "total_area_m2": sum(c["total_area_m2"] for c in cells),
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
            "供需统一为次/天，容量表示假设充电服务次数/站/天，非观测运营数据；工作日需求按5/7折算为日历日均，容量亦按日历日均输入。",
            *(
                []
                if residential_metadata["available"]
                else ["住宅数据表不可用，本次仅计算原人口供需，住宅统计保留缺失。"]
            ),
            (
                "人口采用导入栅格的原始人/像元值，按像元中心落入需求圈汇总，不重复乘以面积；WorldPop为人口估计，不是人口普查。"
                if population_source
                else "住宅建筑占地面积×人口系数估计人口；默认0.08人/平方米为项目假设。"
            ),
            "默认0.05辆/人、0.2次/辆/天为演示假设，请按研究依据调整。",
            "居民需求＝本格陆地人口×人均新能源车×日充电频次×5/7。1km只用于站点可达性，不用于圈入周边居民。",
            "先分需求高低，再判断供给。默认高需求分界20次/平方公里/天为待校准研究设定，不是论文或政策标准；可调参数并做敏感性分析。",
            "需求密度按完整规则网格面积标准化，避免岸边或区界碎片密度被放大；高需求且供给不足才进入优先列表。低需求无站保留服务缺口，用浅色表达。",
            "供给仍为1km直线距离衰减后的潜在可达理论容量，未在网格间分配共享站点容量，不能将其相加当作实际服务量，也不能将供需比作为容量保障承诺。",
            "按POI类型筛选充电站，排除已标记的专用、私人、换电和内部站，按名称及五位小数坐标去重；公共开放属性及近邻异名重复仍待核验。",
            "90/110/130次/站/天为预设研究假设，可用自定义容量覆盖，不能解释为真实运营能力；共享站点容量尚未跨网格分配。",
            "按WHwater的water、riverbank、reservoir面排除水域，湿地不一概视为水面；纯水域不评价，混合网格只在陆地选点、汇总人口和统计面积。",
            "网格人口范围扣除水面；落在水面内的站点候选不计入本次供给，需核查其位置精度。水体边界与人口栅格分辨率不同，岸边人口可能受影响。",
            "水面排除没有解决跨江可达性：供给仍按直线距离计算，可能计入对岸站点；桥梁道路路径分析尚未实现。",
            "需求圈没有有效人口像元（或建筑模式未识别住宅）时标记为数据不足；有效零人口保留为零。本版为简化分组，不是论文七级分类。",
            "数据边界附近需求圈可能只覆盖部分有效人口，NoData不视为零；相邻需求圈重叠，不可直接求和作为总需求。人口指标卡按互不重叠的分析网格统计。",
        ],
        "geojson": {"type": "FeatureCollection", "features": features},
    }
    if activity_model:
        result["warnings"] = [
            "需求总量由所选区内已知人口×人均新能源车×日充电频次×(1－内部分担)估算，再按居住、工作、消费休闲和其他到访分配；不是在人口需求上额外叠加POI需求。",
            "工作日、周末和周均只改变活动份额；总量按日历日均输入，不再额外乘5/7。默认份额为未校准演示情景，不代表武汉出行调查。",
            "目的地采用同类100米POI代理单元等吸引力，按距离倒幂归一化竞争；250米内距离封底。没有面积或客流依据，不能将其解释为真实到访人数。",
            "停车场、充电站和出入口不产生额外需求。商场200米内消费休闲POI采用商场代表的去重近似，可能合并相邻独立场所，非真实物业关联。",
            "某类用途在出行半径内没有目的地时，份额保留在来源网格并单列；不等于该格真实存在对应到访活动。",
            "仅在所选行政区的来源和目的地之间分配；不包含跨区通勤、外来游客和货运。各区结果不能拼接为全市结果。",
            "人口缺失不填零；到访已知分量保留为下界，该格总需求仍标记数据不足。源人口缺失也会使其他格的到访估计偏低。POI覆盖不完整不等于没有到访需求。",
            "总量守恒核验包含分到人口缺失格的已知分量；可评价网格总需求可能小于来源总量，差额在模型依据中单列。",
            "高低需求按综合需求/完整方格面积划分；阈值须重新校准。低需求且无站仅标服务薄弱，不进入高需求重点列表。",
            "供给继续使用1公里直线距离衰减和单站90/110/130次/天等容量假设；共享站点容量未跨网格分配，供需比不是实际保障率，跨江道路可达性未解决。",
            "来源public.charging_demand带有站点关联字段，可能偏向已有站点周边；本次使用区域内全部记录，不按关联站点或距离筛选，仍需补充完整POI以核验空间覆盖。",
        ]
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    target = RESULT_DIR / f"{result['task_id']}.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    temporary.replace(target)
    return result
