from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.siting import (
    CandidateGenerationRefreshRequest,
    CandidateSiteBatchUpdateRequest,
    CandidateSiteCreateRequest,
    CandidateSource,
    LegacySchemeImportRequest,
    SitingCandidateQuery,
    SitingModelType,
    SitingOptimizeBusinessRequest,
    SitingSchemeAnalysisRequest,
    SitingSchemeCompareRequest,
    SitingSchemeRenameRequest,
)
from app.services.candidate_set_service import (
    add_manual_candidate_site,
    batch_update_candidate_sites,
    delete_candidate_site_set,
    get_candidate_site_set_detail,
    get_candidate_sites_by_set,
    initialize_candidate_generation,
    list_candidate_areas,
    list_candidate_site_sets,
    refresh_candidate_generation,
)
from app.services.siting_candidate_service import generate_candidate_points
from app.services.siting_service import (
    analyze_scheme,
    compare_schemes,
    delete_scheme,
    get_models,
    get_scheme_analysis,
    get_scheme_detail,
    get_scheme_map,
    import_legacy_schemes,
    list_schemes,
    optimize_siting,
    rename_scheme,
)

router = APIRouter(prefix="/api/v1/siting", tags=["充电设施智能选址规划"])


@router.post("/candidate-generation/initialize", summary="初始化候选点生成数据")
async def siting_candidate_generation_initialize(
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await initialize_candidate_generation(db)
    return JSONResponse(
        jsonable_encoder(
            {"success": True, "message": "候选点生成初始化完成", "data": data}
        )
    )


@router.post("/candidate-generation/refresh", summary="按方式刷新候选点集")
async def siting_candidate_generation_refresh(
    request: CandidateGenerationRefreshRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await refresh_candidate_generation(
        db=db,
        generation_method=request.generation_method.value,
        administrative_region=request.administrative_region,
    )
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "候选点集刷新完成", "data": data})
    )


@router.get("/candidate-areas", summary="获取候选区域列表")
async def siting_candidate_areas(
    administrative_region: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await list_candidate_areas(
        db=db, administrative_region=administrative_region
    )
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "候选区域查询成功", "data": data})
    )


@router.get("/candidate-site-sets", summary="获取候选点集列表")
async def siting_candidate_site_sets(
    candidate_area_id: Optional[int] = Query(default=None),
    generation_method: Optional[str] = Query(default=None),
    administrative_region: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await list_candidate_site_sets(
        db=db,
        candidate_area_id=candidate_area_id,
        generation_method=generation_method,
        administrative_region=administrative_region,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "候选点集查询成功", "data": data})
    )


@router.get("/candidate-site-sets/{candidate_set_id}", summary="获取候选点集详情")
async def siting_candidate_site_set_detail(
    candidate_set_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await get_candidate_site_set_detail(db, candidate_set_id)
    return JSONResponse(
        jsonable_encoder(
            {"success": True, "message": "候选点集详情查询成功", "data": data}
        )
    )


@router.delete("/candidate-site-sets/{candidate_set_id}", summary="删除候选点集")
async def siting_candidate_site_set_delete(
    candidate_set_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await delete_candidate_site_set(db, candidate_set_id)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "候选点集删除成功", "data": data})
    )


@router.get(
    "/candidate-site-sets/{candidate_set_id}/sites", summary="获取候选点集候选点"
)
async def siting_candidate_sites_by_set(
    candidate_set_id: int,
    only_available: bool = Query(default=True),
    include_disabled: bool = Query(default=False),
    include_invalid: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await get_candidate_sites_by_set(
        db=db,
        candidate_set_id=candidate_set_id,
        only_available=only_available,
        include_disabled=include_disabled,
        include_invalid=include_invalid,
    )
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "候选点查询成功", "data": data})
    )


@router.post(
    "/candidate-site-sets/{candidate_set_id}/sites/manual", summary="手动新增候选点"
)
async def siting_candidate_site_manual_create(
    candidate_set_id: int,
    request: CandidateSiteCreateRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await add_manual_candidate_site(
        db=db,
        candidate_set_id=candidate_set_id,
        name=request.name,
        longitude=request.longitude,
        latitude=request.latitude,
        administrative_region=request.administrative_region,
    )
    return JSONResponse(
        jsonable_encoder(
            {"success": True, "message": "手动候选点创建成功", "data": data}
        )
    )


@router.patch("/candidate-site-sets/{candidate_set_id}/sites", summary="批量更新候选点")
async def siting_candidate_sites_batch_update(
    candidate_set_id: int,
    request: CandidateSiteBatchUpdateRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await batch_update_candidate_sites(
        db=db,
        candidate_set_id=candidate_set_id,
        updates=[item.model_dump(exclude_none=True) for item in request.updates],
    )
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "候选点更新成功", "data": data})
    )


