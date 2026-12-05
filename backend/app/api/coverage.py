from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.coverage import CoverageAnalysisRequest
from app.services.coverage_service import analyze_coverage, resolve_selected_stations

router = APIRouter(
    prefix="/api/v1/coverage",
    tags=["服务覆盖分析"],
)


@router.post("/validate")
def validate_coverage_request(
    request: CoverageAnalysisRequest,
    db: Session = Depends(get_db),
):
    stations = resolve_selected_stations(
        db=db,
        selection=request.selection,
    )

    return {
        "code": 0,
        "message": "请求参数验证成功",
        "data": {
            "selection": request.selection.model_dump(),
            "analysis": request.analysis.model_dump(),
            "station_count": len(stations),
            "stations": stations,
        },
    }


@router.post("/analyze")
async def analyze_coverage_request(
    request: CoverageAnalysisRequest,
    db: Session = Depends(get_db),
) -> dict:
    result = await analyze_coverage(
        db=db,
        request=request,
    )

    return {
        "code": 0,
        "message": "success",
        "data": result,
    }
