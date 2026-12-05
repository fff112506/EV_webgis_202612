import json
import re
from datetime import datetime
from typing import Any, Dict, List, Tuple

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.gateways.spatial_client import spatial_client
from app.schemas.coverage import CoverageAnalysisRequest, CoverageSelection
from app.services.charging_station_service import get_charging_stations

BUFFER_SRID = 4547
NETWORK_SRID = 4547
BUFFER_BATCH_SIZE = 50
NETWORK_BATCH_SIZE = 10
POI_RELATED_TABLE = "cWH_POI_EV_relate"
BUFFER_TABLE_PATTERN = re.compile(r"^coverage_buffer_[0-9]{14}$")

POI_STAT_CATEGORY_CONFIG = [
    {
        "poi_type": "hospital",
        "name": "医院",
        "keyword_patterns": ["%医院%", "%诊所%", "%卫生院%"],
        "poi_type_patterns": ["%医疗%", "%医院%"],
    },
    {
        "poi_type": "school",
        "name": "学校",
        "keyword_patterns": [
            "%学校%",
            "%大学%",
            "%学院%",
            "%中学%",
            "%小学%",
            "%幼儿园%",
        ],
        "poi_type_patterns": ["%科教%", "%学校%"],
    },
    {
        "poi_type": "shopping",
        "name": "商业设施",
        "keyword_patterns": ["%商场%", "%广场%", "%超市%", "%步行街%"],
        "poi_type_patterns": ["%购物服务%", "%商业%"],
    },
    {
        "poi_type": "parking",
        "name": "停车场",
        "keyword_patterns": ["%停车场%", "%P+R%"],
        "poi_type_patterns": ["%停车场%"],
    },
]


def resolve_selected_stations(
    db: Session,
    selection: CoverageSelection,
) -> List[Dict[str, Any]]:
    if selection.type == "station":
        return _get_stations_by_ids(
            db=db,
            station_ids=selection.station_ids or [],
        )

    if selection.type == "district":
        return _get_stations_by_district(
            db=db,
            district=selection.district or "",
        )

    if selection.type == "bbox":
        if selection.bbox is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="地图框选范围不能为空",
            )

        return _get_stations_by_bbox(
            db=db,
            xmin=selection.bbox.xmin,
            ymin=selection.bbox.ymin,
            xmax=selection.bbox.xmax,
            ymax=selection.bbox.ymax,
        )

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="不支持的充电站选择方式",
    )


async def analyze_coverage(
    db: Session,
    request: CoverageAnalysisRequest,
) -> Dict[str, Any]:
    stations = resolve_selected_stations(
        db=db,
        selection=request.selection,
    )

    if request.analysis.type == "spatial_distance":
        (
            coverage_geojson,
            coverage_area_sq_km,
            poi_statistics,
            analysis_result,
        ) = await _analyze_spatial_distance(
            db=db,
            request=request,
            stations=stations,
        )
    elif request.analysis.type in ("network_distance", "network_time"):
        (
            coverage_geojson,
            coverage_area_sq_km,
            poi_statistics,
            analysis_result,
        ) = await _analyze_network_service_area(
            db=db,
            request=request,
            stations=stations,
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="当前暂不支持该分析类型",
        )

    return {
        "map_result": {
            "selected_stations": _build_station_feature_collection(stations),
            "coverage": coverage_geojson,
        },
        "sidebar_result": {
            "selection": request.selection.model_dump(),
            "analysis": analysis_result,
            "station_count": len(stations),
            "coverage_statistics": {
                "coverage_area_sq_km": coverage_area_sq_km,
            },
            "poi_statistics": poi_statistics,
        },
    }


