from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from psycopg2 import Error as DatabaseError

from app.api.community_spatial import router as spatial_router
from app.core.community_database import community_connection

router = APIRouter(prefix="/api/community", tags=["小区供需专题"])
router.include_router(spatial_router)

@router.get('/health')
def health():
    return {'status':'ok'}


@router.get('/districts')
def districts():
    try:
        with community_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT json_build_object('type','FeatureCollection','features',COALESCE(json_agg(json_build_object('type','Feature','geometry',ST_AsGeoJSON(ST_Transform(geom,4326))::json,'properties',json_build_object('id',id,'name',name))),'[]'::json)) FROM public.wh_district WHERE geom IS NOT NULL")
            return cur.fetchone()[0]
    except DatabaseError:
        raise HTTPException(503,'行政区图层读取失败，请检查连接及表结构')

# ==================================================
# 居民小区基础属性查询接口
# ==================================================

@router.get('/profile')
def community_profile():
    try:
        with community_connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT
                    community_id,
                    community_name,
                    district_id,
                    district_name,
                    built_year,
                    reported_households,
                    estimated_population,
                    estimated_households,
                    estimated_parking,
                    estimated_parking_low,
                    estimated_parking_high,
                    parking_per_household,
                    population_per_household,
                    population_method,
                    household_method,
                    household_confidence,
                    parking_method,
                    parking_type,
                    residential_type,
                    land_area_m2,
                    floor_area_ratio,
                    property_fee,
                    green_rate,
                    spatial_type,
                    match_confidence,
                    quality_flags,
                    model_eligible,
                    ST_X(geom) AS longitude,
                    ST_Y(geom) AS latitude,
                    FALSE AS is_mock
                FROM community_analysis.community_profile
                ORDER BY community_id
            """)

            columns = [desc.name for desc in cur.description]
            rows = cur.fetchall()

            return [
                dict(zip(columns, row))
                for row in rows
            ]

    except DatabaseError:
        raise HTTPException(
            status_code=503,
            detail='居民小区基础属性读取失败'
        )

# ==================================================
# 行政区列表查询接口
# ==================================================
@router.get('/district-list')
def district_list():
    try:
        with community_connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT
                    id,
                    name,
                    ST_X(
                        ST_PointOnSurface(
                            ST_Transform(geom, 4326)
                        )
                    ) AS longitude,
                    ST_Y(
                        ST_PointOnSurface(
                            ST_Transform(geom, 4326)
                        )
                    ) AS latitude
                FROM public.wh_district
                WHERE geom IS NOT NULL
                ORDER BY id
            """)
            rows = cur.fetchall()
            return [
                {
                    'id': row[0],
                    'name': row[1],
                    'center': [row[2], row[3]]
                }
                for row in rows
            ]
    except DatabaseError:
        raise HTTPException(
            status_code=503,
            detail='行政区列表读取失败'
        )

# ==================================================
# 第二模块：小区充电供需测算
# ==================================================

def query_balance_rows(sql, params=None):
    """执行只读查询并返回字典列表。"""
    try:
        with community_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                columns = [desc.name for desc in cur.description]
                return [
                    dict(zip(columns, row))
                    for row in cur.fetchall()
                ]
    except DatabaseError as exc:
        raise HTTPException(
            status_code=503,
            detail="充电供需数据库查询失败"
        ) from exc


# 1. 全部小区供需结果
@router.get("/balance")
def get_community_balance():
    return query_balance_rows("""
        SELECT *
        FROM community_analysis.v_community_balance
        ORDER BY community_id
    """)


# 2. 研究范围整体供需统计
@router.get("/balance/summary")
def get_community_balance_summary():
    rows = query_balance_rows("""
        SELECT *
        FROM community_analysis.v_city_balance
    """)
    return rows[0] if rows else {}


