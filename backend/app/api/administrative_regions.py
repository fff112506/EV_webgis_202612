from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.administrative_region_service import (
    get_administrative_regions,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["行政区"],
)


@router.get("/administrative-regions")
def list_administrative_regions(
    db: Session = Depends(get_db),
) -> dict:
    """
    获取武汉市区级行政区列表。
    """

    regions = get_administrative_regions(db)

    return {
        "code": 0,
        "message": "success",
        "data": regions,
    }
