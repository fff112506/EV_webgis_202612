import json
import logging
import threading
import time
from pathlib import Path as FilePath

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.database import get_db
from app.schemas.supply_demand import SupplyDemandRequest
from app.services.supply_demand_service import RESULT_DIR, analyze, get_regions
from app.services.population_service import population_sources

router = APIRouter(prefix="/api/v1/supply-demand", tags=["供需估算分析"])
logger = logging.getLogger(__name__)
CITY_WATER_CACHE = (
    FilePath(__file__).resolve().parents[2] / "data" / "city_water_context.json"
)
CITY_WATER_LOCK = threading.Lock()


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


@router.get("/population-sources")
def sources(db: Session = Depends(get_db)):
    return {"data": population_sources(db)}


@router.get("/context")
def context(district_id: int, db: Session = Depends(get_db)):
    features = []
    queries = [
        ("boundary", "SELECT geom FROM public.wh_district WHERE id=:district"),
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
    return {"data": get_regions(db)}


@router.post("/analyze")
def run_analysis(request: SupplyDemandRequest, db: Session = Depends(get_db)):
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
def task_result(task_id: str = Path(pattern=r"^[0-9a-f]{32}$")):
    path = RESULT_DIR / f"{task_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="分析记录不存在")
    return {"data": json.loads(path.read_text(encoding="utf-8"))}