# 3. 行政区供需统计
@router.get("/balance/districts")
def get_district_balance():
    return query_balance_rows("""
        SELECT
            district_id,
            district_name,
            community_count,
            valid_count,
            unavailable_count,
            estimated_households,
            estimated_nev,
            private_chargers,
            total_demand,
            home_demand,
            effective_capacity,
            home_supply,
            home_gap,
            voluntary_external_demand,
            forced_external_demand,
            external_demand,
            home_satisfaction,
            charger_coverage,
            external_dependency,
            sufficient_count,
            moderate_count,
            insufficient_count,
            severe_count
        FROM community_analysis.v_district_balance
        ORDER BY home_gap DESC NULLS LAST
    """)


# 4. 小区供需GeoJSON
@router.get("/balance/geojson")
def get_community_balance_geojson():
    rows = query_balance_rows("""
        SELECT *
        FROM community_analysis.v_community_balance
        WHERE longitude IS NOT NULL
        AND latitude IS NOT NULL
        ORDER BY community_id
    """)

    features = []

    for row in rows:
        longitude = row["longitude"]
        latitude = row["latitude"]

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [longitude, latitude]
            },
            "properties": row
        })

    return {
        "type": "FeatureCollection",
        "features": features
    }


# 5. 单个小区供需详情
@router.get("/balance/{community_id}")
def get_community_balance_detail(community_id: int):
    rows = query_balance_rows("""
        SELECT *
        FROM community_analysis.v_community_balance
        WHERE community_id = %s
    """, (community_id,))

    if not rows:
        raise HTTPException(
            status_code=404,
            detail="未找到该小区供需数据"
        )

    return rows[0]


# 6. 模型参数查询
@router.get("/model-parameters")
def get_model_parameters():
    rows = query_balance_rows("""
        SELECT
            parameter_key,
            parameter_name,
            parameter_value,
            unit,
            reference_year,
            source,
            parameter_type,
            description
        FROM community_analysis.model_parameters
        ORDER BY parameter_key
    """)

    # 数据库字段与前端参数字段对应关系
    key_mapping = {
        "nev_per_household": "nevPerHousehold",
        "bev_ratio": "bevRatio",
        "phev_ratio": "phevRatio",
        "bev_daily_distance": "bevDailyDistance",
        "phev_daily_distance": "phevDailyDistance",
        "bev_energy_consumption": "bevEnergyConsumption",
        "phev_energy_consumption": "phevEnergyConsumption",
        "phev_electric_ratio": "phevElectricRatio",
        "charging_efficiency": "chargingEfficiency",
        "home_charging_preference": "homeChargingPreference",
        "fixed_parking_ratio": "fixedParkingRatio",
        "installable_parking_ratio": "installableParkingRatio",
        "charger_installation_rate": "chargerInstallationRate",
        "private_charger_power": "privateChargerPower",
        "daily_charging_hours": "dailyChargingHours",
        "charger_utilization": "chargerUtilization"
    }

    result = {
        "parameterMode": "estimated",
        "parameterVersion": "V1.0",
        "description": "基于数据库基础数据及模型假设的估算参数",
        "parameters": rows
    }

    for row in rows:
        key = row["parameter_key"]
        if key in key_mapping:
            result[key_mapping[key]] = row["parameter_value"]

    return result

    # ========================================
# D6.8 第三模块：供需失衡与时空诊断
# ========================================


DayType = Literal["weekday", "weekend"]


def diagnosis_query(sql, params=(), single=False):
    """执行诊断模块只读数据库查询。"""
    try:
        with community_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                columns = [desc.name for desc in cur.description]
                if single:
                    row = cur.fetchone()
                    return dict(zip(columns, row)) if row else None
                return [
                    dict(zip(columns, row))
                    for row in cur.fetchall()
                ]
    except DatabaseError as exc:
        raise HTTPException(
            status_code=503,
            detail="诊断模块数据库查询失败"
        ) from exc