async def _analyze_spatial_distance(
    db: Session,
    request: CoverageAnalysisRequest,
    stations: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], float, List[Dict[str, Any]], Dict[str, Any]]:
    distance_meter = _convert_distance_to_meter(
        value=request.analysis.value,
        unit=request.analysis.unit,
    )
    result_dataset_names = await _create_spatial_distance_buffers(
        stations=stations,
        distance_meter=distance_meter,
    )

    if len(result_dataset_names) == 1:
        coverage_geojson = _get_coverage_feature_collection(
            db=db,
            result_dataset_name=result_dataset_names[0],
        )
        coverage_area_sq_km = _get_coverage_area_sq_km(
            db=db,
            result_dataset_name=result_dataset_names[0],
        )
        poi_statistics = _get_poi_statistics(
            db=db,
            result_dataset_name=result_dataset_names[0],
        )
    else:
        coverage_geojson = _build_merged_coverage_feature_collection(
            db=db,
            result_dataset_names=result_dataset_names,
        )
        coverage_area_sq_km = _get_feature_collection_area_sq_km(
            db=db,
            feature_collection=coverage_geojson,
        )
        poi_statistics = _get_poi_statistics_by_feature_collection(
            db=db,
            feature_collection=coverage_geojson,
        )

    return (
        coverage_geojson,
        coverage_area_sq_km,
        poi_statistics,
        {
            **request.analysis.model_dump(),
            "distance_meter": distance_meter,
        },
    )


async def _create_spatial_distance_buffers(
    stations: List[Dict[str, Any]],
    distance_meter: float,
) -> List[str]:
    result_dataset_names = []

    for start_index in range(0, len(stations), BUFFER_BATCH_SIZE):
        station_batch = stations[start_index : start_index + BUFFER_BATCH_SIZE]
        result_dataset_name = _build_result_dataset_name(
            suffix=str(start_index // BUFFER_BATCH_SIZE + 1),
        )
        await spatial_client.create_dataset_buffer(
            attribute_filter=_build_buffer_attribute_filter(station_batch),
            distance_meter=distance_meter,
            result_dataset_name=result_dataset_name,
            is_union=True,
        )
        result_dataset_names.append(result_dataset_name)

    return result_dataset_names


async def _analyze_network_service_area(
    db: Session,
    request: CoverageAnalysisRequest,
    stations: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], float, List[Dict[str, Any]], Dict[str, Any]]:
    network_analysis = _build_network_analysis_context(request)
    service_area_result = await _create_network_service_area_result(
        stations=stations,
        weight_value=network_analysis["weight_value"],
        weight_field_name=network_analysis["weight_field_name"],
    )

    coverage_geojson = _build_network_coverage_feature_collection(
        db=db,
        service_area_result=service_area_result,
    )
    coverage_area_sq_km = _get_feature_collection_area_sq_km(
        db=db,
        feature_collection=coverage_geojson,
    )
    poi_statistics = _get_poi_statistics_by_feature_collection(
        db=db,
        feature_collection=coverage_geojson,
    )

    return (
        coverage_geojson,
        coverage_area_sq_km,
        poi_statistics,
        {
            **request.analysis.model_dump(),
            **network_analysis,
        },
    )


async def _create_network_service_area_result(
    stations: List[Dict[str, Any]],
    weight_value: float,
    weight_field_name: str,
) -> Dict[str, Any]:
    centers = _build_network_centers(stations)
    merged_service_area_list = []

    for start_index in range(0, len(centers), NETWORK_BATCH_SIZE):
        center_batch = centers[start_index : start_index + NETWORK_BATCH_SIZE]
        batch_result = await spatial_client.create_service_area(
            centers=center_batch,
            weights=_build_network_weights(
                weight_value=weight_value,
                station_count=len(center_batch),
            ),
            weight_field_name=weight_field_name,
        )
        merged_service_area_list.extend(
            batch_result["supermap_result"].get("serviceAreaList") or []
        )

    return {
        "serviceAreaList": merged_service_area_list,
    }


