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
