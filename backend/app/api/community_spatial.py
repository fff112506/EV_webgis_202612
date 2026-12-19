import json
import logging
from math import isfinite
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field
from psycopg2 import Error as DatabaseError

from app.core.community_database import community_connection
from app.core.config import get_settings

router = APIRouter(prefix="/spatial")

BaseLayer = Literal["wh_district", "cWH_road", "WHwater", "cWH_buildings", "charging_poi"]


def polygon_symbol(fill: str, stroke: str, opacity: float, width: float) -> str:
    return (
        f'<PolygonSymbolizer><Fill><CssParameter name="fill">{fill}</CssParameter>'
        f'<CssParameter name="fill-opacity">{opacity}</CssParameter></Fill>'
        f'<Stroke><CssParameter name="stroke">{stroke}</CssParameter>'
        f'<CssParameter name="stroke-width">{width}</CssParameter></Stroke></PolygonSymbolizer>'
    )


LAYER_SYMBOLS = {
    "wh_district": polygon_symbol("#ffffff", "#829daa", 0, 1.2),
    "WHwater": polygon_symbol("#b5d8e8", "#a2c8da", 0.65, 0.4),
    "cWH_buildings": polygon_symbol("#d5dce2", "#b7c3cc", 0.7, 0.3),
    "cWH_road": (
        '<LineSymbolizer><Stroke><CssParameter name="stroke">#a6b3bf</CssParameter>'
        '<CssParameter name="stroke-width">0.8</CssParameter></Stroke></LineSymbolizer>'
    ),
    "charging_poi": (
        '<PointSymbolizer><Graphic><Mark><WellKnownName>circle</WellKnownName>'
        '<Fill><CssParameter name="fill">#287ea5</CssParameter></Fill>'
        '<Stroke><CssParameter name="stroke">#ffffff</CssParameter></Stroke></Mark>'
        '<Size>6</Size></Graphic></PointSymbolizer>'
    ),
}


@router.get("/tiles/{layer}")
def community_map_tile(
    layer: BaseLayer,
    bbox: str = Query(alias="BBOX", max_length=160),
    width: int = Query(alias="WIDTH", ge=1, le=1024),
    height: int = Query(alias="HEIGHT", ge=1, le=1024),
    crs: Literal["EPSG:3857"] = Query(alias="CRS", default="EPSG:3857"),
) -> Response:
    try:
        bounds = [float(value) for value in bbox.split(",")]
    except ValueError as exc:
        raise HTTPException(422, "地图范围无效") from exc
    if len(bounds) != 4 or not all(isfinite(value) for value in bounds) or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
        raise HTTPException(422, "地图范围无效")

    name = f"wuhan_ev:{layer}"
    style = (
        '<StyledLayerDescriptor version="1.0.0" xmlns="http://www.opengis.net/sld">'
        f"<NamedLayer><Name>{name}</Name><UserStyle><FeatureTypeStyle><Rule>"
        f"{LAYER_SYMBOLS[layer]}</Rule></FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>"
    )
    params = {
        "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap",
        "LAYERS": name, "CRS": crs, "BBOX": ",".join(map(str, bounds)),
        "WIDTH": width, "HEIGHT": height, "FORMAT": "image/png", "TRANSPARENT": "TRUE",
        "SLD_BODY": style,
    }
    try:
        upstream = httpx.get(get_settings().community_geoserver_wms_url, params=params, timeout=8)
        upstream.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(502, "小区专题地图服务暂不可用") from exc
    if not upstream.content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(502, "小区专题地图服务未返回有效图块")
    return Response(upstream.content, media_type="image/png", headers={"Cache-Control": "public, max-age=300"})


class Analysis(BaseModel):
    mode: Literal["buffer", "region", "coverage"]
    geometry: dict
    radius: int = Field(default=800, ge=100, le=3000)
    day_type: Literal["weekday", "weekend"] = "weekday"

@router.post("/analyze")
def analyze(body: Analysis):
    g = body.geometry
    expected = "Point" if body.mode == "buffer" else "Polygon"
    if g.get("type") != expected or len(json.dumps(g)) > 100000:
        raise HTTPException(422, "几何类型或大小不符合要求")
    try:
        with community_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT ST_IsValid(g), ST_IsEmpty(g), ST_CoveredBy(g, ST_MakeEnvelope(113,29,116,32,4326)) FROM (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s),4326) g) q", (json.dumps(g),))
            valid, empty, within = cur.fetchone()
            if not valid or empty or not within:
                raise HTTPException(422, "请选择武汉附近的有效几何")
            cur.execute("""
WITH input AS (SELECT ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326),32650) g),
area AS (SELECT CASE WHEN %s='buffer' THEN ST_Buffer(g,%s) ELSE g END g FROM input),
c AS (SELECT m.community_id,m.community_name,m.balance_available,m.total_demand,m.home_supply,m.work_served,m.public_demand,m.geom,
CASE WHEN m.balance_available THEN EXISTS(SELECT 1 FROM community_analysis.public_charging_locations p WHERE ST_DWithin(p.geom_utm,ST_Transform(m.geom,32650),%s)) END covered
FROM community_analysis.community_multiscene_demand m CROSS JOIN area a WHERE m.day_type=%s AND ST_Intersects(m.geom,ST_Transform(a.g,4326))),
p AS (SELECT location_id,facility_names,geom FROM community_analysis.public_charging_locations CROSS JOIN area a WHERE ST_Intersects(geom_utm,a.g))
SELECT json_build_object('area', (SELECT ST_AsGeoJSON(ST_Transform(g,4326))::json FROM area), 'area_km2',(SELECT ST_Area(g)/1000000 FROM area),
'facility_count',(SELECT count(*) FROM p),'community_count',count(*),'valid_count',count(*) FILTER(WHERE balance_available),'covered_count',count(*) FILTER(WHERE covered),'uncovered_count',count(*) FILTER(WHERE NOT covered), 'total_demand',sum(total_demand),'home_supply',sum(home_supply),'work_served',sum(work_served),'public_demand',sum(public_demand),'uncovered_demand',coalesce(sum(public_demand) FILTER(WHERE NOT covered),0),
'features',json_build_object('type','FeatureCollection','features',coalesce(json_agg(json_build_object('type','Feature','geometry',ST_AsGeoJSON(geom)::json,'properties',json_build_object('name',community_name,'covered',covered,'kind','community'))) ,'[]'::json)),
'facilities', (SELECT json_build_object('type','FeatureCollection','features',coalesce(json_agg(json_build_object('type','Feature','geometry',ST_AsGeoJSON(geom)::json,'properties',json_build_object('name',facility_names,'kind','facility'))),'[]'::json)) FROM p)) FROM c
""", (json.dumps(g),body.mode,body.radius,body.radius,body.day_type))
            return cur.fetchone()[0]
    except DatabaseError as exc:
        logging.exception("Spatial analysis failed")
        raise HTTPException(503,"空间分析查询失败，请检查后端日志") from exc