@router.get("/diagnosis")
def get_community_diagnosis(
    day_type: DayType = "weekday",
    district_id: Optional[int] = None
):
    sql = """
        SELECT
            community_id,
            community_name,
            district_id,
            district_name,
            day_type,
            balance_available,
            estimated_nev,
            total_demand,
            home_demand,
            home_supply,
            home_gap,
            home_satisfaction,
            external_demand,
            work_intended_demand,
            work_served,
            work_gap,
            work_satisfaction,
            workplace_data_available,
            public_demand,
            public_dependency,
            dedicated_satisfaction,
            nearest_facility_id,
            nearest_facility_name,
            nearest_distance_m,
            facilities_500m,
            facilities_1000m,
            facilities_1500m,
            unique_locations_1500m,
            accessibility_index,
            accessibility_level,
            spatial_diagnosis_type,
            CASE WHEN balance_available
                THEN surrounding_pressure
            END AS surrounding_pressure,
            uncovered_public_demand,
            comprehensive_diagnosis_type,
            ST_X(geom) AS longitude,
            ST_Y(geom) AS latitude,
            FALSE AS is_mock
        FROM community_analysis.v_community_comprehensive_diagnosis
        WHERE day_type = %s
    """
    params = [day_type]
    if district_id is not None:
        sql += " AND district_id = %s"
        params.append(district_id)
    sql += " ORDER BY community_id"
    return diagnosis_query(sql, params)

@router.get("/diagnosis/summary")
def get_diagnosis_summary(
    day_type: DayType = "weekday",
    district_id: Optional[int] = None
):
    sql = """
        WITH base AS (
            SELECT *
            FROM community_analysis.v_community_comprehensive_diagnosis
            WHERE day_type = %s
    """
    params = [day_type]
    if district_id is not None:
        sql += " AND district_id = %s"
        params.append(district_id)
    sql += """
        ),
        status_stats AS (
            SELECT
                comprehensive_diagnosis_type AS status,
                COUNT(*) AS count
            FROM base
            GROUP BY comprehensive_diagnosis_type
        )
        SELECT
            COUNT(*) AS community_count,
            COUNT(*) FILTER (
                WHERE balance_available
            ) AS valid_count,
            COUNT(*) FILTER (
                WHERE NOT balance_available
            ) AS unavailable_count,
            COUNT(nearest_distance_m) AS spatial_count,
            SUM(estimated_nev) AS estimated_nev,
            SUM(total_demand) AS total_demand,
            SUM(home_supply) AS home_supply,
            SUM(home_gap) AS home_gap,
            SUM(work_served) AS work_served,
            SUM(work_gap) AS work_gap,
            SUM(public_demand) AS public_demand,
            SUM(uncovered_public_demand) AS uncovered_public_demand,
            SUM(public_demand) /
                NULLIF(SUM(total_demand), 0) AS public_dependency,
            AVG(nearest_distance_m) AS avg_nearest_distance,
            AVG(accessibility_index) AS avg_accessibility,
            COUNT(*) FILTER (
                WHERE facilities_500m > 0
            ) AS covered_500m,
            COUNT(*) FILTER (
                WHERE facilities_1000m > 0
            ) AS covered_1000m,
            COUNT(*) FILTER (
                WHERE facilities_1500m > 0
            ) AS covered_1500m,
            COUNT(*) FILTER (
                WHERE facilities_1000m > 0
            )::double precision /
                NULLIF(COUNT(nearest_distance_m), 0)
                AS coverage_1000m,
            (
                SELECT COALESCE(
                    JSONB_OBJECT_AGG(status, count),
                    '{}'::jsonb
                )
                FROM status_stats
            ) AS status_counts
        FROM base
    """
    return diagnosis_query(sql, params, single=True)

