from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.repositories.siting_repository import SitingRepository

SUPPORTED_GENERATION_METHODS = {"grid", "poi", "demand_points"}


def validate_candidate_set_for_optimization(
    db: Session, candidate_set_id: int
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    candidate_set = repository.get_candidate_site_set(candidate_set_id)

    if not candidate_set:
        return {
            "available": False,
            "available_count": 0,
            "warnings": [],
            "errors": ["该候选点集不存在"],
        }

    errors: List[str] = []
    warnings: List[str] = []

    if candidate_set.get("candidate_area_id") is None:
        errors.append("候选点集未关联可建范围")
    if candidate_set.get("area_deleted") is True:
        errors.append("候选点集关联的可建范围不存在")
    if int(candidate_set.get("valid_count", 0)) <= 0:
        errors.append("该候选点集没有有效候选点")
    if int(candidate_set.get("enabled_count", 0)) <= 0:
        errors.append("所有候选点均已被禁用")

    available_sites = repository.get_available_candidate_points(candidate_set_id)
    if not available_sites:
        errors.append("该候选点集没有可用于模型计算的候选点")
    else:
        seen = set()
        duplicate_count = 0
        for item in available_sites:
            longitude = item.get("longitude")
            latitude = item.get("latitude")
            if longitude is None or latitude is None:
                errors.append("候选点坐标不完整")
                break
            if not (-180 <= float(longitude) <= 180 and -90 <= float(latitude) <= 90):
                errors.append("候选点存在异常坐标")
                break
            key = (round(float(longitude), 6), round(float(latitude), 6))
            if key in seen:
                duplicate_count += 1
            seen.add(key)
        if duplicate_count > 0:
            warnings.append(f"检测到 {duplicate_count} 个重复坐标点")

    return {
        "available": len(errors) == 0,
        "available_count": len(available_sites),
        "warnings": warnings,
        "errors": errors,
    }


async def initialize_candidate_generation(db: Session) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        repository.initialize_candidate_generation()
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点生成初始化失败",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )
    return {"initialized": True}


async def refresh_candidate_generation(
    db: Session,
    generation_method: str,
    administrative_region: Optional[str],
) -> Dict[str, Any]:
    if generation_method not in SUPPORTED_GENERATION_METHODS:
        raise _http_error(
            "generation_method 不支持", status.HTTP_422_UNPROCESSABLE_ENTITY
        )

    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        repository.refresh_candidate_generation(
            generation_method=generation_method,
            administrative_region=administrative_region,
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点集刷新失败",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )
    except ValueError as exc:
        raise _http_error(str(exc), status.HTTP_422_UNPROCESSABLE_ENTITY)

    return {
        "generation_method": generation_method,
        "administrative_region": administrative_region,
        "refreshed": True,
    }


async def list_candidate_areas(
    db: Session,
    administrative_region: Optional[str],
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        items = repository.list_candidate_areas(
            administrative_region=administrative_region
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选区域加载失败",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )
    return {"items": items}


async def list_candidate_site_sets(
    db: Session,
    candidate_area_id: Optional[int],
    generation_method: Optional[str],
    administrative_region: Optional[str],
    keyword: Optional[str],
    page: int,
    page_size: int,
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        result = repository.list_candidate_site_sets(
            candidate_area_id=candidate_area_id,
            generation_method=generation_method,
            administrative_region=administrative_region,
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点集加载失败，请检查数据库连接",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )

    items = []
    for item in result["items"]:
        items.append(
            {
                "candidate_set_id": item["candidate_set_id"],
                "candidate_set_name": item["candidate_set_name"],
                "candidate_area_id": item["candidate_area_id"],
                "generation_method": item["generation_method"],
                "administrative_region": item["administrative_region"],
                "total_count": int(item.get("total_count", 0)),
                "valid_count": int(item.get("valid_count", 0)),
                "invalid_count": int(item.get("invalid_count", 0)),
                "enabled_count": int(item.get("enabled_count", 0)),
                "manual_count": int(item.get("manual_count", 0)),
                "created_at": item["created_at"],
                "updated_at": item["updated_at"],
            }
        )
    return {
        "total": result["total"],
        "page": page,
        "page_size": page_size,
        "items": items,
    }


async def get_candidate_site_set_detail(
    db: Session, candidate_set_id: int
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        item = repository.get_candidate_site_set(candidate_set_id)
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点集详情加载失败",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )

    if not item:
        raise _http_error("candidate_set_id 不存在", status.HTTP_404_NOT_FOUND)

    validation = validate_candidate_set_for_optimization(db, candidate_set_id)
    return {
        "candidate_set_id": item["candidate_set_id"],
        "candidate_set_name": item["candidate_set_name"],
        "candidate_area_id": item["candidate_area_id"],
        "generation_method": item["generation_method"],
        "administrative_region": item["administrative_region"],
        "parameters": item.get("parameters_json") or {},
        "candidate_area": {
            "candidate_area_id": item["candidate_area_id"],
            "candidate_area_name": item.get("area_name"),
        },
        "statistics": {
            "total_count": int(item.get("total_count", 0)),
            "valid_count": int(item.get("valid_count", 0)),
            "invalid_count": int(item.get("invalid_count", 0)),
            "enabled_count": int(item.get("enabled_count", 0)),
            "disabled_count": int(item.get("disabled_count", 0)),
            "manual_count": int(item.get("manual_count", 0)),
            "available_count": int(validation["available_count"]),
        },
        "bounds": item.get("bounds_json") or {},
        "available_for_optimization": validation["available"],
        "unavailable_reasons": validation["errors"],
        "warnings": validation["warnings"],
    }


async def get_candidate_sites_by_set(
    db: Session,
    candidate_set_id: int,
    only_available: bool,
    include_disabled: bool,
    include_invalid: bool,
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        item = repository.get_candidate_site_set(candidate_set_id)
        if not item:
            raise _http_error("candidate_set_id 不存在", status.HTTP_404_NOT_FOUND)
        candidate_sites = repository.get_candidate_sites(
            candidate_set_id=candidate_set_id,
            only_available=only_available,
            include_disabled=include_disabled,
            include_invalid=include_invalid,
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点地图数据加载失败",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )

    return {
        "candidate_set_id": candidate_set_id,
        "count": len(candidate_sites),
        "candidate_sites": candidate_sites,
        "bounds": item.get("bounds_json") or {},
    }


async def add_manual_candidate_site(
    db: Session,
    candidate_set_id: int,
    name: Optional[str],
    longitude: float,
    latitude: float,
    administrative_region: Optional[str],
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        item = repository.get_candidate_site_set(candidate_set_id)
        if not item:
            raise _http_error("candidate_set_id 不存在", status.HTTP_404_NOT_FOUND)
        candidate_site = repository.create_manual_candidate_site(
            candidate_set_id=candidate_set_id,
            name=name,
            longitude=longitude,
            latitude=latitude,
            administrative_region=administrative_region
            or item["administrative_region"],
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "手动候选点创建失败",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )
    return {"candidate_site": candidate_site}


async def batch_update_candidate_sites(
    db: Session,
    candidate_set_id: int,
    updates: List[Dict[str, Any]],
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        item = repository.get_candidate_site_set(candidate_set_id)
        if not item:
            raise _http_error("candidate_set_id 不存在", status.HTTP_404_NOT_FOUND)
        updated_count = repository.batch_update_candidate_sites(
            candidate_set_id, updates
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点更新失败", status.HTTP_500_INTERNAL_SERVER_ERROR, {"error": str(exc)}
        )
    return {"updated_count": updated_count}


async def delete_candidate_site_set(
    db: Session, candidate_set_id: int
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    try:
        repository.ensure_tables()
        deleted = repository.soft_delete_candidate_site_set(candidate_set_id)
    except SQLAlchemyError as exc:
        raise _http_error(
            "候选点集删除失败",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {"error": str(exc)},
        )
    if not deleted:
        raise _http_error("candidate_set_id 不存在", status.HTTP_404_NOT_FOUND)
    return {"candidate_set_id": candidate_set_id}


def _http_error(
    message: str, code: int, detail: Optional[Dict[str, Any]] = None
) -> HTTPException:
    return HTTPException(
        status_code=code, detail={"message": message, "detail": detail or {}}
    )