@router.get("/candidates", summary="生成候选点预览")
async def siting_candidates(
    candidate_source: CandidateSource = Query(default=CandidateSource.DEMAND_POINTS),
    demand_weight_field: str = Query(default="demand_score"),
    demand_district: Optional[str] = Query(default=None),
    candidate_district: Optional[str] = Query(default=None),
    max_demands: Optional[int] = Query(default=1000),
    max_candidates: Optional[int] = Query(default=300),
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await generate_candidate_points(
        db,
        SitingCandidateQuery(
            candidate_source=candidate_source,
            demand_weight_field=demand_weight_field,
            demand_district=demand_district,
            candidate_district=candidate_district,
            max_demands=max_demands,
            max_candidates=max_candidates,
        ),
    )
    return JSONResponse(
        jsonable_encoder(
            {"success": True, "message": "候选点预览生成完成", "data": data}
        )
    )


@router.get("/models", summary="获取模型元数据")
async def siting_models() -> JSONResponse:
    data = await get_models()
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "", "data": data})
    )


@router.post("/optimize", summary="执行选址优化")
async def siting_optimize(
    request: SitingOptimizeBusinessRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await optimize_siting(db, request)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "选址计算完成", "data": data})
    )


@router.post("/legacy-schemes/import", summary="导入主平台选址方案")
async def siting_legacy_scheme_import(
    request: LegacySchemeImportRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await import_legacy_schemes(db, request)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "方案已同步", "data": data})
    )


@router.get("/schemes", summary="获取方案列表")
async def siting_schemes(
    model_type: Optional[SitingModelType] = Query(default=None),
    scheme_name: Optional[str] = Query(default=None),
    created_at: Optional[str] = Query(default=None, description="按 YYYY-MM-DD 过滤"),
    include_scores: bool = Query(default=False, description="返回独立于比选对象的方案库评分"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await list_schemes(
        db,
        model_type.value if model_type else None,
        scheme_name,
        created_at,
        include_scores=include_scores,
    )
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "", "data": data})
    )


@router.get("/schemes/{scheme_id}", summary="获取单个方案详情")
async def siting_scheme_detail(
    scheme_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await get_scheme_detail(db, scheme_id)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "", "data": data})
    )


@router.post("/schemes/{scheme_id}/analyze", summary="生成单个方案详细分析")
async def siting_scheme_analyze(
    scheme_id: int,
    request: SitingSchemeAnalysisRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await analyze_scheme(db, scheme_id, request)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "方案分析生成完成", "data": data})
    )


@router.get("/schemes/{scheme_id}/analysis", summary="获取单个方案详细分析")
async def siting_scheme_analysis(
    scheme_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await get_scheme_analysis(db, scheme_id)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "", "data": data})
    )


@router.get("/schemes/{scheme_id}/map", summary="获取方案地图数据")
async def siting_scheme_map(
    scheme_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await get_scheme_map(db, scheme_id)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "", "data": data})
    )


@router.delete("/schemes/{scheme_id}", summary="删除方案")
async def siting_scheme_delete(
    scheme_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await delete_scheme(db, scheme_id)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "方案删除成功", "data": data})
    )


@router.patch("/schemes/{scheme_id}", summary="修改方案名称")
async def siting_scheme_rename(
    scheme_id: int,
    request: SitingSchemeRenameRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await rename_scheme(db, scheme_id, request.scheme_name)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "方案名称更新成功", "data": data})
    )


@router.post("/schemes/compare", summary="对比多个方案")
async def siting_scheme_compare(
    request: SitingSchemeCompareRequest,
    db: Session = Depends(get_db),
) -> JSONResponse:
    data = await compare_schemes(db, request.scheme_ids)
    return JSONResponse(
        jsonable_encoder({"success": True, "message": "", "data": data})
    )