def _get_stations_by_ids(
    db: Session,
    station_ids: List[int],
) -> List[Dict[str, Any]]:
    all_stations = get_charging_stations(db=db)
    station_map = {station["id"]: station for station in all_stations}
    stations = [
        _attach_network_coordinates(
            db=db,
            station=station_map[station_id],
        )
        for station_id in station_ids
        if station_id in station_map
    ]

    found_ids = {station["id"] for station in stations}
    missing_ids = [
        station_id for station_id in station_ids if station_id not in found_ids
    ]

    if missing_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "message": "部分充电站不存在或缺少有效坐标",
                "missing_station_ids": missing_ids,
            },
        )

    return stations


def _get_stations_by_district(
    db: Session,
    district: str,
) -> List[Dict[str, Any]]:
    stations = [
        _attach_network_coordinates(db=db, station=station)
        for station in get_charging_stations(
            db=db,
            district=district,
        )
    ]

    if not stations:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="行政区“{district}”内没有可用充电站".format(
                district=district,
            ),
        )

    return stations


def _get_stations_by_bbox(
    db: Session,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> List[Dict[str, Any]]:
    all_stations = get_charging_stations(db=db)
    stations = [
        _attach_network_coordinates(db=db, station=station)
        for station in all_stations
        if xmin <= float(station["longitude"]) <= xmax
        and ymin <= float(station["latitude"]) <= ymax
    ]

    if not stations:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="当前地图框选范围内没有可用充电站",
        )

    return stations


def _convert_distance_to_meter(
    value: float,
    unit: str,
) -> float:
    if unit == "meter":
        return value

    if unit == "kilometer":
        return value * 1000

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="spatial_distance 分析单位只支持 meter 或 kilometer",
    )


def _build_network_analysis_context(
    request: CoverageAnalysisRequest,
) -> Dict[str, Any]:
    if request.analysis.type == "network_distance":
        distance_meter = _convert_distance_to_meter(
            value=request.analysis.value,
            unit=request.analysis.unit,
        )
        return {
            "weight_field_name": "distance",
            "distance_meter": distance_meter,
            "weight_value": distance_meter,
        }

    if request.analysis.type == "network_time":
        return {
            "weight_field_name": "time",
            "time_minute": request.analysis.value,
            "weight_value": request.analysis.value,
        }

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="不支持的路网分析类型",
    )


def _attach_network_coordinates(
    db: Session,
    station: Dict[str, Any],
) -> Dict[str, Any]:
    sql = text(
        """
        SELECT
            ST_X(
                ST_Transform(
                    ST_SetSRID(
                        ST_MakePoint(:longitude, :latitude),
                        4326
                    ),
                    :network_srid
                )
            ) AS network_x,
            ST_Y(
                ST_Transform(
                    ST_SetSRID(
                        ST_MakePoint(:longitude, :latitude),
                        4326
                    ),
                    :network_srid
                )
            ) AS network_y;
        """
    )

    row = (
        db.execute(
            sql,
            {
                "longitude": station["longitude"],
                "latitude": station["latitude"],
                "network_srid": NETWORK_SRID,
            },
        )
        .mappings()
        .first()
    )

    if not row:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="充电站路网坐标转换失败",
        )

    return {
        **station,
        "network_x": float(row["network_x"]),
        "network_y": float(row["network_y"]),
    }


def _build_network_centers(
    stations: List[Dict[str, Any]],
) -> List[Dict[str, float]]:
    centers = []

    for station in stations:
        network_x = station.get("network_x")
        network_y = station.get("network_y")
        if network_x is None or network_y is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="充电站缺少路网分析坐标",
            )
        centers.append(
            {
                "x": float(network_x),
                "y": float(network_y),
            }
        )

    return centers


def _build_network_weights(
    weight_value: float,
    station_count: int,
) -> List[float]:
    return [float(weight_value)] * station_count