@router.get("/diagnosis/districts")
def get_diagnosis_districts(
    day_type: DayType = "weekday"
):
    sql = """
        SELECT
            district_id,
            district_name,
            COUNT(*) AS community_count,
            COUNT(*) FILTER (
                WHERE balance_available
            ) AS valid_count,
            SUM(total_demand) AS total_demand,
            SUM(home_supply) AS home_supply,
            SUM(work_served) AS work_served,
            SUM(public_demand) AS public_demand,
            SUM(public_demand) /
                NULLIF(SUM(total_demand), 0)
                AS public_dependency,
            AVG(nearest_distance_m) AS avg_nearest_distance,
            AVG(accessibility_index) AS avg_accessibility,
            COUNT(*) FILTER (
                WHERE facilities_1000m > 0
            )::double precision /
                NULLIF(COUNT(nearest_distance_m), 0)
                AS coverage_1000m,
            COUNT(*) FILTER (
                WHERE comprehensive_diagnosis_type =
                    'dual_constraint'
            ) AS dual_constraint_count,
            COUNT(*) FILTER (
                WHERE comprehensive_diagnosis_type =
                    'coverage_constraint'
            ) AS coverage_constraint_count,
            COUNT(*) FILTER (
                WHERE comprehensive_diagnosis_type =
                    'high_public_dependency'
            ) AS high_dependency_count,
            BOOL_OR(workplace_data_available)
                AS workplace_data_available
        FROM community_analysis.v_community_comprehensive_diagnosis
        WHERE day_type = %s
        GROUP BY district_id, district_name
        ORDER BY public_demand DESC NULLS LAST
    """
    return diagnosis_query(sql, (day_type,))

@router.get("/diagnosis/hourly")
def get_diagnosis_hourly(
    day_type: DayType = "weekday",
    district_id: Optional[int] = None
):
    if district_id is None:
        sql = """
            SELECT *
            FROM community_analysis.v_city_hourly_diagnosis
            WHERE day_type = %s
            ORDER BY charging_hour
        """
        params = (day_type,)
    else:
        sql = """
            SELECT *
            FROM community_analysis.v_district_hourly_diagnosis
            WHERE day_type = %s
            AND district_id = %s
            ORDER BY charging_hour
        """
        params = (day_type, district_id)
    return diagnosis_query(sql, params)

@router.get("/diagnosis/hourly-map")
def get_diagnosis_hourly_map(
    day_type: DayType = "weekday",
    hour: int = Query(default=12, ge=0, le=23),
    district_id: Optional[int] = None
):
    sql = """
        SELECT
            h.community_id,
            c.community_name,
            h.district_id,
            c.district_name,
            h.day_type,
            h.charging_hour,
            h.balance_available,
            h.hourly_home_demand,
            h.hourly_home_served,
            h.hourly_home_gap,
            h.hourly_work_demand,
            h.hourly_work_served,
            h.hourly_work_gap,
            h.hourly_public_demand,
            h.hourly_total_demand,
            h.workplace_data_available,
            ST_X(c.geom) AS longitude,
            ST_Y(c.geom) AS latitude
        FROM community_analysis.community_hourly_diagnosis h
        JOIN community_analysis.community_charging_balance c
        ON h.community_id = c.community_id
        WHERE h.day_type = %s
        AND h.charging_hour = %s
    """
    params = [day_type, hour]
    if district_id is not None:
        sql += " AND h.district_id = %s"
        params.append(district_id)
    sql += " ORDER BY h.community_id"
    return diagnosis_query(sql, params)

@router.get("/diagnosis/public-comparison")
def get_public_comparison(
    day_type: DayType = "weekday"
):
    sql = """
        SELECT *
        FROM community_analysis.v_public_hourly_comparison
        WHERE day_type = %s
        ORDER BY charging_hour
    """
    return diagnosis_query(sql, (day_type,))

