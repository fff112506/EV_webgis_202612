from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.demand import DemandHotspotRequest
from app.services.demand_service import analyze_demand_hotspot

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