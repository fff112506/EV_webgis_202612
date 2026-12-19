import gzip
import json
import logging
import threading
import time
from functools import lru_cache
from pathlib import Path as FilePath
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Request
from fastapi.responses import FileResponse, Response
from shapely.geometry import mapping, shape
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.schemas.supply_demand import SupplyDemandRequest
from app.services.area_balance import area_boundaries, area_result
from app.services.population_service import population_sources
from app.services.supply_demand_service import RESULT_DIR, analyze, get_regions

router = APIRouter(prefix="/api/v1/supply-demand", tags=["供需估算分析"])
logger = logging.getLogger(__name__)
CITY_WATER_CACHE = (
    FilePath(__file__).resolve().parents[2] / "data" / "city_water_context.json"
)
CITY_WATER_LOCK = threading.Lock()
CITY_JOB_LOCK = threading.Lock()
CITY_JOB = {}


@router.get("/city-water")
def city_water(db: Session = Depends(get_db)):
    """City-wide display geometry; analytical masks still use full precision."""
    with CITY_WATER_LOCK:
        if (
            CITY_WATER_CACHE.exists()
            and time.time() - CITY_WATER_CACHE.stat().st_mtime < 3600
        ):
            return json.loads(CITY_WATER_CACHE.read_text(encoding="utf-8"))
        result = build_city_water(db)
        CITY_WATER_CACHE.parent.mkdir(parents=True, exist_ok=True)
        temporary = CITY_WATER_CACHE.with_suffix(".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        temporary.replace(CITY_WATER_CACHE)
        return result


def build_city_water(db: Session):
    db.execute(text("SET LOCAL statement_timeout = '60000'"))
    rows = db.execute(
        text("""
        WITH city AS (
            SELECT ST_UnaryUnion(ST_Collect(ST_SimplifyPreserveTopology(ST_MakeValid(geom),0.00005))) AS geom
            FROM public.wh_district
        ), water AS (
            SELECT ST_CollectionExtract(ST_Intersection(
                ST_SimplifyPreserveTopology(ST_MakeValid(w.geom),0.00005),c.geom),3) AS geom
            FROM public."WHwater" w CROSS JOIN city c
            WHERE w.fclass IN ('water','riverbank','reservoir')
              AND ST_Intersects(w.geom,c.geom)
        )
        SELECT 'water' AS kind,ST_AsGeoJSON(geom) AS geometry FROM water WHERE NOT ST_IsEmpty(geom)
        UNION ALL SELECT 'city_boundary',ST_AsGeoJSON(geom) FROM city
    """)
    ).mappings()
    features = [
        {
            "type": "Feature",
            "geometry": json.loads(row["geometry"]),
            "properties": {"kind": row["kind"]},
        }
        for row in rows
        if row["geometry"]
    ]
    return {
        "data": {"type": "FeatureCollection", "features": features},
        "scope": "武汉市区级边界合并范围",
        "crs": "EPSG:4326",
    }


@lru_cache(maxsize=1)
def home_water_geometry(cache_modified_ns):
    context = json.loads(CITY_WATER_CACHE.read_text(encoding="utf-8"))
    features = []
    for feature in context["data"]["features"]:
        geometry = shape(feature["geometry"])
        if feature["properties"]["kind"] == "water" and geometry.area < 0.000025:
            continue
        features.append({**feature, "geometry": mapping(geometry.simplify(0.001))})
    return {"data": {"type": "FeatureCollection", "features": features}}


@router.get("/home-map")
def home_map(db: Session = Depends(get_db)):
    if not CITY_WATER_CACHE.is_file():
        city_water(db)
    return home_water_geometry(CITY_WATER_CACHE.stat().st_mtime_ns)


@router.get("/home-map/boundary")
def home_map_boundary(db: Session = Depends(get_db)):
    features = home_map(db)["data"]["features"]
    boundary = next(
        (feature for feature in features if feature["properties"]["kind"] == "city_boundary"),
        None,
    )
    if boundary is None:
        raise HTTPException(status_code=404, detail="武汉市界数据不可用")
    geometry = boundary["geometry"]
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return {
        **boundary,
        "geometry": {
            "type": "MultiLineString",
            "coordinates": [rings[0] for rings in polygons if rings],
        },
    }


@router.get("/home-map/labels")
def home_map_labels(db: Session = Depends(get_db)):
    names = ("黄陂区", "新洲区", "江夏区", "蔡甸区", "东西湖区", "洪山区")
    rows = db.execute(text("""
        SELECT name, ST_X(point) AS longitude, ST_Y(point) AS latitude
        FROM (
            SELECT name, ST_PointOnSurface(ST_Transform(geom, 4326)) AS point
            FROM public.wh_district
            WHERE name IN :names AND geom IS NOT NULL AND NOT ST_IsEmpty(geom)
        ) AS districts
        ORDER BY name
    """), {"names": names}).mappings()
    return {"data": [
        {"name": row["name"], "coordinates": [row["longitude"], row["latitude"]]}
        for row in rows
    ]}


@router.get("/home-map/roads")
def home_map_roads(db: Session = Depends(get_db)):
    geometry = db.execute(text("""
        WITH city AS MATERIALIZED (
            SELECT ST_SimplifyPreserveTopology(ST_UnaryUnion(ST_Collect(geom)), 0.0004) AS geom
            FROM public.wh_district
        ), lines AS (
            SELECT CASE WHEN ST_ContainsProperly(city.geom, r.geom) THEN r.geom
                ELSE ST_CollectionExtract(ST_Intersection(r.geom, city.geom), 2) END AS geom
            FROM public."cWH_road" r CROSS JOIN city
            WHERE r.fclass IN ('motorway', 'trunk', 'primary')
              AND ST_Intersects(r.geom, city.geom)
        )
        SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(
            ST_LineMerge(ST_Collect(geom)), 0.00018
        ), 5)
        FROM lines WHERE NOT ST_IsEmpty(geom)
    """)).scalar()
    return {"data": json.loads(geometry) if geometry else None}


@router.get("/population-sources")
def sources(db: Session = Depends(get_db)):
    return {"data": population_sources(db)}


@router.get("/context")
def context(district_id: int, boundary_only: bool = False, db: Session = Depends(get_db)):
    features = []
    queries = [
        ("boundary", "SELECT ST_SimplifyPreserveTopology(geom, 0.00006) AS geom FROM public.wh_district WHERE :district=0 OR id=:district"),
        (
            "water",
            """SELECT ST_SimplifyPreserveTopology(w.geom,0.00006) AS geom
            FROM public."WHwater" w,public.wh_district d
            WHERE d.id=:district AND ST_Intersects(w.geom,d.geom) LIMIT 1500""",
        ),
        (
            "road",
            """SELECT ST_SimplifyPreserveTopology(r.geom,0.00004) AS geom
            FROM public."cWH_road" r,public.wh_district d
            WHERE d.id=:district AND ST_Intersects(r.geom,d.geom)
            AND r.fclass IN ('motorway','trunk','primary','secondary','tertiary','residential')
            ORDER BY r.id LIMIT 5000""",
        ),
    ]
    if boundary_only:
        queries = queries[:1]
    elif district_id == 0:
        queries = [
            queries[0],
            ("road", """SELECT ST_SimplifyPreserveTopology(geom,0.00008) AS geom
                FROM public."cWH_road" WHERE fclass IN ('motorway','trunk','primary')
                ORDER BY id"""),
        ]
    for kind, sql in queries:
        rows = db.execute(
            text("SELECT ST_AsGeoJSON(geom) FROM (" + sql + ") x"),
            {"district": district_id},
        )
        features.extend(
            {
                "type": "Feature",
                "geometry": json.loads(r[0]),
                "properties": {"kind": kind},
            }
            for r in rows
            if r[0]
        )
    return {"data": {"type": "FeatureCollection", "features": features}}


@router.get("/regions")
def regions(db: Session = Depends(get_db)):
    return {"data": [{"id": 0, "name": "武汉全域", "recommended_grid_size": 1000}, *get_regions(db)]}


@router.post("/analyze")
def run_analysis(request: SupplyDemandRequest, db: Session = Depends(get_db)):
    if request.district_id == 0:
        raise HTTPException(status_code=422, detail="请通过全域后台任务接口运行武汉全域分析")
    try:
        return {"data": analyze(db, request)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        sqlstate = getattr(getattr(exc, "orig", None), "pgcode", None)
        logger.error(
            "Supply-demand query failed: %s; SQLSTATE=%s", type(exc).__name__, sqlstate
        )
        if sqlstate == "57014":
            raise HTTPException(
                status_code=503,
                detail="空间计算超时或被中止，请稍后重试或选择更大的网格",
            ) from exc
        raise HTTPException(
            status_code=503, detail="空间数据查询失败或超时，请检查数据库及数据完整性"
        ) from exc


@router.get("/tasks/{task_id}")
def task_result(http_request: Request, task_id: str = Path(pattern=r"^[0-9a-f]{32}$"), view: str = "full"):
    path = RESULT_DIR / f"{task_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="分析记录不存在")
    preview = RESULT_DIR / f"{task_id}.map.json.gz"
    if view == "map" and preview.is_file():
        if "gzip" in http_request.headers.get("accept-encoding", "").lower():
            return FileResponse(preview, media_type="application/json",
                                headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
        return Response(gzip.decompress(preview.read_bytes()), media_type="application/json",
                        headers={"Vary": "Accept-Encoding"})
    return {"data": json.loads(path.read_text(encoding="utf-8"))}


@router.get("/tasks/{task_id}/download")
def download_task(task_id: str = Path(pattern=r"^[0-9a-f]{32}$")):
    path = RESULT_DIR / f"{task_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="分析记录不存在")
    return FileResponse(path, media_type="application/json", filename=f"supply-demand-{task_id}.json")


def compute_city_job(task_id, request):
    def report_stage(stage):
        with CITY_JOB_LOCK:
            CITY_JOB["stage"] = stage

    message = None
    try:
        with SessionLocal() as db:
            analyze(db, request, task_id=task_id, report_stage=report_stage)
    except ValueError as exc:
        message = str(exc)
    except Exception:
        logger.exception("Citywide charging analysis failed for %s", task_id)
        message = "武汉全域计算失败，请重试或检查空间数据库"
    with CITY_JOB_LOCK:
        CITY_JOB.update(status="failed" if message else "complete", message=message)


@router.post("/city-jobs", status_code=202)
def start_city_job(request: SupplyDemandRequest, background: BackgroundTasks):
    if request.district_id != 0:
        raise HTTPException(status_code=422, detail="该入口只接受武汉全域分析")
    with CITY_JOB_LOCK:
        if CITY_JOB.get("status") == "running":
            if CITY_JOB["request"] == request:
                return {"data": {"task_id": CITY_JOB["task_id"], "status": "running"}}
            raise HTTPException(status_code=409, detail="已有全域任务正在计算，请稍后重试")
        task_id = uuid4().hex
        CITY_JOB.update(task_id=task_id, status="running", request=request, message=None, stage="starting")
        background.add_task(compute_city_job, task_id, request)
    return {"data": {"task_id": task_id, "status": "running"}}


@router.get("/city-jobs/latest")
def latest_city_result():
    path = RESULT_DIR / "latest-city.txt"
    task_id = path.read_text(encoding="ascii").strip() if path.is_file() else None
    return {"data": {"task_id": task_id}}


@router.get("/city-jobs/{task_id}")
def get_city_job(task_id: str = Path(pattern=r"^[0-9a-f]{32}$")):
    with CITY_JOB_LOCK:
        if CITY_JOB.get("task_id") == task_id:
            return {"data": {"task_id": task_id, "status": CITY_JOB["status"],
                             "message": CITY_JOB["message"], "stage": CITY_JOB["stage"]}}
    if (RESULT_DIR / f"{task_id}.json").is_file():
        return {"data": {"task_id": task_id, "status": "complete"}}
    raise HTTPException(status_code=404, detail="未找到全域任务，请重新运行")

from app.services.regional_balance import get_regional_result


@router.get("/tasks/{task_id}/regional")
def regional_result(
    task_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
    refresh: bool = False,
    db: Session = Depends(get_db)
):
    try:
        return {
            "data": get_regional_result(
                db, task_id, refresh
            )
        }

    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404, detail=str(exc)
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail=str(exc)
        ) from exc


@router.get("/areas")
def analysis_area_boundaries(area_id: int | None = None, version: str | None = None, district_id: int = 0,
                             db: Session = Depends(get_db)):
    try:
        return {"data": area_boundaries(db, area_id, version, district_id)}
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except SQLAlchemyError as exc:
        if getattr(getattr(exc, "orig", None), "pgcode", None) == "42P01":
            raise HTTPException(503, "请先导入片区边界数据库表") from exc
        raise


@router.get("/tasks/{task_id}/areas")
def analysis_area_result(task_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
                         area_id: int | None = None, version: str | None = None, district_id: int = 0,
                         db: Session = Depends(get_db)):
    try:
        return {"data": area_result(db, task_id, version, area_id, district_id)}
    except FileNotFoundError as exc:
        raise HTTPException(404, "未找到分析任务或片区边界") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except SQLAlchemyError as exc:
        if getattr(getattr(exc, "orig", None), "pgcode", None) == "42P01":
            raise HTTPException(503, "请先导入片区边界数据库表") from exc
        raise