@router.get("/diagnosis/public-pressure")
def get_public_pressure(
    day_type: DayType = "weekday"
):
    sql = """
        SELECT
            location_id,
            facility_names,
            poi_count,
            day_type,
            related_communities,
            allocated_public_demand,
            ST_X(geom) AS longitude,
            ST_Y(geom) AS latitude
        FROM community_analysis.public_location_pressure
        WHERE day_type = %s
        ORDER BY location_id
    """
    return diagnosis_query(sql, (day_type,))

@router.get("/diagnosis/workplace")
def get_workplace_supply(
    day_type: DayType = "weekday",
    district_id: Optional[int] = None
):
    sql = """
        SELECT
            building_id,
            district_id,
            building_category,
            estimated_employees,
            estimated_parking,
            workplace_chargers,
            weekday_capacity,
            weekend_capacity,
            CASE WHEN %s = 'weekday'
                THEN weekday_capacity
                ELSE weekend_capacity
            END AS effective_capacity,
            chargers_per_100_employees,
            ST_X(ST_Transform(geom_utm, 4326))
                AS longitude,
            ST_Y(ST_Transform(geom_utm, 4326))
                AS latitude
        FROM community_analysis.workplace_charging_supply
        WHERE TRUE
    """
    params = [day_type]
    if district_id is not None:
        sql += " AND district_id = %s"
        params.append(district_id)
    sql += " ORDER BY building_id"
    return diagnosis_query(sql, params)

@router.get("/diagnosis/detail/{community_id}")
def get_diagnosis_detail(
    community_id: int,
    day_type: DayType = "weekday"
):
    sql = """
        SELECT
            community_id,
            community_name,
            district_id,
            district_name,
            day_type,
            balance_available,
            estimated_nev,
            total_demand,
            home_demand,
            home_supply,
            home_gap,
            home_satisfaction,
            external_demand,
            work_intended_demand,
            work_served,
            work_gap,
            work_satisfaction,
            work_matching_ratio,
            workplace_data_available,
            public_intended_demand,
            public_demand,
            public_dependency,
            dedicated_satisfaction,
            nearest_facility_id,
            nearest_facility_name,
            nearest_distance_m,
            facilities_500m,
            facilities_1000m,
            facilities_1500m,
            unique_locations_1500m,
            accessibility_index,
            accessibility_level,
            spatial_diagnosis_type,
            CASE WHEN balance_available
                THEN surrounding_pressure
            END AS surrounding_pressure,
            uncovered_public_demand,
            comprehensive_diagnosis_type,
            allocation_method,
            model_version,
            ST_X(geom) AS longitude,
            ST_Y(geom) AS latitude
        FROM community_analysis.v_community_comprehensive_diagnosis
        WHERE community_id = %s
        AND day_type = %s
    """
    result = diagnosis_query(
        sql,
        (community_id, day_type),
        single=True
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="未找到该小区诊断结果"
        )
    hourly_sql = """
        SELECT
            charging_hour,
            hourly_home_demand,
            hourly_home_served,
            hourly_home_gap,
            hourly_work_demand,
            hourly_work_served,
            hourly_work_gap,
            hourly_public_demand,
            hourly_total_demand
        FROM community_analysis.community_hourly_diagnosis
        WHERE community_id = %s
        AND day_type = %s
        ORDER BY charging_hour
    """
    result["hourly_profile"] = diagnosis_query(
        hourly_sql,
        (community_id, day_type)
    )
    facilities_sql = """
        SELECT
            w.location_id,
            p.facility_names,
            w.distance_m,
            w.allocation_weight,
            p.allocated_public_demand,
            p.related_communities,
            ST_X(p.geom) AS longitude,
            ST_Y(p.geom) AS latitude
        FROM community_analysis.community_public_weights w
        JOIN community_analysis.public_location_pressure p
        ON w.location_id = p.location_id
        WHERE w.community_id = %s
        AND p.day_type = %s
        ORDER BY w.distance_m
        LIMIT 10
    """
    result["nearby_facilities"] = diagnosis_query(
        facilities_sql,
        (community_id, day_type)
    )
    return result

