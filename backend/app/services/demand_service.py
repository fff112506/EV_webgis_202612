from typing import Any, Dict, List

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.gateways.spatial_client import spatial_client
from app.schemas.demand import DemandHotspotRequest

DEMAND_TABLE = "demand_hotspot_points"
SUPERMAP_DATASET_NAME = "cWH_demand_hotspot@PostGIS_EV"
SUPERMAP_WEIGHT_FIELD = "demand_score"
SUPERMAP_RESULT_GRID_NAME = "demand_hotspot_result"
SUPERMAP_TARGET_DATASOURCE = "PostGIS_EV"
SUPERMAP_HOTSPOT_MAP_SERVICE_URL = (
    "http://127.0.0.1:8090/iserver/services/map-EV_Platform-2/rest/maps/EV_hotspot_map"
)
SUPERMAP_HOTSPOT_MAP_NAME = "EV_hotspot_map"
DEFAULT_SEARCH_RADIUS_METER = 1000.0
DEFAULT_GRID_RESOLUTION_METER = 500.0
WUHAN_ANALYSIS_BOUNDS = {
    "left": 470000.0,
    "bottom": 3317000.0,
    "right": 603000.0,
    "top": 3472000.0,
}
ANALYSIS_BOUNDS_PADDING_METER = 3000.0


async def analyze_demand_hotspot(
    db: Session,
    request: DemandHotspotRequest,
) -> Dict[str, Any]:
    points = _get_demand_hotspot_points(db)
    hotspot_result = await _run_kernel_density(
        db=db,
        request=request,
    )

    return {
        "points": _build_feature_collection(points),
        "hotspot_result": hotspot_result,
        "statistics": _build_statistics(points),
    }


async def get_demand_hotspot_result(
    dataset_name: str = SUPERMAP_RESULT_GRID_NAME,
) -> Dict[str, Any]:
    result = await spatial_client.get_dataset_info(
        datasource_name=SUPERMAP_TARGET_DATASOURCE,
        dataset_name=dataset_name,
    )

    if result["supermap_status"] not in (200, 201):
        return {
            "dataset_name": dataset_name,
            "status": "error",
            "message": "读取热点栅格结果失败",
            "supermap_response": result,
        }

    dataset_info = result["supermap_result"].get("datasetInfo", {})
    bounds = dataset_info.get("bounds", {})

    return {
        "dataset_name": dataset_name,
        "dataset_type": dataset_info.get("type"),
        "pixel_format": dataset_info.get("pixelFormat"),
        "width": dataset_info.get("width"),
        "height": dataset_info.get("height"),
        "min_value": dataset_info.get("minValue"),
        "max_value": dataset_info.get("maxValue"),
        "no_value": dataset_info.get("noValue"),
        "bounds": {
            "left": bounds.get("left"),
            "bottom": bounds.get("bottom"),
            "right": bounds.get("right"),
            "top": bounds.get("top"),
        },
        "image_url": spatial_client.build_dataset_image_url(
            datasource_name=SUPERMAP_TARGET_DATASOURCE,
            dataset_name=dataset_name,
        ),
        "map_service_url": SUPERMAP_HOTSPOT_MAP_SERVICE_URL,
        "map_name": SUPERMAP_HOTSPOT_MAP_NAME,
        "supermap_response": result,
    }


def _get_demand_hotspot_points(
    db: Session,
) -> List[Dict[str, Any]]:
    sql = text(
        """
        SELECT
            smid,
            "poi名称" AS name,
            "poi类型" AS poi_type,
            "关键字" AS keyword,
            "所属区" AS district,
            lng_wgs84 AS longitude,
            lat_wgs84 AS latitude,
            demand_weight,
            nearby_station_count,
            demand_score
        FROM public."demand_hotspot_points"
        WHERE lng_wgs84 IS NOT NULL
          AND lat_wgs84 IS NOT NULL
          AND demand_score IS NOT NULL
        ORDER BY demand_score DESC, smid
        """
    )

    rows = db.execute(sql).mappings().all()
    return [dict(row) for row in rows]


