import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config.model_defaults import (
    DEFAULT_DEMAND_WEIGHT_FIELD,
    DEFAULT_MAX_CANDIDATES,
    DEFAULT_MAX_DEMANDS,
    get_model_catalog,
    resolve_model_parameters,
)
from app.core.config import get_settings
from app.gateways.spatial_client import spatial_client
from app.repositories.siting_repository import SitingRepository
from app.schemas.siting import (
    Bounds,
    DemandPoint,
    ExistingStation,
    LegacySchemeImportRequest,
    MapResult,
    SchemeSummary,
    SelectedSite,
    SitingMetrics,
    SitingOptimizeBusinessRequest,
    SitingOptimizeRequest,
    SitingResultData,
    SitingSchemeAnalysisRequest,
)
from app.services.evaluation.evaluation_service import evaluate_scheme_policy, evaluate_schemes
from app.services.optimizers.siting_models import run_location_model
from app.services.siting_candidate_service import build_candidate_points_from_source

AVERAGE_SITE_COST = 800000.0
DEFAULT_COVERAGE_RADIUS_METERS = 1500.0
EXISTING_STATION_EXCLUSION_DISTANCE_METER = 150.0
ANALYSIS_DATASET_SRID = 4547

settings = get_settings()


async def get_models() -> Dict[str, Any]:
    return get_model_catalog()