import json
from typing import Literal

from fastapi import HTTPException

from app.schemas.community_scenario import CommunityScenarioParameters
from app.services.community_scenario_runtime import (
    load_base,
    run_scenario,
    get_result,
    filter_daily,
    summarize,
    hourly_summary,
)


def scenario_records(df):
    return json.loads(
        df.to_json(orient="records", force_ascii=False)
    )


def require_scenario(scenario_id):
    try:
        return get_result(scenario_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail="情景结果不存在，请重新测算"
        )


@router.get("/scenario/parameters")
def scenario_parameters():
    return {
        "data": CommunityScenarioParameters().model_dump(),
        "source_parameters": scenario_records(
            load_base()["parameters"]
        )
    }


@router.post("/scenario/run")
def scenario_run(p: CommunityScenarioParameters):
    scenario_id, cached = run_scenario(p)
    result = get_result(scenario_id)

    return {
        "scenario_id": scenario_id,
        "cached": cached,
        "elapsed": result["elapsed"],
        "weekday": summarize(result["daily"]["weekday"]),
        "weekend": summarize(result["daily"]["weekend"])
    }


@router.get("/scenario/{scenario_id}/summary")
def scenario_summary(
    scenario_id: str,
    day_type: Literal["weekday", "weekend"] = "weekday",
    district_id: str | None = None,
    community_id: str | None = None
):
    result = require_scenario(scenario_id)
    df = filter_daily(
        result, day_type, district_id, community_id
    )

    return {"data": summarize(df)}


@router.get("/scenario/{scenario_id}/communities")
def scenario_communities(
    scenario_id: str,
    day_type: Literal["weekday", "weekend"] = "weekday",
    district_id: str | None = None,
    community_id: str | None = None
):
    result = require_scenario(scenario_id)
    df = filter_daily(
        result, day_type, district_id, community_id
    )

    return {"data": scenario_records(df)}


@router.get("/scenario/{scenario_id}/hourly")
def scenario_hourly(
    scenario_id: str,
    day_type: Literal["weekday", "weekend"] = "weekday",
    district_id: str | None = None,
    community_id: str | None = None
):
    result = require_scenario(scenario_id)
    df = filter_daily(
        result, day_type, district_id, community_id
    )

    hourly = hourly_summary(result, df, day_type)

    return {"data": scenario_records(hourly)}


@router.get("/scenario/{scenario_id}/pressure")
def scenario_pressure(
    scenario_id: str,
    day_type: Literal["weekday", "weekend"] = "weekday"
):
    result = require_scenario(scenario_id)

    return {
        "data": scenario_records(
            result["pressure"][day_type]
        )
    }

from fastapi import Query


@router.get("/scenario/{scenario_id}/hourly-map")
def scenario_hourly_map(
    scenario_id: str,
    day_type: Literal["weekday", "weekend"] = "weekday",
    hour: int = Query(12, ge=0, le=23),
    district_id: str | None = None
):
    result = require_scenario(scenario_id)

    daily = filter_daily(
        result, day_type, district_id
    )

    weights = result["hourly_weights"]

    selected = weights[
        (weights["day_type"] == day_type)
        & (weights["hour"] == hour)
    ]

    if len(selected) != 1:
        raise HTTPException(
            status_code=422,
            detail="分时权重数据异常"
        )

    w = selected.iloc[0]

    df = daily[["community_id", "district_id"]].copy()

    df["hour"] = hour

    df["hourly_home_served"] = (
        daily["home_supply"] * w["home_weight"]
    )

    df["hourly_work_served"] = (
        daily["work_served"] * w["work_weight"]
    )

    df["hourly_public_demand"] = (
        daily["public_demand"] * w["public_weight"]
    )

    df["hourly_total_demand"] = (
        df["hourly_home_served"]
        + df["hourly_work_served"]
        + df["hourly_public_demand"]
    )

    return {"data": scenario_records(df)}