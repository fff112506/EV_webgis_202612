import json

from fastapi import HTTPException
from sqlalchemy import text

from app.core.config import get_settings
from app.schemas.coverage import CoverageAnalysisRequest, CoverageSelection
from app.services.administrative_region_service import get_administrative_regions
from app.services.charging_station_service import get_charging_stations
from app.services.coverage_network import get_network, reachable_coverage


def resolve_selected_stations(db, selection: CoverageSelection) -> list[dict]:
    if selection.type == "district":
        names = {item["name"] for item in get_administrative_regions(db)}
        if selection.district not in names:
            raise HTTPException(404, "行政区不存在")
        return get_charging_stations(db, district=selection.district)
    station_id = selection.station_ids[0]
    stations = [s for s in get_charging_stations(db) if s["id"] == station_id]
    if not stations:
        raise HTTPException(404, "充电站不存在或缺少有效坐标")
    return stations


def _collection(geometry=None):
    return {
        "type": "FeatureCollection",
        "features": ([{"type": "Feature", "geometry": geometry, "properties": {}}]
                     if geometry else []),
    }


def analyze_coverage(db, request: CoverageAnalysisRequest) -> dict:
    stations = resolve_selected_stations(db, request.selection)
    ids = [station["id"] for station in stations]
    analysis = request.analysis.model_dump()
    is_time = request.analysis.type == "network_time"
    cutoff = request.analysis.value * (1000 if request.analysis.unit == "kilometer" else 1)
    analysis["time_minute" if is_time else "distance_meter"] = cutoff
    diagnostics = {"warnings": []}
    geometry, area = None, 0.0

    if ids and request.analysis.type == "spatial_distance":
        row = db.execute(text('''
            WITH coverage AS (
                SELECT ST_UnaryUnion(ST_Collect(
                    ST_Buffer(ST_Transform(geom, 4547), :distance)
                )) AS geom
                FROM public.charging_poi WHERE id = ANY(:ids)
            )
            SELECT ST_AsGeoJSON(ST_Transform(geom, 4326), 7) AS geometry,
                   ST_Area(geom) / 1000000.0 AS area
            FROM coverage
        '''), {"ids": ids, "distance": cutoff}).mappings().one()
        geometry = json.loads(row["geometry"]) if row["geometry"] else None
        area = float(row["area"] or 0)
        analysis["coverage_method"] = "merged_station_buffers"
    elif ids:
        settings = get_settings()
        projected_stations = db.execute(text('''
            SELECT id, ST_X(ST_Transform(geom, 4547)) AS x,
                       ST_Y(ST_Transform(geom, 4547)) AS y
            FROM public.charging_poi WHERE id = ANY(:ids)
        '''), {"ids": ids}).mappings().all()
        coverage, diagnostics = reachable_coverage(
            get_network(db), projected_stations, cutoff,
            "time" if is_time else "distance",
            snap_tolerance=settings.coverage_snap_tolerance_m,
            connector_speed=settings.coverage_connector_speed_kmh,
            road_buffer=settings.coverage_road_buffer_m,
        )
        if not coverage.is_empty:
            area = coverage.area / 1000000
            geometry_json = db.execute(text('''
                SELECT ST_AsGeoJSON(ST_Transform(
                    ST_GeomFromWKB(:geometry, 4547), 4326
                ), 7)
            '''), {"geometry": coverage.wkb}).scalar_one()
            geometry = json.loads(geometry_json)
        analysis.update({
            "coverage_method": "reachable_road_buffer",
            "time_model": "maxspeed_static" if is_time else None,
        })
    else:
        diagnostics["warnings"].append("所选行政区内没有可用充电站")

    selected = _collection()
    selected["features"] = [{
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [s["longitude"], s["latitude"]]},
        "properties": {key: s.get(key) for key in ("id", "name", "district", "address")},
    } for s in stations]
    return {
        "map_result": {"selected_stations": selected, "coverage": _collection(geometry)},
        "sidebar_result": {
            "selection": request.selection.model_dump(),
            "analysis": analysis,
            "station_count": len(stations),
            "coverage_statistics": {"coverage_area_sq_km": round(area, 4)},
            "diagnostics": diagnostics,
        },
    }
