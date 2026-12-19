from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.charging_station_service import (
    get_charging_stations,
    get_map_stations,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["充电站"],
)


@router.get("/charging-stations/home-map")
def home_map_stations(db: Session = Depends(get_db)):
    return {"data": get_map_stations(db)}


@router.get("/charging-stations")
def list_charging_stations(
    district: Optional[str] = Query(
        default=None,
        description="按行政区名称筛选，例如：洪山区",
    ),
    db: Session = Depends(get_db),
) -> dict:
    """
    获取充电站列表。

    可选参数 district 用于按行政区筛选。
    """

    stations = get_charging_stations(
        db=db,
        district=district,
    )

    return {
        "code": 0,
        "message": "success",
        "data": stations,
    }


@router.get("/supply-analysis/facilities")
def supply_facilities(db: Session = Depends(get_db)):
    from sqlalchemy import text

    areas = (
        db.execute(
            text(
                "SELECT name,ST_Area(ST_Transform(geom,4326)::geography)/1000000 AS km2 FROM public.wh_district"
            )
        )
        .mappings()
        .all()
    )
    return {"data": {"stations": get_map_stations(db), "areas": areas}}


@router.get("/supply-analysis/operations")
def supply_operations(
    area: str = "",
    year: int = 0,
    calendar: str = "",
    station: int | None = None,
    db: Session = Depends(get_db),
):
    from app.services.supply_operations import groups, summarize

    return {"data": summarize(groups(db), area, year, calendar, station)}


@router.get("/supply-analysis/stations")
def sample_catalog(db: Session = Depends(get_db)):
    from sqlalchemy import text

    rows = (
        db.execute(
            text("""
        SELECT s.id, s.station_name AS name, d.name AS district,
               s.wgs84_lng AS lng, s.wgs84_lat AS lat
        FROM public.charging_station AS s
        LEFT JOIN public.wh_district AS d ON d.id=s.district_id
        ORDER BY s.id
    """)
        )
        .mappings()
        .all()
    )
    return {"data": rows}