def _build_buffer_attribute_filter(
    stations: List[Dict[str, Any]],
) -> str:
    station_ids = [str(station["id"]) for station in stations]
    if not station_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="没有可用于分析的充电站",
        )

    return "SmID IN ({ids})".format(
        ids=", ".join(station_ids),
    )


def _build_result_dataset_name(
    suffix: str = "",
) -> str:
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    if suffix:
        return "coverage_buffer_{timestamp}_{suffix}".format(
            timestamp=timestamp,
            suffix=suffix,
        )
    return "coverage_buffer_{timestamp}".format(
        timestamp=timestamp,
    )


def _build_station_feature_collection(
    stations: List[Dict[str, Any]],
) -> Dict[str, Any]:
    features = []

    for station in stations:
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [
                        station["longitude"],
                        station["latitude"],
                    ],
                },
                "properties": {
                    "id": station["id"],
                    "name": station["name"],
                    "district": station["district"],
                    "address": station["address"],
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _build_merged_coverage_feature_collection(
    db: Session,
    result_dataset_names: List[str],
) -> Dict[str, Any]:
    features = []

    for result_dataset_name in result_dataset_names:
        feature_collection = _get_coverage_feature_collection(
            db=db,
            result_dataset_name=result_dataset_name,
        )
        features.extend(feature_collection.get("features") or [])

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _get_coverage_feature_collection(
    db: Session,
    result_dataset_name: str,
) -> Dict[str, Any]:
    _validate_result_dataset_name(result_dataset_name)

    sql = text(
        """
        SELECT
            smid,
            ST_AsGeoJSON(
                ST_Transform(
                    ST_SetSRID(smgeometry, :buffer_srid),
                    4326
                )
            ) AS geometry_json
        FROM public."{table_name}"
        ORDER BY smid;
        """.format(
            table_name=result_dataset_name,
        )
    )

    rows = (
        db.execute(
            sql,
            {
                "buffer_srid": BUFFER_SRID,
            },
        )
        .mappings()
        .all()
    )

    features = []

    for row in rows:
        features.append(
            {
                "type": "Feature",
                "geometry": json.loads(row["geometry_json"]),
                "properties": {
                    "id": row["smid"],
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _build_network_coverage_feature_collection(
    db: Session,
    service_area_result: Dict[str, Any],
) -> Dict[str, Any]:
    service_area_list = service_area_result.get("serviceAreaList") or []
    features = []

    for index, area in enumerate(service_area_list, start=1):
        service_region = area.get("serviceRegion")
        if not service_region:
            continue

        network_geometry = _convert_supermap_region_to_geojson(
            service_region=service_region,
        )
        wgs84_geometry = _transform_geojson_srid(
            db=db,
            geometry=network_geometry,
            source_srid=NETWORK_SRID,
            target_srid=4326,
        )
        features.append(
            {
                "type": "Feature",
                "geometry": wgs84_geometry,
                "properties": {
                    "id": index,
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _get_coverage_area_sq_km(
    db: Session,
    result_dataset_name: str,
) -> float:
    _validate_result_dataset_name(result_dataset_name)

    sql = text(
        """
        SELECT
            COALESCE(
                SUM(
                    ST_Area(
                        ST_SetSRID(smgeometry, :buffer_srid)
                    )
                ),
                0
            ) / 1000000.0 AS area_sq_km
        FROM public."{table_name}";
        """.format(
            table_name=result_dataset_name,
        )
    )

    row = (
        db.execute(
            sql,
            {
                "buffer_srid": BUFFER_SRID,
            },
        )
        .mappings()
        .first()
    )

    area_sq_km = row["area_sq_km"] if row else 0
    return round(float(area_sq_km), 4)


def _get_feature_collection_area_sq_km(
    db: Session,
    feature_collection: Dict[str, Any],
) -> float:
    features = feature_collection.get("features") or []
    if not features:
        return 0.0

    params = {
        "source_srid": 4326,
    }
    geometry_placeholders = []

    for index, feature in enumerate(features):
        key = "geometry_{0}".format(index)
        params[key] = json.dumps(feature["geometry"], ensure_ascii=False)
        geometry_placeholders.append(
            "ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(:{0}), :source_srid), {1})".format(
                key,
                NETWORK_SRID,
            )
        )

    sql = text(
        """
        SELECT COALESCE(
            ST_Area(
                ST_UnaryUnion(
                    ST_Collect(ARRAY[{geometries}])
                )
            ),
            0
        ) / 1000000.0 AS area_sq_km;
        """.format(
            geometries=", ".join(geometry_placeholders),
        )
    )

    row = db.execute(sql, params).mappings().first()
    area_sq_km = row["area_sq_km"] if row else 0
    return round(float(area_sq_km), 4)


def _get_poi_statistics(
    db: Session,
    result_dataset_name: str,
) -> List[Dict[str, Any]]:
    _validate_result_dataset_name(result_dataset_name)

    statistics = []

    for index, category in enumerate(POI_STAT_CATEGORY_CONFIG):
        keyword_keys = []
        poi_type_keys = []
        conditions = []
        params = {
            "buffer_srid": BUFFER_SRID,
        }

        for keyword_index, pattern in enumerate(category["keyword_patterns"]):
            key = "keyword_pattern_{0}_{1}".format(index, keyword_index)
            keyword_keys.append(key)
            params[key] = pattern

        for poi_type_index, pattern in enumerate(category["poi_type_patterns"]):
            key = "poi_type_pattern_{0}_{1}".format(index, poi_type_index)
            poi_type_keys.append(key)
            params[key] = pattern

        if keyword_keys:
            conditions.append(
                "("
                + " OR ".join(
                    ['p."关键字" ILIKE :{0}'.format(key) for key in keyword_keys]
                )
                + ")"
            )

        if poi_type_keys:
            conditions.append(
                "("
                + " OR ".join(
                    ['p."poi类型" ILIKE :{0}'.format(key) for key in poi_type_keys]
                )
                + ")"
            )

        sql = text(
            """
            SELECT COUNT(*) AS poi_count
            FROM public."{poi_table}" p
            JOIN public."{buffer_table}" b
              ON ST_Intersects(
                    ST_SetSRID(b.smgeometry, :buffer_srid),
                    ST_Transform(
                        ST_SetSRID(
                            ST_MakePoint(p.lng_wgs84, p.lat_wgs84),
                            4326
                        ),
                        :buffer_srid
                    )
                 )
            WHERE p.lng_wgs84 IS NOT NULL
              AND p.lat_wgs84 IS NOT NULL
              AND ({conditions});
            """.format(
                poi_table=POI_RELATED_TABLE,
                buffer_table=result_dataset_name,
                conditions=" OR ".join(conditions),
            )
        )

        row = db.execute(sql, params).mappings().first()
        statistics.append(
            {
                "poi_type": category["poi_type"],
                "name": category["name"],
                "count": int(row["poi_count"]) if row else 0,
            }
        )

    return statistics


def _get_poi_statistics_by_feature_collection(
    db: Session,
    feature_collection: Dict[str, Any],
) -> List[Dict[str, Any]]:
    features = feature_collection.get("features") or []
    if not features:
        return _build_empty_poi_statistics()

    statistics = []

    for index, category in enumerate(POI_STAT_CATEGORY_CONFIG):
        keyword_keys = []
        poi_type_keys = []
        conditions = []
        spatial_conditions = []
        params = {
            "source_srid": 4326,
            "target_srid": NETWORK_SRID,
        }

        for keyword_index, pattern in enumerate(category["keyword_patterns"]):
            key = "keyword_pattern_{0}_{1}".format(index, keyword_index)
            keyword_keys.append(key)
            params[key] = pattern

        for poi_type_index, pattern in enumerate(category["poi_type_patterns"]):
            key = "poi_type_pattern_{0}_{1}".format(index, poi_type_index)
            poi_type_keys.append(key)
            params[key] = pattern

        if keyword_keys:
            conditions.append(
                "("
                + " OR ".join(
                    ['p."关键字" ILIKE :{0}'.format(key) for key in keyword_keys]
                )
                + ")"
            )

        if poi_type_keys:
            conditions.append(
                "("
                + " OR ".join(
                    ['p."poi类型" ILIKE :{0}'.format(key) for key in poi_type_keys]
                )
                + ")"
            )

        for feature_index, feature in enumerate(features):
            key = "coverage_geometry_{0}".format(feature_index)
            params[key] = json.dumps(feature["geometry"], ensure_ascii=False)
            spatial_conditions.append(
                """
                ST_Intersects(
                    ST_Transform(
                        ST_SetSRID(
                            ST_GeomFromGeoJSON(:{0}),
                            :source_srid
                        ),
                        :target_srid
                    ),
                    ST_Transform(
                        ST_SetSRID(
                            ST_MakePoint(p.lng_wgs84, p.lat_wgs84),
                            4326
                        ),
                        :target_srid
                    )
                )
                """.format(key).strip()
            )

        sql = text(
            """
            SELECT COUNT(*) AS poi_count
            FROM public."{poi_table}" p
            WHERE p.lng_wgs84 IS NOT NULL
              AND p.lat_wgs84 IS NOT NULL
              AND ({category_conditions})
              AND ({spatial_conditions});
            """.format(
                poi_table=POI_RELATED_TABLE,
                category_conditions=" OR ".join(conditions),
                spatial_conditions=" OR ".join(spatial_conditions),
            )
        )

        row = db.execute(sql, params).mappings().first()
        statistics.append(
            {
                "poi_type": category["poi_type"],
                "name": category["name"],
                "count": int(row["poi_count"]) if row else 0,
            }
        )

    return statistics


def _build_empty_poi_statistics() -> List[Dict[str, Any]]:
    return [
        {
            "poi_type": category["poi_type"],
            "name": category["name"],
            "count": 0,
        }
        for category in POI_STAT_CATEGORY_CONFIG
    ]


def _convert_supermap_region_to_geojson(
    service_region: Dict[str, Any],
) -> Dict[str, Any]:
    points = service_region.get("points") or []
    parts = service_region.get("parts") or []

    if not points or not parts:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="SuperMap 路网服务区结果缺少有效面几何",
        )

    coordinates = []
    start_index = 0

    for part_size in parts:
        ring_points = points[start_index : start_index + part_size]
        ring = [[point["x"], point["y"]] for point in ring_points]
        if ring and ring[0] != ring[-1]:
            ring.append(ring[0])
        coordinates.append(ring)
        start_index += part_size

    return {
        "type": "Polygon",
        "coordinates": coordinates,
    }


def _transform_geojson_srid(
    db: Session,
    geometry: Dict[str, Any],
    source_srid: int,
    target_srid: int,
) -> Dict[str, Any]:
    sql = text(
        """
        SELECT ST_AsGeoJSON(
            ST_Transform(
                ST_SetSRID(
                    ST_GeomFromGeoJSON(:geometry_json),
                    :source_srid
                ),
                :target_srid
            )
        ) AS geometry_json;
        """
    )

    row = (
        db.execute(
            sql,
            {
                "geometry_json": json.dumps(geometry, ensure_ascii=False),
                "source_srid": source_srid,
                "target_srid": target_srid,
            },
        )
        .mappings()
        .first()
    )

    if not row or not row["geometry_json"]:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="服务区几何坐标转换失败",
        )

    return json.loads(row["geometry_json"])


def _validate_result_dataset_name(
    result_dataset_name: str,
) -> None:
    if not re.match(r"^coverage_buffer_[0-9]{14}(_[0-9]+)?$", result_dataset_name):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="缓冲区结果数据集名称不合法",
        )
