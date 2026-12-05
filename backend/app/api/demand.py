from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.demand import DemandHotspotRequest
from app.services.demand_service import (
    analyze_demand_hotspot,
    get_demand_hotspot_result,
)

router = APIRouter(
    prefix="/api/v1/demand",
    tags=["需求热点分析"],
)


@router.post("/hotspot")
async def demand_hotspot(
    request: DemandHotspotRequest,
    db: Session = Depends(get_db),
) -> dict:
    result = await analyze_demand_hotspot(
        db=db,
        request=request,
    )

    return {
        "code": 0,
        "message": "success",
        "data": result,
    }


@router.get("/hotspot/result")
async def demand_hotspot_result(
    dataset_name: str = Query(
        default="demand_hotspot_result",
        description="热点分析结果数据集名称",
    ),
) -> dict:
    result = await get_demand_hotspot_result(
        dataset_name=dataset_name,
    )

    return {
        "code": 0,
        "message": "success",
        "data": result,
    }
