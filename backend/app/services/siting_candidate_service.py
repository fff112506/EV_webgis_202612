from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.repositories.siting_repository import SitingRepository
from app.schemas.siting import CandidatePoint, SitingCandidateQuery


async def generate_candidate_points(
    db: Session,
    query: SitingCandidateQuery,
) -> Dict[str, Any]:
    repository = SitingRepository(db)

    try:
        demand_rows = repository.get_demand_points(
            weight_field=query.demand_weight_field,
            district=query.demand_district,
            limit=query.max_demands,
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点生成失败：需求点查询异常",
            code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": str(exc)},
        )

    if not demand_rows:
        raise _http_error("候选点生成失败：需求点为空", code=status.HTTP_404_NOT_FOUND)

    candidate_rows = build_candidate_points_from_source(
        candidate_source=query.candidate_source.value,
        demand_rows=demand_rows,
        demand_district=query.demand_district,
        candidate_district=query.candidate_district,
        max_candidates=query.max_candidates,
    )

    return {
        "candidate_source": query.candidate_source.value,
        "demand_count": len(demand_rows),
        "candidate_count": len(candidate_rows),
        "candidates": [
            _serialize_candidate_point(row, query.candidate_source.value)
            for row in candidate_rows
        ],
    }


def build_candidate_points_from_source(
    candidate_source: str,
    demand_rows: List[Dict[str, Any]],
    demand_district: Optional[str],
    candidate_district: Optional[str],
    max_candidates: Optional[int],
    repository: Optional[SitingRepository] = None,
    candidate_set_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    if candidate_source == "candidate_set":
        if repository is None or candidate_set_id is None:
            raise _http_error(
                "candidate_set 参数不完整", code=status.HTTP_422_UNPROCESSABLE_ENTITY
            )
        rows = repository.get_available_candidate_points(candidate_set_id)
        if max_candidates is not None:
            rows = rows[:max_candidates]
        if not rows:
            raise _http_error(
                "该候选点集没有可用于模型计算的候选点",
                code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return rows

    if candidate_source != "demand_points":
        raise _http_error(
            "当前版本仅支持 demand_points 生成候选点，后续可扩展 candidate_table、candidate_grid、candidate_poi 等来源",
            code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    rows = demand_rows
    district = candidate_district or demand_district
    if district:
        rows = [row for row in rows if row.get("district") == district]
    if max_candidates is not None:
        rows = rows[:max_candidates]
    if not rows:
        raise _http_error("候选点为空", code=status.HTTP_404_NOT_FOUND)
    return rows


def _serialize_candidate_point(
    row: Dict[str, Any],
    candidate_source: str,
) -> CandidatePoint:
    return CandidatePoint(
        site_id=int(row["demand_id"]),
        name=row.get("name"),
        district=row.get("district"),
        longitude=float(row["longitude"]),
        latitude=float(row["latitude"]),
        x=None,
        y=None,
        demand_score=float(row["demand_score"])
        if row.get("demand_score") is not None
        else None,
        candidate_source=candidate_source,
        geometry={
            "type": "Point",
            "coordinates": [float(row["longitude"]), float(row["latitude"])],
        },
    )


def _http_error(
    message: str,
    code: int,
    detail: Optional[Dict[str, Any]] = None,
) -> HTTPException:
    return HTTPException(
        status_code=code, detail={"message": message, "detail": detail or {}}
    )