def _build_feature_collection(
    points: List[Dict[str, Any]],
) -> Dict[str, Any]:
    features = []

    for point in points:
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [
                        float(point["longitude"]),
                        float(point["latitude"]),
                    ],
                },
                "properties": {
                    "id": int(point["smid"]),
                    "name": point["name"],
                    "district": point.get("district"),
                    "poi_type": point.get("poi_type"),
                    "keyword": point.get("keyword"),
                    "demand_weight": float(point["demand_weight"]),
                    "nearby_station_count": int(point["nearby_station_count"]),
                    "demand_score": float(point["demand_score"]),
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _build_statistics(
    points: List[Dict[str, Any]],
) -> Dict[str, Any]:
    if not points:
        return {
            "max_score": 0,
            "avg_score": 0,
            "count": 0,
        }

    max_score = max(float(point["demand_score"]) for point in points)
    avg_score = sum(float(point["demand_score"]) for point in points) / len(points)

    return {
        "max_score": round(max_score, 4),
        "avg_score": round(avg_score, 4),
        "count": len(points),
    }


async def _run_kernel_density(
    db: Session,
    request: DemandHotspotRequest,
) -> Dict[str, Any]:
    bounds = _get_demand_hotspot_bounds(db)
    search_radius_meter = (
        request.search_radius
        if request.search_radius is not None
        else DEFAULT_SEARCH_RADIUS_METER
    )
    grid_resolution_meter = (
        request.grid_resolution
        if request.grid_resolution is not None
        else DEFAULT_GRID_RESOLUTION_METER
    )
    result = await spatial_client.create_kernel_density(
        dataset_name=SUPERMAP_DATASET_NAME,
        field_name=SUPERMAP_WEIGHT_FIELD,
        result_grid_name=SUPERMAP_RESULT_GRID_NAME,
        target_datasource=SUPERMAP_TARGET_DATASOURCE,
        search_radius=search_radius_meter,
        grid_resolution=grid_resolution_meter,
        bounds=bounds,
    )

    if result["supermap_status"] in (200, 201):
        return result

    return {
        "status": "todo",
        "message": (
            "SuperMap densityanalyst 已封装，但当前 "
            "demand_hotspot_points@PostGIS_EV 数据集不可用或未发布"
        ),
        "supermap_response": result,
    }


def _get_demand_hotspot_bounds(
    db: Session,
) -> Dict[str, float]:
    point_sql = text(
        """
        SELECT
            ST_XMin(ST_Extent(smgeometry)) AS min_x,
            ST_YMin(ST_Extent(smgeometry)) AS min_y,
            ST_XMax(ST_Extent(smgeometry)) AS max_x,
            ST_YMax(ST_Extent(smgeometry)) AS max_y
        FROM public."cWH_demand_hotspot"
        WHERE smgeometry IS NOT NULL
        """
    )
    admin_sql = text(
        """
        SELECT
            ST_XMin(ST_Extent(smgeometry)) AS min_x,
            ST_YMin(ST_Extent(smgeometry)) AS min_y,
            ST_XMax(ST_Extent(smgeometry)) AS max_x,
            ST_YMax(ST_Extent(smgeometry)) AS max_y
        FROM public."cWH_administration_1"
        WHERE smgeometry IS NOT NULL
        """
    )

    point_row = db.execute(point_sql).mappings().first()
    admin_row = db.execute(admin_sql).mappings().first()

    left_values = [WUHAN_ANALYSIS_BOUNDS["left"]]
    bottom_values = [WUHAN_ANALYSIS_BOUNDS["bottom"]]
    right_values = [WUHAN_ANALYSIS_BOUNDS["right"]]
    top_values = [WUHAN_ANALYSIS_BOUNDS["top"]]

    for row in (point_row, admin_row):
        if row and row["min_x"] is not None:
            left_values.append(float(row["min_x"]))
            bottom_values.append(float(row["min_y"]))
            right_values.append(float(row["max_x"]))
            top_values.append(float(row["max_y"]))

    return {
        "left": min(
            left_values,
        )
        - ANALYSIS_BOUNDS_PADDING_METER,
        "bottom": min(
            bottom_values,
        )
        - ANALYSIS_BOUNDS_PADDING_METER,
        "right": max(
            right_values,
        )
        + ANALYSIS_BOUNDS_PADDING_METER,
        "top": max(
            top_values,
        )
        + ANALYSIS_BOUNDS_PADDING_METER,
    }