async def import_legacy_schemes(
    db: Session,
    request: LegacySchemeImportRequest,
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()

    model_type_map = {
        "Dynamic Game Theory": "dynamic_game",
        "K-Means": "kmeans",
        "P-Median (Greedy)": "p_median",
        "MCLP": "mclp",
        "K-Center": "k_center",
        "Simulated Annealing": "simulated_annealing",
    }
    grouped_results: Dict[str, List[Any]] = {}
    for item in request.results:
        grouped_results.setdefault(item.algorithm, []).append(item)

    try:
        total_cost = max(float(request.parameters.get("budget") or 0), 0) * 10000
    except (TypeError, ValueError):
        total_cost = 0

    imported = []
    for algorithm, items in grouped_results.items():
        model_type = model_type_map.get(algorithm, "multi_objective")
        existing_id = db.execute(
            text(
                """
                SELECT id
                FROM public.siting_schemes
                WHERE parameters_json ->> 'legacy_report_id' = :report_id
                  AND model_type = :model_type
                LIMIT 1
                """
            ),
            {"report_id": str(request.report_id), "model_type": model_type},
        ).scalar()
        if existing_id:
            imported.append({"scheme_id": int(existing_id), "model_type": model_type})
            continue

        site_cost = total_cost / len(items) if items else 0
        selected_sites = []
        for index, item in enumerate(items, start=1):
            selected_sites.append(
                {
                    "site_id": index,
                    "name": item.category or f"推荐点位{index}",
                    "longitude": item.lng,
                    "latitude": item.lat,
                    "x": None,
                    "y": None,
                    "demand_score": item.base_weight,
                    "assigned_demand": 0,
                    "service_count": 0,
                    "estimated_cost": site_cost,
                    "district": None,
                    "is_new_site": True,
                    "recommendation_level": None,
                    "geometry": {
                        "type": "Point",
                        "coordinates": [item.lng, item.lat],
                    },
                }
            )

        scheme_name = request.report_name
        if len(grouped_results) > 1:
            scheme_name = f"{request.report_name} · {algorithm}"
        scheme_id = repository.save_scheme(
            scheme={
                "scheme_name": scheme_name[:100],
                "model_type": model_type,
                "model_status": "imported",
                "site_count": len(selected_sites),
                "objective_value": float(np.mean([item.final_score for item in items])),
                "runtime_seconds": 0,
                "parameters_json": {
                    **request.parameters,
                    "legacy_report_id": request.report_id,
                    "legacy_algorithm": algorithm,
                    "metrics": {
                        "total_demand": 0,
                        "covered_demand": 0,
                        "coverage_rate": 0,
                        "average_distance": 0,
                        "maximum_distance": 0,
                        "total_cost": total_cost,
                        "cost_per_site": site_cost,
                        "cost_per_covered_demand": 0,
                        "fairness_index": None,
                        "uncovered_demand_count": 0,
                        "total_demand_points": 0,
                        "covered_demand_points": 0,
                        "sampled_demand_points": 0,
                    },
                },
                "coverage_rate": 0,
                "average_distance": 0,
                "maximum_distance": 0,
                "total_cost": total_cost,
                "fairness_index": None,
            },
            selected_sites=selected_sites,
            assignments=[],
        )
        imported.append({"scheme_id": scheme_id, "model_type": model_type})

    return {"schemes": imported}


async def list_schemes(
    db: Session,
    model_type: Optional[str],
    scheme_name: Optional[str],
    created_at: Optional[str],
    include_scores: bool = False,
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    rows = repository.list_schemes(
        model_type=model_type, scheme_name=scheme_name, created_at=created_at
    )
    if include_scores and rows:
        evaluations = {
            detail["scheme_id"]: evaluate_scheme_policy(detail)["policy_score"]
            for detail in _scheme_evaluation_details(repository, rows)
        }
        for row in rows:
            row["library_score"] = evaluations.get(row["scheme_id"])
    return {"schemes": rows}


async def get_scheme_detail(db: Session, scheme_id: int) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    row = repository.get_scheme(scheme_id)
    if not row:
        raise _http_error("方案不存在", code=status.HTTP_404_NOT_FOUND)
    return _hydrate_saved_scheme(row).model_dump()


async def delete_scheme(db: Session, scheme_id: int) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    if not repository.delete_scheme(scheme_id):
        raise _http_error("方案不存在", code=status.HTTP_404_NOT_FOUND)
    return {"scheme_id": scheme_id}


async def rename_scheme(
    db: Session, scheme_id: int, scheme_name: str
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    if not repository.rename_scheme(scheme_id, scheme_name):
        raise _http_error("方案不存在", code=status.HTTP_404_NOT_FOUND)
    return {"scheme_id": scheme_id, "scheme_name": scheme_name}


def _scheme_evaluation_details(
    repository: SitingRepository, rows: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    try:
        # Fairness is evaluated against the complete Wuhan demand dataset,
        # rather than the optimization sample stored in an individual scheme.
        all_demand_rows, _ = repository.get_evaluation_demand_points(DEFAULT_DEMAND_WEIGHT_FIELD)
    except SQLAlchemyError as exc:
        raise _http_error(
            "行政区公平性评价数据读取失败",
            code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": str(exc)},
        )

    details = []
    for row in rows:
        detail_row = repository.get_scheme(int(row["scheme_id"]))
        if not detail_row:
            continue
        result_data = _hydrate_saved_scheme(detail_row)
        details.append(
            _build_compare_item(
                row,
                result_data,
                scheme_row=detail_row,
                demand_rows=all_demand_rows,
            )
        )
    return details


async def compare_schemes(db: Session, scheme_ids: List[int]) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    rows = repository.get_scheme_metrics(scheme_ids)
    if not rows:
        raise _http_error("未查询到可对比方案", code=status.HTTP_404_NOT_FOUND)
    details = _scheme_evaluation_details(repository, rows)
    if not details:
        raise _http_error("未查询到可对比方案详情", code=status.HTTP_404_NOT_FOUND)

    ahp_result = _build_ahp_model()
    evaluation_result = evaluate_schemes(details)
    scored_items = evaluation_result["schemes"]
    metric_names = [
        "demand_coverage_rate",
        "demand_weight_coverage_rate",
        "average_service_distance",
        "maximum_service_distance",
        "balance_index",
        "recommended_site_count",
        "covered_demand_points",
        "total_demand_points",
        "service_radius",
        "estimated_investment",
        "comprehensive_score",
    ]

    return {
        "schemes": scored_items,
        "metric_names": metric_names,
        "weights": {
            "coverage": evaluation_result["weights"]["coverage"],
            "service_efficiency": evaluation_result["weights"]["distance"],
            "spatial_balance": evaluation_result["weights"]["balance"],
            "cost": evaluation_result["weights"]["cost"],
            "feasibility": evaluation_result["weights"]["feasibility"],
        },
        "score_method": evaluation_result["method"],
        "ahp": ahp_result,
        "evaluation": {
            "method": evaluation_result["method"],
            "weights": evaluation_result["weights"],
        },
        "comparison": [
            {
                "scheme_id": item["scheme_id"],
                "scheme_name": item["scheme_name"],
                "metrics": {name: item["metrics"].get(name) for name in metric_names},
            }
            for item in scored_items
        ],
        "best_scheme": scored_items[0] if scored_items else None,
        "recommendation": evaluation_result["recommendation"],
    }


async def get_scheme_map(db: Session, scheme_id: int) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    row = repository.get_scheme(scheme_id)
    if not row:
        raise _http_error("方案不存在", code=status.HTTP_404_NOT_FOUND)

    result_data = _hydrate_saved_scheme(row)
    saved_analysis = repository.get_scheme_analysis(scheme_id)
    saved_map = saved_analysis.get("map_result_json") if saved_analysis else {}
    service_areas = (saved_map or {}).get(
        "service_areas"
    ) or _empty_feature_collection()
    blind_spots = (saved_map or {}).get("blind_spots") or _empty_feature_collection()

    demand_points = (saved_map or {}).get("demand_points")
    if not demand_points:
        demand_points = {
            "type": "FeatureCollection",
            "features": [
                _point_feature(
                    _assignment_geometry(item).get("coordinates", [[None, None]])[0][0],
                    _assignment_geometry(item).get("coordinates", [[None, None]])[0][1],
                    {
                        "demand_id": _assignment_value(item, "demand_id"),
                        "site_id": _assignment_value(item, "site_id"),
                        "distance": _assignment_value(item, "distance"),
                        "demand_weight": _assignment_value(item, "demand_weight"),
                    },
                )
                for item in result_data.assignment_lines
                if _assignment_geometry(item).get("coordinates")
            ],
        }

    return {
        "scheme": result_data.scheme.model_dump(),
        "metrics": result_data.metrics.model_dump(),
        "map_result": result_data.map_result.model_dump(),
        "layers": {
            "recommended_sites": {
                "type": "FeatureCollection",
                "features": [
                    _point_feature(
                        site.longitude,
                        site.latitude,
                        {
                            "site_id": site.site_id,
                            "name": site.name,
                            "district": site.district,
                            "service_count": site.service_count,
                            "assigned_demand": site.assigned_demand,
                            "estimated_cost": site.estimated_cost,
                            "recommendation_level": site.recommendation_level,
                        },
                    )
                    for site in result_data.selected_sites
                ],
            },
            "service_areas": service_areas,
            "blind_spots": blind_spots,
            "assignment_lines": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": _assignment_geometry(item),
                        "properties": {
                            "demand_id": _assignment_value(item, "demand_id"),
                            "site_id": _assignment_value(item, "site_id"),
                            "distance": _assignment_value(item, "distance"),
                            "travel_time": _assignment_value(item, "travel_time"),
                            "demand_weight": _assignment_value(item, "demand_weight"),
                        },
                    }
                    for item in result_data.assignment_lines
                ],
            },
            "demand_points": demand_points,
        },
        "source": {
            "uses_saved_scheme": True,
            "uses_saved_analysis": bool(saved_analysis),
            "rerun_model": False,
        },
    }


def _record_value(record: Any, name: str, default: Any = None) -> Any:
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def _normalize_admin_district(value: Any) -> Optional[str]:
    """Return an administrative district name, never a street-level name."""
    if value is None:
        return None
    district = str(value).strip()
    if not district:
        return None
    if district.startswith("武汉市"):
        district = district[3:]
    if district in {"武汉", "武汉市", "全市"}:
        return None
    if any(token in district for token in ("街道", "社区", "乡", "镇")):
        return None
    return district


def _jain_fairness_index(values: List[float]) -> Optional[float]:
    """Calculate Jain's fairness score on the public 0..100 scale."""
    clean_values = []
    for value in values:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            continue
        if np.isfinite(numeric):
            clean_values.append(max(0.0, numeric))

    # A single region or an all-zero coverage vector is not an evaluation.
    if len(clean_values) < 2:
        return None
    total = sum(clean_values)
    square_total = sum(value * value for value in clean_values)
    if total <= 0 or square_total <= 0:
        return None

    index = (total * total) / (len(clean_values) * square_total)
    return round(max(0.0, min(100.0, index * 100.0)), 2)


def _district_fairness_from_assignments(
    demand_points: List[DemandPoint],
    assignment_lines: List[Dict[str, Any]],
    service_radius: Optional[float],
) -> Optional[float]:
    """Calculate district coverage from saved demand-to-site assignments."""
    if service_radius is None or float(service_radius) <= 0:
        return None

    points_by_id: Dict[int, DemandPoint] = {
        int(point.demand_id): point
        for point in demand_points
        if _normalize_admin_district(point.district) is not None
    }
    if not points_by_id:
        return None

    assignment_by_demand: Dict[int, Dict[str, Any]] = {}
    for line in assignment_lines:
        demand_id = _record_value(line, "demand_id")
        if demand_id is None:
            continue
        assignment_by_demand.setdefault(int(demand_id), line)

    district_totals: Dict[str, float] = {}
    district_covered: Dict[str, float] = {}
    for demand_id, point in points_by_id.items():
        district = _normalize_admin_district(point.district)
        if district is None:
            continue
        weight = max(float(point.demand_weight or 1.0), 0.0)
        district_totals[district] = district_totals.get(district, 0.0) + weight
        assignment = assignment_by_demand.get(demand_id)
        if assignment is None:
            continue
        try:
            distance = float(_record_value(assignment, "distance"))
        except (TypeError, ValueError):
            continue
        if distance <= float(service_radius):
            district_covered[district] = district_covered.get(district, 0.0) + weight

    coverage_levels = [
        district_covered.get(district, 0.0) / total
        for district, total in district_totals.items()
        if total > 0
    ]
    return _jain_fairness_index(coverage_levels)


def _coverage_stats_from_rows(
    demand_rows: List[Dict[str, Any]],
    selected_sites: List[SelectedSite],
    service_radius: Optional[float],
) -> Optional[Dict[str, float]]:
    """Evaluate point and weighted coverage against the complete demand set."""
    if (
        service_radius is None
        or float(service_radius) <= 0
        or not demand_rows
        or not selected_sites
    ):
        return None

    valid_sites = [
        site
        for site in selected_sites
        if site.longitude is not None and site.latitude is not None
    ]
    valid_rows = []
    for row in demand_rows:
        longitude = _record_value(row, "longitude")
        latitude = _record_value(row, "latitude")
        if longitude is None or latitude is None:
            continue
        try:
            weight = float(
                _record_value(row, "demand_weight", _record_value(row, "weight", 1.0))
                or 1.0
            )
            valid_rows.append((float(longitude), float(latitude), max(0.0, weight)))
        except (TypeError, ValueError):
            continue

    if not valid_sites or not valid_rows:
        return None

    demand_coords = np.asarray([[row[0], row[1]] for row in valid_rows], dtype=float)
    site_coords = np.asarray(
        [[float(site.longitude), float(site.latitude)] for site in valid_sites],
        dtype=float,
    )
    nearest_distances = np.min(
        _haversine_distance_matrix(demand_coords, site_coords), axis=1
    )
    covered_mask = nearest_distances <= float(service_radius)
    weights = np.asarray([row[2] for row in valid_rows], dtype=float)
    total_weight = float(weights.sum())
    covered_weight = float(weights[covered_mask].sum())
    return {
        "point_coverage_rate": float(covered_mask.mean()),
        "weight_coverage_rate": covered_weight / total_weight
        if total_weight > 0
        else 0.0,
        "covered_demand_points": float(covered_mask.sum()),
        "total_demand_points": float(len(valid_rows)),
        "average_distance": float(np.mean(nearest_distances)),
        "maximum_distance": float(np.max(nearest_distances)),
    }


def _district_fairness_from_rows(
    demand_rows: List[Dict[str, Any]],
    selected_sites: List[SelectedSite],
    service_radius: Optional[float],
) -> Optional[float]:
    """Calculate fairness from district-level weighted coverage, not site loads."""
    if (
        service_radius is None
        or float(service_radius) <= 0
        or not demand_rows
        or not selected_sites
    ):
        return None

    valid_sites = [
        site
        for site in selected_sites
        if site.longitude is not None and site.latitude is not None
    ]
    if not valid_sites:
        return None

    valid_rows = []
    for row in demand_rows:
        district = _normalize_admin_district(_record_value(row, "district"))
        longitude = _record_value(row, "longitude")
        latitude = _record_value(row, "latitude")
        if district is None or longitude is None or latitude is None:
            continue
        try:
            weight = float(
                _record_value(row, "demand_weight", _record_value(row, "weight", 1.0))
                or 1.0
            )
            valid_rows.append(
                (district, float(longitude), float(latitude), max(0.0, weight))
            )
        except (TypeError, ValueError):
            continue

    if not valid_rows:
        return None

    demand_coords = np.asarray([[row[1], row[2]] for row in valid_rows], dtype=float)
    site_coords = np.asarray(
        [[float(site.longitude), float(site.latitude)] for site in valid_sites],
        dtype=float,
    )
    nearest_distances = np.min(
        _haversine_distance_matrix(demand_coords, site_coords), axis=1
    )
    district_totals: Dict[str, float] = {}
    district_covered: Dict[str, float] = {}
    for row, nearest_distance in zip(valid_rows, nearest_distances):
        district, _, _, weight = row
        district_totals[district] = district_totals.get(district, 0.0) + weight
        if float(nearest_distance) <= float(service_radius):
            district_covered[district] = district_covered.get(district, 0.0) + weight

    coverage_levels = [
        district_covered.get(district, 0.0) / total
        for district, total in district_totals.items()
        if total > 0
    ]
    return _jain_fairness_index(coverage_levels)


def _extract_saved_service_radius(
    scheme_row: Optional[Dict[str, Any]],
) -> Optional[float]:
    if not scheme_row:
        return None
    scheme = scheme_row.get("scheme", scheme_row)
    parameters = scheme.get("parameters_json") if isinstance(scheme, dict) else None
    if isinstance(parameters, str):
        try:
            parameters = json.loads(parameters)
        except (TypeError, ValueError):
            return None
    user_parameters = (
        parameters.get("user_parameters", {}) if isinstance(parameters, dict) else {}
    )
    radius = user_parameters.get("service_radius")
    try:
        if isinstance(parameters, dict) and parameters.get("legacy_report_id") is not None:
            max_dist = float(parameters.get("max_dist") or 0)
            if max_dist > 0:
                return min(20.0, max(0.1, max_dist)) * 1000.0
        if radius is not None:
            return float(radius) if float(radius) > 0 else None
        # Historical schemes may not have persisted a radius. The platform's
        # coverage definition is the 1500m buffer, unless the scheme is a
        # travel-time model where a meter radius would be misleading.
        if user_parameters.get("max_service_time") is not None:
            return None
        return DEFAULT_COVERAGE_RADIUS_METERS
    except (TypeError, ValueError):
        return None


def _build_compare_item(
    row: Dict[str, Any],
    result_data: SitingResultData,
    scheme_row: Optional[Dict[str, Any]] = None,
    demand_rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    assignment_weights = [
        float(_assignment_value(item, "demand_weight", 0.0))
        for item in result_data.assignment_lines
    ]
    covered_assignments = [
        item
        for item in result_data.assignment_lines
        if float(_assignment_value(item, "distance", 0.0)) >= 0
    ]
    total_assignment_weight = sum(assignment_weights)
    covered_weight = sum(
        float(_assignment_value(item, "demand_weight", 0.0))
        for item in covered_assignments
    )
    service_radius = _extract_saved_service_radius(scheme_row)
    coverage_stats = _coverage_stats_from_rows(
        demand_rows or [],
        result_data.selected_sites,
        service_radius,
    )
    demand_coverage_rate = (
        coverage_stats["point_coverage_rate"]
        if coverage_stats is not None
        else float(row.get("coverage_rate") or result_data.metrics.coverage_rate or 0.0)
    )
    demand_weight_coverage_rate = (
        coverage_stats["weight_coverage_rate"]
        if coverage_stats is not None
        else (
            covered_weight / total_assignment_weight
            if total_assignment_weight > 0
            else demand_coverage_rate
        )
    )
    average_service_distance = (
        coverage_stats["average_distance"]
        if coverage_stats is not None
        else float(row.get("average_distance") or 0.0)
    )
    maximum_service_distance = (
        coverage_stats["maximum_distance"]
        if coverage_stats is not None
        else float(row.get("maximum_distance") or 0.0)
    )
    balance_index = _district_fairness_from_rows(
        demand_rows or [],
        result_data.selected_sites,
        service_radius,
    )

    metrics = {
        "demand_coverage_rate": round(demand_coverage_rate, 4),
        "demand_weight_coverage_rate": round(float(demand_weight_coverage_rate), 4),
        "average_service_distance": round(average_service_distance, 4),
        "maximum_service_distance": round(maximum_service_distance, 4),
        "balance_index": balance_index,
        "recommended_site_count": int(
            row.get("site_count") or len(result_data.selected_sites)
        ),
        "covered_demand_points": int(
            coverage_stats["covered_demand_points"] if coverage_stats is not None else 0
        ),
        "total_demand_points": int(
            coverage_stats["total_demand_points"]
            if coverage_stats is not None
            else len(demand_rows or [])
        ),
        "service_radius": service_radius,
        "estimated_investment": round(float(row.get("total_cost") or 0.0), 4),
        "objective_value": round(float(row.get("objective_value") or 0.0), 4),
        "runtime_seconds": round(float(row.get("runtime_seconds") or 0.0), 4),
    }
    return {
        "scheme_id": int(row["scheme_id"]),
        "scheme_name": row["scheme_name"],
        "model_type": row["model_type"],
        "metrics": metrics,
    }


def _build_ahp_model() -> Dict[str, Any]:
    criteria = ["coverage", "service_efficiency", "spatial_balance", "cost"]
    pairwise_matrix = np.array(
        [
            [1.0, 2.0, 3.0, 4.0],
            [0.5, 1.0, 2.0, 3.0],
            [1.0 / 3.0, 0.5, 1.0, 2.0],
            [0.25, 1.0 / 3.0, 0.5, 1.0],
        ],
        dtype=float,
    )

    eigenvalues, eigenvectors = np.linalg.eig(pairwise_matrix)
    principal_index = int(np.argmax(eigenvalues.real))
    principal_eigenvalue = float(eigenvalues.real[principal_index])
    weight_vector = np.abs(eigenvectors[:, principal_index].real)
    normalized_weights = weight_vector / np.sum(weight_vector)

    matrix_size = pairwise_matrix.shape[0]
    consistency_index = (
        (principal_eigenvalue - matrix_size) / (matrix_size - 1)
        if matrix_size > 1
        else 0.0
    )
    random_index_map = {
        1: 0.0,
        2: 0.0,
        3: 0.58,
        4: 0.90,
        5: 1.12,
        6: 1.24,
        7: 1.32,
        8: 1.41,
        9: 1.45,
        10: 1.49,
    }
    random_index = random_index_map.get(matrix_size, 1.49)
    consistency_ratio = consistency_index / random_index if random_index else 0.0

    return {
        "method": "AHP",
        "criteria": criteria,
        "pairwise_matrix": pairwise_matrix.round(4).tolist(),
        "weights": {
            criteria[index]: round(float(normalized_weights[index]), 4)
            for index in range(len(criteria))
        },
        "consistency": {
            "lambda_max": round(principal_eigenvalue, 4),
            "ci": round(float(consistency_index), 4),
            "cr": round(float(consistency_ratio), 4),
            "passed": bool(consistency_ratio < 0.1),
        },
    }


def _empty_feature_collection() -> Dict[str, Any]:
    return {"type": "FeatureCollection", "features": []}


def _assignment_value(item: Any, field_name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(field_name, default)
    return getattr(item, field_name, default)


def _assignment_geometry(item: Any) -> Dict[str, Any]:
    geometry = _assignment_value(item, "geometry", {})
    if hasattr(geometry, "model_dump"):
        return geometry.model_dump()
    return geometry if isinstance(geometry, dict) else {}


def _build_demand_dataframe(
    rows: List[Dict[str, Any]], weight_field: str
) -> pd.DataFrame:
    records = []
    for row in rows:
        longitude = row.get("longitude")
        latitude = row.get("latitude")
        if longitude is None or latitude is None:
            raise _http_error(
                "需求点坐标为空", code=status.HTTP_422_UNPROCESSABLE_ENTITY
            )
        records.append(
            {
                "demand_id": int(row["demand_id"]),
                "name": row.get("name"),
                "district": row.get("district"),
                "longitude": float(longitude),
                "latitude": float(latitude),
                "weight": float(row[weight_field]),
                "demand_score": float(row["demand_score"])
                if row.get("demand_score") is not None
                else None,
            }
        )
    return pd.DataFrame(records)


def _build_candidate_dataframe(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    records = []
    for row in rows:
        longitude = row.get("longitude")
        latitude = row.get("latitude")
        if longitude is None or latitude is None:
            raise _http_error(
                "候选点坐标为空", code=status.HTTP_422_UNPROCESSABLE_ENTITY
            )
        records.append(
            {
                "site_id": int(row.get("candidate_id", row.get("demand_id"))),
                "name": row.get("name"),
                "district": row.get("district"),
                "longitude": float(longitude),
                "latitude": float(latitude),
                "x": None,
                "y": None,
                "demand_score": float(row["demand_score"])
                if row.get("demand_score") is not None
                else None,
            }
        )
    return pd.DataFrame(records)


def _build_distance_matrix(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    distance_type: str,
) -> np.ndarray:
    if demand_df.empty or candidate_df.empty:
        raise _http_error(
            "距离矩阵计算失败：需求点或候选点为空",
            code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    demand_coords = demand_df[["longitude", "latitude"]].to_numpy(dtype=float)
    candidate_coords = candidate_df[["longitude", "latitude"]].to_numpy(dtype=float)

    if np.any(np.abs(demand_coords[:, 0]) <= 180) and np.any(
        np.abs(demand_coords[:, 1]) <= 90
    ):
        matrix = _haversine_distance_matrix(demand_coords, candidate_coords)
    else:
        diff = demand_coords[:, None, :] - candidate_coords[None, :, :]
        matrix = np.sqrt(np.sum(np.square(diff), axis=2))

    if distance_type not in {"euclidean", "network_distance", "network_time"}:
        raise _http_error(
            "distance_type 不支持", code=status.HTTP_422_UNPROCESSABLE_ENTITY
        )
    return matrix


def _haversine_distance_matrix(
    demand_coords: np.ndarray, candidate_coords: np.ndarray
) -> np.ndarray:
    earth_radius = 6371000.0
    lon1 = np.radians(demand_coords[:, 0])[:, None]
    lat1 = np.radians(demand_coords[:, 1])[:, None]
    lon2 = np.radians(candidate_coords[:, 0])[None, :]
    lat2 = np.radians(candidate_coords[:, 1])[None, :]
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    c = 2 * np.arcsin(np.sqrt(a))
    return earth_radius * c


def _build_result_data(
    request: SitingOptimizeRequest,
    solver_result: Any,
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
) -> SitingResultData:
    assignments = solver_result.assignments
    selected_site_ids = set(
        int(site_id) for site_id in solver_result.selected_sites["site_id"].tolist()
    )
    service_count_map = {site_id: 0 for site_id in selected_site_ids}
    assigned_demand_map = {site_id: 0.0 for site_id in selected_site_ids}
    for item in assignments:
        service_count_map[item["site_id"]] = (
            service_count_map.get(item["site_id"], 0) + 1
        )
        assigned_demand_map[item["site_id"]] = (
            assigned_demand_map.get(item["site_id"], 0.0) + item["demand_weight"]
        )

    demand_points: List[DemandPoint] = []
    for _, row in demand_df.iterrows():
        demand_points.append(
            DemandPoint(
                demand_id=int(row["demand_id"]),
                name=row.get("name"),
                district=row.get("district"),
                longitude=float(row["longitude"]),
                latitude=float(row["latitude"]),
                demand_weight=float(row["weight"]),
                demand_score=row.get("demand_score"),
                geometry={
                    "type": "Point",
                    "coordinates": [float(row["longitude"]), float(row["latitude"])],
                },
            )
        )

    selected_sites: List[SelectedSite] = []
    for _, row in solver_result.selected_sites.iterrows():
        site_id = int(row["site_id"])
        selected_sites.append(
            SelectedSite(
                site_id=site_id,
                name=row.get("name"),
                longitude=float(row["longitude"]),
                latitude=float(row["latitude"]),
                x=row.get("x"),
                y=row.get("y"),
                demand_score=row.get("demand_score"),
                assigned_demand=round(assigned_demand_map.get(site_id, 0.0), 4),
                service_count=service_count_map.get(site_id, 0),
                estimated_cost=AVERAGE_SITE_COST,
                is_new_site=True,
                district=row.get("district"),
                recommendation_level=_get_recommendation_level(
                    assigned_demand_map.get(site_id, 0.0)
                ),
                geometry={
                    "type": "Point",
                    "coordinates": [float(row["longitude"]), float(row["latitude"])],
                },
            )
        )

    assignment_lines = []
    for item in assignments:
        assignment_lines.append(
            {
                "demand_id": item["demand_id"],
                "site_id": item["site_id"],
                "distance": item["distance"],
                "travel_time": item["travel_time"],
                "demand_weight": item["demand_weight"],
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [item["demand_longitude"], item["demand_latitude"]],
                        [item["site_longitude"], item["site_latitude"]],
                    ],
                },
            }
        )

    metrics = _build_metrics(
        assignments, len(selected_sites), solver_result.extra_metrics
    )
    metrics.sampled_demand_points = len(demand_df)
    metrics.total_demand_points = len(demand_df)
    metrics.covered_demand_points = len(demand_df)
    if request.service_radius is not None and assignments:
        radius = float(request.service_radius)
        covered_assignments = [
            item for item in assignments if float(item["distance"]) <= radius
        ]
        covered_demand = round(
            sum(item["demand_weight"] for item in covered_assignments), 4
        )
        metrics.covered_demand = covered_demand
        metrics.coverage_rate = round(
            covered_demand / metrics.total_demand if metrics.total_demand > 0 else 0.0,
            4,
        )
        metrics.covered_demand_points = len(covered_assignments)
        metrics.uncovered_demand_count = len(assignments) - len(covered_assignments)
        metrics.fairness_index = _district_fairness_from_assignments(
            demand_points,
            assignment_lines,
            radius,
        )
    center, bounds = _build_map_result(selected_sites, demand_df)
    return SitingResultData(
        scheme=SchemeSummary(
            scheme_name=request.scheme_name,
            model_type=request.model_type.value,
            model_status=solver_result.model_status,
            site_count=request.site_count,
            runtime_seconds=solver_result.runtime_seconds,
            objective_value=solver_result.objective_value,
            created_at=datetime.now(),
        ),
        demand_points=demand_points,
        selected_sites=selected_sites,
        assignment_lines=assignment_lines,
        metrics=metrics,
        map_result=MapResult(
            center=center,
            bounds=bounds,
            layers={
                "demand_points": True,
                "candidate_points": False,
                "selected_sites": True,
                "assignment_lines": True,
                "service_areas": False,
            },
        ),
    )


def _recalculate_full_demand_metrics(
    result_data: SitingResultData,
    demand_rows: List[Dict[str, Any]],
    service_radius: float,
) -> None:
    """Evaluate the selected layout against every demand point."""
    if not demand_rows or not result_data.selected_sites:
        return

    demand_coords = np.asarray(
        [[float(row["longitude"]), float(row["latitude"])] for row in demand_rows],
        dtype=float,
    )
    site_coords = np.asarray(
        [
            [float(site.longitude), float(site.latitude)]
            for site in result_data.selected_sites
        ],
        dtype=float,
    )
    distances = _haversine_distance_matrix(demand_coords, site_coords)
    nearest_sites = distances.argmin(axis=1)
    nearest_distances = distances[np.arange(len(demand_rows)), nearest_sites]
    weights = np.asarray(
        [float(row.get("demand_weight") or 0.0) for row in demand_rows],
        dtype=float,
    )
    covered_mask = nearest_distances <= service_radius
    if result_data.scheme.model_status == "imported":
        covered_sites = nearest_sites[covered_mask]
        site_counts = np.bincount(covered_sites, minlength=len(site_coords))
        site_weights = np.bincount(covered_sites, weights=weights[covered_mask], minlength=len(site_coords))
        for index, site in enumerate(result_data.selected_sites):
            site.service_count = int(site_counts[index])
            site.assigned_demand = round(float(site_weights[index]), 4)
    total_weight = float(weights.sum())
    covered_weight = float(weights[covered_mask].sum())

    result_data.metrics.total_demand = round(total_weight, 4)
    result_data.metrics.covered_demand = round(covered_weight, 4)
    result_data.metrics.coverage_rate = round(
        covered_weight / total_weight if total_weight > 0 else 0.0,
        4,
    )
    result_data.metrics.total_demand_points = len(demand_rows)
    result_data.metrics.covered_demand_points = int(covered_mask.sum())
    result_data.metrics.uncovered_demand_count = int((~covered_mask).sum())
    result_data.metrics.average_distance = round(float(np.mean(nearest_distances)), 4)
    result_data.metrics.maximum_distance = round(float(np.max(nearest_distances)), 4)
    result_data.metrics.cost_per_covered_demand = round(
        result_data.metrics.total_cost / covered_weight if covered_weight > 0 else 0.0,
        4,
    )
    result_data.metrics.fairness_index = _district_fairness_from_rows(
        demand_rows,
        result_data.selected_sites,
        service_radius,
    )


def _build_metrics(
    assignments: List[Dict[str, Any]],
    selected_count: int,
    extra_metrics: Dict[str, Any],
) -> SitingMetrics:
    total_demand = round(sum(item["demand_weight"] for item in assignments), 4)
    covered_demand = round(extra_metrics.get("covered_demand", total_demand), 4)
    distances = [item["distance"] for item in assignments]
    travel_times = [
        item["travel_time"]
        for item in assignments
        if item.get("travel_time") is not None
    ]
    total_cost = round(selected_count * AVERAGE_SITE_COST, 4)
    return SitingMetrics(
        total_demand=total_demand,
        covered_demand=covered_demand,
        coverage_rate=round(covered_demand / total_demand, 4)
        if total_demand > 0
        else 0.0,
        average_distance=round(sum(distances) / len(distances), 4)
        if distances
        else 0.0,
        maximum_distance=round(max(distances), 4) if distances else 0.0,
        average_travel_time=round(sum(travel_times) / len(travel_times), 4)
        if travel_times
        else None,
        maximum_travel_time=round(max(travel_times), 4) if travel_times else None,
        total_cost=total_cost,
        cost_per_site=round(total_cost / selected_count, 4)
        if selected_count > 0
        else 0.0,
        cost_per_covered_demand=round(total_cost / covered_demand, 4)
        if covered_demand > 0
        else 0.0,
        fairness_index=None,
        uncovered_demand_count=int(extra_metrics.get("uncovered_demand_count", 0)),
    )


def _build_map_result(
    selected_sites: List[SelectedSite],
    demand_df: pd.DataFrame,
) -> Tuple[List[float], Bounds]:
    longitudes = [site.longitude for site in selected_sites] + demand_df[
        "longitude"
    ].tolist()
    latitudes = [site.latitude for site in selected_sites] + demand_df[
        "latitude"
    ].tolist()
    center = [round(float(np.mean(longitudes)), 6), round(float(np.mean(latitudes)), 6)]
    return center, Bounds(
        left=round(min(longitudes), 6),
        bottom=round(min(latitudes), 6),
        right=round(max(longitudes), 6),
        top=round(max(latitudes), 6),
    )


def _build_scheme_record(
    request: SitingOptimizeRequest,
    result_data: SitingResultData,
    resolved_parameters: Dict[str, Any],
) -> Dict[str, Any]:
    return {
        "scheme_name": result_data.scheme.scheme_name,
        "model_type": result_data.scheme.model_type,
        "model_status": result_data.scheme.model_status,
        "site_count": result_data.scheme.site_count,
        "objective_value": result_data.scheme.objective_value,
        "runtime_seconds": result_data.scheme.runtime_seconds,
        "parameters_json": {
            "user_parameters": {
                "scheme_name": request.scheme_name,
                "model_type": request.model_type.value,
                "site_count": request.site_count,
                "distance_type": request.distance_type.value,
                "service_radius": request.service_radius,
                "max_service_time": request.max_service_time,
                "budget": request.budget,
                "calculation_mode": request.calculation_mode,
                "planning_preference": request.planning_preference,
                "candidate_source": request.candidate_source.value,
                "candidate_set_id": request.candidate_set_id,
                "save_scheme": request.save_scheme,
            },
            "resolved_parameters": {
                "demand_weight_field": request.demand_weight_field
                or DEFAULT_DEMAND_WEIGHT_FIELD,
                "demand_district": request.demand_district,
                "candidate_district": request.candidate_district,
                "max_demands": request.max_demands or DEFAULT_MAX_DEMANDS,
                "max_candidates": request.max_candidates or DEFAULT_MAX_CANDIDATES,
                "parameters": resolved_parameters,
                "budget": request.budget,
                "max_service_time": request.max_service_time,
            },
            "metrics": result_data.metrics.model_dump(),
        },
        "coverage_rate": result_data.metrics.coverage_rate,
        "average_distance": result_data.metrics.average_distance,
        "maximum_distance": result_data.metrics.maximum_distance,
        "total_cost": result_data.metrics.total_cost,
        "fairness_index": result_data.metrics.fairness_index,
    }


def _hydrate_saved_scheme(row: Dict[str, Any]) -> SitingResultData:
    scheme = row["scheme"]
    parameters_json = scheme.get("parameters_json")
    if isinstance(parameters_json, str):
        parameters_json = json.loads(parameters_json)

    selected_sites = [
        SelectedSite(
            site_id=int(site["site_id"]),
            name=site.get("site_name"),
            longitude=float(site["longitude"]),
            latitude=float(site["latitude"]),
            x=site.get("x"),
            y=site.get("y"),
            demand_score=site.get("demand_score"),
            assigned_demand=float(site["assigned_demand"]),
            service_count=int(site["service_count"]),
            estimated_cost=float(site["estimated_cost"]),
            is_new_site=bool(site["is_new_site"]),
            district=site.get("district"),
            recommendation_level=site.get("recommendation_level"),
            geometry=site["geometry"]
            if isinstance(site["geometry"], dict)
            else json.loads(site["geometry"]),
        )
        for site in row["sites"]
    ]
    assignment_lines = [
        {
            "demand_id": int(item["demand_id"]),
            "site_id": int(item["site_id"]),
            "distance": float(item["distance"]),
            "travel_time": float(item["travel_time"])
            if item.get("travel_time") is not None
            else None,
            "demand_weight": float(item["demand_weight"]),
            "geometry": item["geometry"]
            if isinstance(item["geometry"], dict)
            else json.loads(item["geometry"]),
        }
        for item in row["assignments"]
    ]
    stored_metrics = (
        parameters_json.get("metrics", {}) if isinstance(parameters_json, dict) else {}
    )
    default_metrics = {
        "total_demand": 0,
        "covered_demand": 0,
        "coverage_rate": float(scheme.get("coverage_rate") or 0),
        "average_distance": float(scheme.get("average_distance") or 0),
        "maximum_distance": float(scheme.get("maximum_distance") or 0),
        "total_cost": float(scheme.get("total_cost") or 0),
        "cost_per_site": (
            float(scheme.get("total_cost") or 0) / len(selected_sites)
            if selected_sites
            else 0
        ),
        "cost_per_covered_demand": 0,
        "fairness_index": scheme.get("fairness_index"),
    }
    metrics = {**default_metrics, **stored_metrics}
    center = (
        [
            round(float(np.mean([site.longitude for site in selected_sites])), 6),
            round(float(np.mean([site.latitude for site in selected_sites])), 6),
        ]
        if selected_sites
        else [114.30, 30.55]
    )
    bounds = Bounds(
        left=min((site.longitude for site in selected_sites), default=center[0]),
        bottom=min((site.latitude for site in selected_sites), default=center[1]),
        right=max((site.longitude for site in selected_sites), default=center[0]),
        top=max((site.latitude for site in selected_sites), default=center[1]),
    )
    return SitingResultData(
        scheme=SchemeSummary(
            scheme_id=int(scheme["scheme_id"]),
            scheme_name=scheme["scheme_name"],
            model_type=scheme["model_type"],
            model_status=scheme["model_status"],
            site_count=int(scheme["site_count"]),
            runtime_seconds=float(scheme["runtime_seconds"]),
            objective_value=float(scheme["objective_value"]),
            created_at=scheme["created_at"],
        ),
        demand_points=[],
        selected_sites=selected_sites,
        assignment_lines=assignment_lines,
        metrics=SitingMetrics(**metrics),
        map_result=MapResult(
            center=center,
            bounds=bounds,
            layers={
                "demand_points": True,
                "candidate_points": False,
                "selected_sites": True,
                "assignment_lines": True,
                "service_areas": False,
            },
        ),
    )


def _get_recommendation_level(assigned_demand: float) -> str:
    if assigned_demand >= 500:
        return "A"
    if assigned_demand >= 200:
        return "B"
    return "C"


def _http_error(
    message: str,
    code: int,
    detail: Optional[Dict[str, Any]] = None,
) -> HTTPException:
    return HTTPException(
        status_code=code, detail={"message": message, "detail": detail or {}}
    )


def _exclude_existing_station_overlaps(
    candidate_rows: List[Dict[str, Any]],
    existing_station_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if not candidate_rows or not existing_station_rows:
        return candidate_rows

    candidate_coords = np.array(
        [[float(row["longitude"]), float(row["latitude"])] for row in candidate_rows],
        dtype=float,
    )
    station_coords = np.array(
        [
            [float(row["longitude"]), float(row["latitude"])]
            for row in existing_station_rows
            if row.get("longitude") is not None and row.get("latitude") is not None
        ],
        dtype=float,
    )
    if station_coords.size == 0:
        return candidate_rows

    distance_matrix = _haversine_distance_matrix(candidate_coords, station_coords)
    minimum_distances = distance_matrix.min(axis=1)
    return [
        row
        for index, row in enumerate(candidate_rows)
        if float(minimum_distances[index]) >= EXISTING_STATION_EXCLUSION_DISTANCE_METER
    ]


def _build_result_data_with_existing_stations(
    request: SitingOptimizeRequest,
    solver_result: Any,
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    existing_station_rows: List[Dict[str, Any]],
) -> SitingResultData:
    result_data = _build_result_data(
        request=request,
        solver_result=solver_result,
        demand_df=demand_df,
        candidate_df=candidate_df,
    )
    result_data.existing_stations = [
        ExistingStation(
            station_id=int(row["station_id"]),
            name=row.get("name"),
            district=row.get("district"),
            longitude=float(row["longitude"]),
            latitude=float(row["latitude"]),
            geometry={
                "type": "Point",
                "coordinates": [float(row["longitude"]), float(row["latitude"])],
            },
        )
        for row in existing_station_rows
        if row.get("longitude") is not None and row.get("latitude") is not None
    ]
    result_data.map_result.layers["existing_stations"] = True
    return result_data


async def optimize_siting(
    db: Session,
    request: Union[SitingOptimizeBusinessRequest, SitingOptimizeRequest],
) -> Dict[str, Any]:
    business_region = None
    business_generation_method = None
    if isinstance(request, SitingOptimizeBusinessRequest):
        business_region = request.administrative_region
        business_generation_method = request.generation_method
        request = request.to_internal_request()
    _apply_runtime_guardrails(request, business_region)

    repository = SitingRepository(db)
    candidate_bounds = None
    station_district = request.candidate_district or request.demand_district
    effective_demand_district = request.demand_district
    scope_candidate_rows = None
    total_demand_point_count = 0

    try:
        repository.ensure_tables()
        if (
            request.candidate_source.value == "candidate_set"
            and request.candidate_set_id is not None
        ):
            candidate_set = repository.get_candidate_site_set(request.candidate_set_id)
            if not candidate_set:
                raise _http_error("候选点集不存在", code=status.HTTP_404_NOT_FOUND)
            if business_region == "武汉市" and business_generation_method:
                # A city-scope request must still honor the candidate set selected
                # by the user. Do not merge historical sets with the same method.
                raw_candidate_rows = repository.get_available_candidate_points(
                    request.candidate_set_id
                )
                scope_candidate_rows = _sample_candidate_rows_spatially(
                    raw_candidate_rows,
                    request.max_candidates,
                )
                station_district = None
                effective_demand_district = None
            else:
                raw_candidate_rows = repository.get_available_candidate_points(
                    request.candidate_set_id
                )
            if raw_candidate_rows:
                candidate_bounds = {
                    "left": min(item["longitude"] for item in raw_candidate_rows),
                    "right": max(item["longitude"] for item in raw_candidate_rows),
                    "bottom": min(item["latitude"] for item in raw_candidate_rows),
                    "top": max(item["latitude"] for item in raw_candidate_rows),
                }
                candidate_districts = {
                    item.get("district")
                    for item in raw_candidate_rows
                    if item.get("district")
                }
                if business_region != "武汉市" and len(candidate_districts) == 1:
                    station_district = next(iter(candidate_districts))
                    effective_demand_district = station_district

        total_demand_point_count = repository.count_demand_points(
            weight_field=request.demand_weight_field,
            district=effective_demand_district,
        )
        if business_region == "武汉市" and total_demand_point_count > 0:
            # Formal city planning uses the full demand population. The cap is
            # kept only for non-city previews and legacy requests.
            request.max_demands = total_demand_point_count
        demand_rows = repository.get_demand_points(
            weight_field=request.demand_weight_field,
            district=effective_demand_district,
            limit=request.max_demands,
        )
        existing_station_rows = repository.get_existing_charging_stations(
            district=station_district,
            bounds=candidate_bounds,
        )
    except SQLAlchemyError as exc:
        raise _http_error(
            "数据库连接或查询失败",
            code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": str(exc)},
        )

    if not demand_rows:
        raise _http_error("需求点为空", code=status.HTTP_404_NOT_FOUND)

    candidate_rows = scope_candidate_rows or build_candidate_points_from_source(
        candidate_source=request.candidate_source.value,
        demand_rows=demand_rows,
        demand_district=request.demand_district,
        candidate_district=request.candidate_district,
        max_candidates=request.max_candidates,
        repository=repository,
        candidate_set_id=request.candidate_set_id,
    )
    candidate_rows = _exclude_existing_station_overlaps(
        candidate_rows, existing_station_rows
    )
    if not candidate_rows:
        raise _http_error(
            "扣除现有充电站重叠点后，当前候选点为空，请更换候选点集或放宽生成范围",
            code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if request.site_count > len(candidate_rows):
        raise _http_error(
            "site_count 超过候选点数量", code=status.HTTP_422_UNPROCESSABLE_ENTITY
        )

    demand_df = _build_demand_dataframe(demand_rows, request.demand_weight_field)
    candidate_df = _build_candidate_dataframe(candidate_rows)
    distance_matrix = _build_distance_matrix(
        demand_df, candidate_df, request.distance_type.value
    )
    resolved_parameters = resolve_model_parameters(
        model_type=request.model_type.value,
        calculation_mode=request.calculation_mode,
        planning_preference=request.planning_preference,
        explicit_parameters=request.parameters,
    )

    try:
        solver_result = run_location_model(
            model_type=request.model_type.value,
            demand_df=demand_df,
            candidate_df=candidate_df,
            distance_matrix=distance_matrix,
            parameters={
                "site_count": request.site_count,
                "calculation_mode": request.calculation_mode,
                "service_radius": request.service_radius,
                "budget": request.budget,
                "max_service_time": request.max_service_time,
                **resolved_parameters,
            },
        )
    except NotImplementedError as exc:
        raise _http_error(str(exc), code=status.HTTP_501_NOT_IMPLEMENTED)
    except ValueError as exc:
        raise _http_error(str(exc), code=status.HTTP_422_UNPROCESSABLE_ENTITY)

    result_data = _build_result_data_with_existing_stations(
        request=request,
        solver_result=solver_result,
        demand_df=demand_df,
        candidate_df=candidate_df,
        existing_station_rows=existing_station_rows,
    )
    result_data.metrics.total_demand_points = total_demand_point_count or len(
        demand_rows
    )
    result_data.metrics.sampled_demand_points = len(demand_rows)
    if request.service_radius is not None and result_data.selected_sites:
        try:
            all_demand_rows = repository.get_demand_points(
                weight_field=request.demand_weight_field,
                district=effective_demand_district,
                limit=None,
            )
            _recalculate_full_demand_metrics(
                result_data=result_data,
                demand_rows=all_demand_rows,
                service_radius=float(request.service_radius),
            )
        except SQLAlchemyError as exc:
            raise _http_error(
                "全量需求覆盖评估失败",
                code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"error": str(exc)},
            )

    if request.save_scheme:
        try:
            scheme_id = repository.save_scheme(
                scheme=_build_scheme_record(request, result_data, resolved_parameters),
                selected_sites=[
                    site.model_dump() for site in result_data.selected_sites
                ],
                assignments=[
                    line.model_dump() for line in result_data.assignment_lines
                ],
            )
            result_data.scheme.scheme_id = scheme_id
        except SQLAlchemyError as exc:
            db.rollback()
            raise _http_error(
                "保存方案失败",
                code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"error": str(exc)},
            )

    return result_data.model_dump()


def _sample_candidate_rows_spatially(
    rows: List[Dict[str, Any]],
    limit: Optional[int],
) -> List[Dict[str, Any]]:
    """Keep a deterministic, city-wide sample instead of an ID-ordered slice."""
    if not limit or len(rows) <= limit:
        return rows

    longitudes = np.asarray([float(row["longitude"]) for row in rows])
    latitudes = np.asarray([float(row["latitude"]) for row in rows])
    lon_span = max(float(longitudes.max() - longitudes.min()), 1e-9)
    lat_span = max(float(latitudes.max() - latitudes.min()), 1e-9)
    grid_size = max(1, int(np.ceil(np.sqrt(limit))))
    buckets: Dict[tuple[int, int], List[int]] = {}

    for index, (longitude, latitude) in enumerate(zip(longitudes, latitudes)):
        x = min(
            grid_size - 1, int((longitude - longitudes.min()) / lon_span * grid_size)
        )
        y = min(grid_size - 1, int((latitude - latitudes.min()) / lat_span * grid_size))
        buckets.setdefault((x, y), []).append(index)

    selected_indices: List[int] = []
    for bucket_indices in buckets.values():
        selected_indices.append(bucket_indices[0])
        if len(selected_indices) >= limit:
            break

    if len(selected_indices) < limit:
        selected_set = set(selected_indices)
        selected_indices.extend(
            index for index in range(len(rows)) if index not in selected_set
        )
        selected_indices = selected_indices[:limit]

    return [rows[index] for index in selected_indices]


def _apply_runtime_guardrails(
    request: SitingOptimizeRequest,
    business_region: Optional[str],
) -> None:
    """Keep demo-scale planning responsive without changing the public API."""
    site_count = int(request.site_count)
    model_type = request.model_type.value
    is_city_scope = (
        business_region in {None, "", "武汉市"} and request.demand_district is None
    )

    if request.calculation_mode is None and (is_city_scope or site_count >= 30):
        request.calculation_mode = "fast"

    if request.calculation_mode == "precise":
        return

    if model_type == "nsga2":
        candidate_cap = max(site_count * 4, 180)
        demand_cap = max(site_count * 50, 1500)
    elif request.calculation_mode == "fast":
        candidate_cap = max(site_count * 20, 600)
        demand_cap = max(site_count * 80, 2500)
    else:
        candidate_cap = max(site_count * 35, 1200)
        demand_cap = max(site_count * 120, 4000)

    if is_city_scope:
        candidate_cap = min(candidate_cap, 2500)
        demand_cap = min(demand_cap, 6000)

    request.max_candidates = min(
        int(request.max_candidates or candidate_cap), candidate_cap
    )
    request.max_demands = min(int(request.max_demands or demand_cap), demand_cap)


async def analyze_scheme(
    db: Session,
    scheme_id: int,
    request: SitingSchemeAnalysisRequest,
) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    row = repository.get_scheme(scheme_id)
    if not row:
        raise _http_error("方案不存在", code=status.HTTP_404_NOT_FOUND)

    result_data = _hydrate_saved_scheme(row)
    if not result_data.selected_sites:
        raise _http_error(
            "方案中没有推荐站点，无法生成分析",
            code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    distance_in_meter: Optional[float] = None
    demand_district = None
    if request.analysis_type == "buffer":
        districts = {
            point.district for point in result_data.demand_points if point.district
        }
        demand_district = next(iter(districts)) if len(districts) == 1 else None
        distance_in_meter = float(request.distance_value)
        if request.distance_unit == "kilometer":
            distance_in_meter *= 1000.0
    try:
        all_demand_rows, demand_source = repository.get_evaluation_demand_points(
            DEFAULT_DEMAND_WEIGHT_FIELD, demand_district
        )
    except SQLAlchemyError as exc:
        raise _http_error("需求评价数据读取失败", code=status.HTTP_503_SERVICE_UNAVAILABLE) from exc
    if distance_in_meter is not None:
        _recalculate_full_demand_metrics(
            result_data=result_data,
            demand_rows=all_demand_rows,
            service_radius=distance_in_meter,
        )

    map_result = await _build_scheme_analysis_map_result(
        db=db,
        result_data=result_data,
        analysis_type=request.analysis_type,
        distance_value=request.distance_value,
        distance_unit=request.distance_unit,
        demand_rows=all_demand_rows,
    )
    summary = _build_scheme_analysis_summary(
        result_data,
        map_result,
        demand_rows=all_demand_rows,
        service_radius=distance_in_meter,
    )
    summary["service_coverage"]["demand_source"] = demand_source
    summary["service_coverage"]["service_radius_meter"] = distance_in_meter
    repository.update_scheme_metrics(scheme_id, result_data.metrics.model_dump())
    repository.save_scheme_analysis(
        scheme_id=scheme_id,
        analysis_type=request.analysis_type,
        summary=summary,
        map_result=map_result,
    )
    return {
        "scheme_id": scheme_id,
        "scheme_name": result_data.scheme.scheme_name,
        "analysis_type": request.analysis_type,
        "generated_at": datetime.now(),
        "summary": summary,
        "map_result": map_result,
    }


async def get_scheme_analysis(db: Session, scheme_id: int) -> Dict[str, Any]:
    repository = SitingRepository(db)
    repository.ensure_tables()
    row = repository.get_scheme(scheme_id)
    if not row:
        raise _http_error("方案不存在", code=status.HTTP_404_NOT_FOUND)

    saved = repository.get_scheme_analysis(scheme_id)
    if not saved:
        radius = _extract_saved_service_radius(row) or DEFAULT_COVERAGE_RADIUS_METERS
        return await analyze_scheme(db, scheme_id, SitingSchemeAnalysisRequest(distance_value=radius))

    result_data = _hydrate_saved_scheme(row)
    saved_coverage = (saved.get("summary_json") or {}).get("service_coverage") or {}
    map_result = saved["map_result_json"]
    service_radius = (
        saved_coverage.get("service_radius_meter") or _extract_saved_service_radius(row)
        if saved["analysis_type"] == "buffer"
        else None
    )
    demand_rows: List[Dict[str, Any]] = []
    demand_source = saved_coverage.get("demand_source")
    try:
        demand_rows, demand_source = repository.get_evaluation_demand_points(DEFAULT_DEMAND_WEIGHT_FIELD)
        map_result = _enrich_saved_demand_poi_types(map_result, demand_rows)
        if service_radius is not None:
            _recalculate_full_demand_metrics(
                result_data=result_data,
                demand_rows=demand_rows,
                service_radius=service_radius,
            )
    except SQLAlchemyError:
        # Keep returning the saved analysis if a refresh cannot read the
        # demand table; missing fairness is represented as null, not zero.
        demand_rows = []

    summary = _build_scheme_analysis_summary(
        result_data,
        map_result,
        demand_rows=demand_rows or None,
        service_radius=service_radius,
    )
    summary["service_coverage"]["demand_source"] = demand_source
    summary["service_coverage"]["service_radius_meter"] = service_radius

    return {
        "scheme_id": scheme_id,
        "scheme_name": row["scheme"]["scheme_name"],
        "analysis_type": saved["analysis_type"],
        "generated_at": saved["updated_at"],
        "summary": summary,
        "map_result": map_result,
    }


def _extract_demand_points_from_assignments(
    assignments: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    demand_map: Dict[int, Dict[str, Any]] = {}
    for item in assignments:
        demand_id = int(item["demand_id"] if isinstance(item, dict) else item.demand_id)
        if demand_id in demand_map:
            continue
        geometry = (
            item["geometry"] if isinstance(item, dict) else item.geometry.model_dump()
        )
        demand_weight = (
            item["demand_weight"] if isinstance(item, dict) else item.demand_weight
        )
        start_point = geometry["coordinates"][0]
        demand_map[demand_id] = {
            "demand_id": demand_id,
            "longitude": float(start_point[0]),
            "latitude": float(start_point[1]),
            "demand_weight": float(demand_weight),
        }
    return list(demand_map.values())


def _enrich_demand_points_with_metadata(
    demand_points: List[Dict[str, Any]],
    demand_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    metadata_by_id = {
        int(row["demand_id"]): row
        for row in demand_rows
        if row.get("demand_id") is not None
    }
    for point in demand_points:
        metadata = metadata_by_id.get(int(point["demand_id"]))
        if not metadata:
            continue
        point["name"] = metadata.get("name")
        point["district"] = metadata.get("district")
        point["poi_type"] = metadata.get("poi_type")
    return demand_points


def _enrich_saved_demand_poi_types(
    map_result: Dict[str, Any],
    demand_rows: List[Dict[str, Any]],
) -> Dict[str, Any]:
    if not isinstance(map_result, dict):
        return map_result
    demand_collection = map_result.get("demand_points") or {}
    features = (
        demand_collection.get("features")
        if isinstance(demand_collection, dict)
        else None
    )
    if not isinstance(features, list) or not features:
        return map_result

    demand_points = []
    for feature in features:
        properties = feature.get("properties") or {}
        coordinates = (feature.get("geometry") or {}).get("coordinates") or [None, None]
        demand_points.append(
            {
                "demand_id": properties.get("demand_id"),
                "longitude": coordinates[0],
                "latitude": coordinates[1],
                "demand_weight": properties.get("demand_weight", 0),
            }
        )

    _enrich_demand_points_with_metadata(demand_points, demand_rows)
    metadata_by_id = {
        int(point["demand_id"]): point
        for point in demand_points
        if point.get("demand_id") is not None
    }
    for feature in features:
        demand_id = (feature.get("properties") or {}).get("demand_id")
        metadata = metadata_by_id.get(int(demand_id)) if demand_id is not None else None
        if metadata:
            feature.setdefault("properties", {}).update(
                {
                    "name": metadata.get("name"),
                    "district": metadata.get("district"),
                    "poi_type": metadata.get("poi_type"),
                }
            )
    return map_result


async def _build_scheme_analysis_map_result(
    db: Session,
    result_data: SitingResultData,
    analysis_type: str,
    distance_value: float,
    distance_unit: str,
    demand_rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    demand_points = _extract_demand_points_from_assignments(
        result_data.assignment_lines
    )
    if demand_rows is not None:
        if demand_points:
            _enrich_demand_points_with_metadata(demand_points, demand_rows)
        else:
            demand_points = [
                {
                    "demand_id": int(item["demand_id"]),
                    "longitude": float(item["longitude"]),
                    "latitude": float(item["latitude"]),
                    "demand_weight": float(
                        item.get("demand_weight") or item.get("demand_score") or 0
                    ),
                    "name": item.get("name"),
                    "district": item.get("district"),
                    "poi_type": item.get("poi_type"),
                }
                for item in demand_rows
            ]
    if analysis_type == "buffer" and result_data.scheme.model_status == "imported":
        distance_meter = distance_value * 1000 if distance_unit == "kilometer" else distance_value
        service_areas = _build_postgis_buffer_fallback(db, result_data.selected_sites, distance_meter)
    else:
        service_areas = await _build_scheme_service_area_geojson(
            db=db,
            selected_sites=result_data.selected_sites,
            analysis_type=analysis_type,
            distance_value=distance_value,
            distance_unit=distance_unit,
        )
    return {
        "selected_sites": {
            "type": "FeatureCollection",
            "features": [
                _point_feature(
                    site.longitude,
                    site.latitude,
                    {
                        "site_id": site.site_id,
                        "name": site.name,
                        "district": site.district,
                        "service_count": site.service_count,
                        "assigned_demand": site.assigned_demand,
                        "recommendation_level": site.recommendation_level,
                    },
                )
                for site in result_data.selected_sites
            ],
        },
        "demand_points": {
            "type": "FeatureCollection",
            "features": [
                _point_feature(
                    item["longitude"],
                    item["latitude"],
                    {
                        "demand_id": item["demand_id"],
                        "demand_weight": item["demand_weight"],
                        "name": item.get("name"),
                        "district": item.get("district"),
                        "poi_type": item.get("poi_type"),
                    },
                )
                for item in demand_points
            ],
        },
        "assignment_lines": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": item["geometry"]
                    if isinstance(item, dict)
                    else item.geometry.model_dump(),
                    "properties": {
                        "demand_id": item["demand_id"]
                        if isinstance(item, dict)
                        else item.demand_id,
                        "site_id": item["site_id"]
                        if isinstance(item, dict)
                        else item.site_id,
                        "distance": item["distance"]
                        if isinstance(item, dict)
                        else item.distance,
                        "travel_time": item.get("travel_time")
                        if isinstance(item, dict)
                        else item.travel_time,
                    },
                }
                for item in result_data.assignment_lines
            ],
        },
        "service_areas": service_areas,
    }


async def _build_scheme_service_area_geojson(
    db: Session,
    selected_sites: List[SelectedSite],
    analysis_type: str,
    distance_value: float,
    distance_unit: str,
) -> Dict[str, Any]:
    if analysis_type in {"network_distance", "network_time"}:
        return await _build_network_service_areas_from_sites(
            db,
            selected_sites,
            analysis_type,
            distance_value,
            distance_unit,
        )
    return await _build_supermap_buffer_service_areas_from_sites(
        db,
        selected_sites,
        distance_value,
        distance_unit,
    )


async def _build_supermap_buffer_service_areas_from_sites(
    db: Session,
    selected_sites: List[SelectedSite],
    distance_value: float,
    distance_unit: str,
) -> Dict[str, Any]:
    distance_meter = float(
        distance_value * 1000 if distance_unit == "kilometer" else distance_value
    )
    source_table = f"scheme_analysis_sites_{int(datetime.now().timestamp())}"
    source_dataset = f"{source_table}@{settings.supermap_spatial_datasource}"
    result_table = f"scheme_analysis_buffer_{int(datetime.now().timestamp())}"

    try:
        db.execute(text(f'DROP TABLE IF EXISTS public."{source_table}"'))
        db.execute(
            text(
                f"""
                CREATE TABLE public."{source_table}" (
                    smid BIGINT PRIMARY KEY,
                    smgeometry geometry(POINT, {ANALYSIS_DATASET_SRID}) NOT NULL,
                    site_name VARCHAR(255) NULL
                )
                """
            )
        )

        for index, site in enumerate(selected_sites, start=1):
            db.execute(
                text(
                    f"""
                    INSERT INTO public."{source_table}" (smid, smgeometry, site_name)
                    VALUES (
                        :smid,
                        ST_Transform(
                            ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326),
                            {ANALYSIS_DATASET_SRID}
                        ),
                        :site_name
                    )
                    """
                ),
                {
                    "smid": index,
                    "longitude": float(site.longitude),
                    "latitude": float(site.latitude),
                    "site_name": site.name,
                },
            )
        db.commit()

        await spatial_client.create_dataset_buffer(
            dataset_name=source_dataset,
            attribute_filter="SmID >= 1",
            distance_meter=distance_meter,
            result_dataset_name=result_table,
            is_union=False,
        )

        rows = (
            db.execute(
                text(
                    f"""
                SELECT
                    smid,
                    ST_AsGeoJSON(
                        ST_Transform(
                            ST_SetSRID(smgeometry, {ANALYSIS_DATASET_SRID}),
                            4326
                        )
                    ) AS geometry_json
                FROM public."{result_table}"
                ORDER BY smid
                """
                )
            )
            .mappings()
            .all()
        )

        return {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": json.loads(row["geometry_json"]),
                    "properties": {"id": int(row["smid"])},
                }
                for row in rows
            ],
        }
    except Exception:
        return _build_postgis_buffer_fallback(db, selected_sites, distance_meter)
    finally:
        try:
            db.execute(text(f'DROP TABLE IF EXISTS public."{source_table}"'))
            db.commit()
        except Exception:
            db.rollback()


def _build_postgis_buffer_fallback(
    db: Session,
    selected_sites: List[SelectedSite],
    distance_meter: float,
) -> Dict[str, Any]:
    features = []
    for index, site in enumerate(selected_sites, start=1):
        row = (
            db.execute(
                text(
                    """
                SELECT ST_AsGeoJSON(
                    ST_Buffer(
                        geography(ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326)),
                        :distance_meter
                    )::geometry
                ) AS geometry_json
                """
                ),
                {
                    "longitude": float(site.longitude),
                    "latitude": float(site.latitude),
                    "distance_meter": distance_meter,
                },
            )
            .mappings()
            .first()
        )
        features.append(
            {
                "type": "Feature",
                "geometry": json.loads(row["geometry_json"]),
                "properties": {"id": index, "site_id": site.site_id, "name": site.name},
            }
        )
    return {"type": "FeatureCollection", "features": features}


async def _build_network_service_areas_from_sites(
    db: Session,
    selected_sites: List[SelectedSite],
    analysis_type: str,
    distance_value: float,
    distance_unit: str,
) -> Dict[str, Any]:
    centers = []
    for site in selected_sites:
        row = (
            db.execute(
                text(
                    """
                SELECT
                    ST_X(ST_Transform(ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326), 4547)) AS x,
                    ST_Y(ST_Transform(ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326), 4547)) AS y
                """
                ),
                {
                    "longitude": float(site.longitude),
                    "latitude": float(site.latitude),
                },
            )
            .mappings()
            .first()
        )
        centers.append({"x": float(row["x"]), "y": float(row["y"])})

    weight_value = float(
        distance_value
        if analysis_type == "network_time"
        else (distance_value * 1000 if distance_unit == "kilometer" else distance_value)
    )
    weight_field_name = "time" if analysis_type == "network_time" else "distance"
    result = await spatial_client.create_service_area(
        centers=centers,
        weights=[weight_value] * len(centers),
        weight_field_name=weight_field_name,
    )
    features = []
    for index, area in enumerate(
        result["supermap_result"].get("serviceAreaList") or [], start=1
    ):
        region = area.get("serviceRegion")
        if not region:
            continue
        features.append(
            {
                "type": "Feature",
                "geometry": _transform_service_region_to_wgs84(db, region),
                "properties": {"id": index},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _transform_service_region_to_wgs84(
    db: Session, service_region: Dict[str, Any]
) -> Dict[str, Any]:
    points = service_region.get("points") or []
    parts = service_region.get("parts") or []
    coordinates = []
    start_index = 0
    for part_size in parts:
        ring_points = points[start_index : start_index + part_size]
        ring = [[point["x"], point["y"]] for point in ring_points]
        if ring and ring[0] != ring[-1]:
            ring.append(ring[0])
        coordinates.append(ring)
        start_index += part_size

    row = (
        db.execute(
            text(
                """
            SELECT ST_AsGeoJSON(
                ST_Transform(
                    ST_SetSRID(ST_GeomFromGeoJSON(:geometry_json), 4547),
                    4326
                )
            ) AS geometry_json
            """
            ),
            {
                "geometry_json": json.dumps(
                    {"type": "Polygon", "coordinates": coordinates}, ensure_ascii=False
                ),
            },
        )
        .mappings()
        .first()
    )
    return json.loads(row["geometry_json"])


def _build_scheme_analysis_summary(
    result_data: SitingResultData,
    map_result: Dict[str, Any],
    demand_rows: Optional[List[Dict[str, Any]]] = None,
    service_radius: Optional[float] = None,
) -> Dict[str, Any]:
    demand_points = demand_rows or _extract_demand_points_from_assignments(
        result_data.assignment_lines
    )
    assigned_values = [
        float(site.assigned_demand) for site in result_data.selected_sites
    ]
    service_counts = [int(site.service_count) for site in result_data.selected_sites]
    total_sites = len(result_data.selected_sites)
    site_coords = np.array(
        [[site.longitude, site.latitude] for site in result_data.selected_sites],
        dtype=float,
    )
    avg_spacing = 0.0
    if len(site_coords) > 1:
        spacing_matrix = _haversine_distance_matrix(site_coords, site_coords)
        upper_values = spacing_matrix[np.triu_indices(len(site_coords), 1)]
        if upper_values.size:
            avg_spacing = float(upper_values.mean())

    balance_index = None
    if demand_rows is not None:
        balance_index = _district_fairness_from_rows(
            demand_rows,
            result_data.selected_sites,
            service_radius,
        )
    elif service_radius is not None:
        balance_index = _district_fairness_from_assignments(
            result_data.demand_points,
            result_data.assignment_lines,
            service_radius,
        )

    return {
        "spatial_layout": {
            "selected_site_count": total_sites,
            "districts": sorted(
                {site.district for site in result_data.selected_sites if site.district}
            ),
            "avg_site_spacing_meter": round(avg_spacing, 2),
        },
        "service_coverage": {
            "total_demand_points": result_data.metrics.total_demand_points
            or len(demand_points),
            "covered_demand_points": result_data.metrics.covered_demand_points,
            "sampled_demand_points": result_data.metrics.sampled_demand_points
            or len(demand_points),
            "coverage_rate": result_data.metrics.coverage_rate,
            "service_area_count": len(
                map_result["service_areas"].get("features") or []
            ),
        },
        "service_efficiency": {
            "average_distance": result_data.metrics.average_distance,
            "maximum_distance": result_data.metrics.maximum_distance,
            "average_travel_time": result_data.metrics.average_travel_time,
            "maximum_travel_time": result_data.metrics.maximum_travel_time,
        },
        "service_balance": {
            "avg_assigned_demand": round(sum(assigned_values) / total_sites, 4)
            if total_sites
            else 0.0,
            "max_assigned_demand": round(max(assigned_values), 4)
            if assigned_values
            else 0.0,
            "min_assigned_demand": round(min(assigned_values), 4)
            if assigned_values
            else 0.0,
            "avg_service_count": round(sum(service_counts) / total_sites, 4)
            if total_sites
            else 0.0,
            "balance_index": balance_index,
        },
        "investment_summary": {
            "site_count": total_sites,
            "total_cost": result_data.metrics.total_cost,
            "cost_per_site": result_data.metrics.cost_per_site,
            "cost_per_covered_demand": result_data.metrics.cost_per_covered_demand,
        },
        "top_sites": [
            {
                "site_id": site.site_id,
                "name": site.name,
                "district": site.district,
                "service_count": site.service_count,
                "assigned_demand": site.assigned_demand,
                "recommendation_level": site.recommendation_level,
                "longitude": site.longitude,
                "latitude": site.latitude,
            }
            for site in sorted(
                result_data.selected_sites,
                key=lambda item: item.assigned_demand,
                reverse=True,
            )[:10]
        ],
        "rule_summary": [
            "推荐站点均来自候选点集筛选结果，而非现有充电站原址。",
            "服务结果同时结合需求分配、距离成本与站点负载均衡。",
            "当前页面为单方案分析页，后续可以继续扩展多方案对比。",
        ],
    }


def _point_feature(
    longitude: float, latitude: float, properties: Dict[str, Any]
) -> Dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": {
            "type": "Point",
            "coordinates": [float(longitude), float(latitude)],
        },
        "properties": properties,
    }
