"""Policy and relative comparison scoring for saved siting schemes."""

from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.config.evaluation import (
    FINAL_COMPARISON_WEIGHT,
    FINAL_POLICY_WEIGHT,
    POLICY_EVALUATION_WEIGHTS,
)
from app.services.evaluation.target_service import build_dynamic_targets


def _number(value: Any) -> Optional[float]:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric if numeric == numeric else None


def _bounded_score(actual: Optional[float], target: Optional[float]) -> Optional[float]:
    if actual is None or target is None or target <= 0:
        return None
    return round(max(0.0, min(100.0, actual / target * 100.0)), 2)


def _inverse_target_score(
    actual: Optional[float], target: Optional[float]
) -> Optional[float]:
    if actual is None or target is None or actual <= 0 or target <= 0:
        return None
    return round(max(0.0, min(100.0, target / actual * 100.0)), 2)


def _weighted_score(
    scores: Dict[str, Optional[float]],
    weights: Dict[str, float],
) -> Optional[float]:
    available = {
        name: score
        for name, score in scores.items()
        if score is not None and name in weights
    }
    if not available:
        return None
    total_weight = sum(weights[name] for name in available)
    if total_weight <= 0:
        return None
    return round(
        sum(float(available[name]) * weights[name] for name in available)
        / total_weight,
        2,
    )


def evaluate_scheme_policy(item: Dict[str, Any]) -> Dict[str, Any]:
    metrics = item.get("metrics", {})
    site_number = int(metrics.get("recommended_site_count") or 0)
    demand_count = int(metrics.get("total_demand_points") or 0)
    service_radius = _number(metrics.get("service_radius"))
    targets = build_dynamic_targets(site_number, demand_count, service_radius)

    actual_coverage = _number(metrics.get("demand_weight_coverage_rate"))
    actual_distance = _number(metrics.get("average_service_distance"))
    actual_balance = _number(metrics.get("balance_index"))
    covered_demand = _number(metrics.get("covered_demand_points"))
    total_cost = _number(metrics.get("estimated_investment"))
    unit_cost = (
        total_cost / covered_demand
        if total_cost is not None and covered_demand and covered_demand > 0
        else None
    )

    feasibility_score = _number(metrics.get("feasibility_score"))
    feasibility_status = metrics.get("feasibility_status") or "暂无建设条件数据"
    feasibility_message = (
        metrics.get("feasibility_message") or "当前接口未提供候选点可用率和建设条件数据"
    )

    indicator_scores = {
        "coverage": _bounded_score(actual_coverage, targets["coverage_target"]),
        "distance": _inverse_target_score(actual_distance, targets["distance_target"]),
        "balance": actual_balance,
        "cost": _inverse_target_score(unit_cost, targets["cost_target"]),
        "feasibility": feasibility_score,
    }
    policy_score = _weighted_score(indicator_scores, POLICY_EVALUATION_WEIGHTS)

    indicators = {
        "coverage": {
            "actual": actual_coverage,
            "target": targets["coverage_target"],
            "score": indicator_scores["coverage"],
        },
        "distance": {
            "actual": actual_distance,
            "target": targets["distance_target"],
            "score": indicator_scores["distance"],
        },
        "balance": {
            "value": actual_balance,
            "score": indicator_scores["balance"],
        },
        "cost": {
            "unit_cost": unit_cost,
            "target": targets["cost_target"],
            "score": indicator_scores["cost"],
        },
        "feasibility": {
            "score": feasibility_score,
            "status": feasibility_status
            if feasibility_score is not None
            else "暂无评价",
            "message": feasibility_message,
        },
    }
    return {
        "targets": targets,
        "policy_score": policy_score,
        "indicators": indicators,
        "indicator_scores": indicator_scores,
    }


def _topsis_scores(
    evaluations: Sequence[Dict[str, Any]],
) -> List[Optional[float]]:
    criteria: Tuple[Tuple[str, bool, float], ...] = (
        ("coverage", True, POLICY_EVALUATION_WEIGHTS["coverage"]),
        ("distance", False, POLICY_EVALUATION_WEIGHTS["distance"]),
        ("balance", True, POLICY_EVALUATION_WEIGHTS["balance"]),
        ("cost", False, POLICY_EVALUATION_WEIGHTS["cost"]),
        ("feasibility", True, POLICY_EVALUATION_WEIGHTS["feasibility"]),
    )
    active = []
    for name, benefit, weight in criteria:
        values = [
            evaluation["indicator_scores"].get(name) for evaluation in evaluations
        ]
        if values and all(value is not None for value in values):
            active.append((name, benefit, weight, [float(value) for value in values]))
    if not active:
        return [None] * len(evaluations)

    total_weight = sum(item[2] for item in active)
    normalized_columns = []
    for name, benefit, weight, values in active:
        minimum = min(values)
        maximum = max(values)
        span = maximum - minimum
        normalized = (
            [1.0] * len(values)
            if span <= 1e-12
            else [
                (value - minimum) / span if benefit else (maximum - value) / span
                for value in values
            ]
        )
        normalized_columns.append((weight / total_weight, normalized))

    weighted_rows = []
    for index in range(len(evaluations)):
        weighted_rows.append(
            [weight * values[index] for weight, values in normalized_columns]
        )

    ideal_best = [
        max(row[column] for row in weighted_rows) for column in range(len(active))
    ]
    ideal_worst = [
        min(row[column] for row in weighted_rows) for column in range(len(active))
    ]
    scores: List[Optional[float]] = []
    for row in weighted_rows:
        best_distance = (
            sum((value - ideal) ** 2 for value, ideal in zip(row, ideal_best)) ** 0.5
        )
        worst_distance = (
            sum((value - ideal) ** 2 for value, ideal in zip(row, ideal_worst)) ** 0.5
        )
        denominator = best_distance + worst_distance
        scores.append(
            round(worst_distance / denominator * 100.0, 2) if denominator > 0 else 100.0
        )
    return scores


def _recommendation(
    items: Sequence[Dict[str, Any]],
    evaluations: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    valid = [
        (index, evaluation["final_score"])
        for index, evaluation in enumerate(evaluations)
        if evaluation.get("final_score") is not None
    ]
    if not valid:
        return {"solution": None, "reason": ["暂无足够指标生成推荐结果"]}

    winner_index = max(valid, key=lambda item: item[1])[0]
    winner = items[winner_index]
    winner_metrics = winner.get("metrics", {})
    reasons = []
    for index, other in enumerate(items):
        if index == winner_index:
            continue
        other_metrics = other.get("metrics", {})
        coverage_delta = (
            _number(winner_metrics.get("demand_weight_coverage_rate")) or 0
        ) - (_number(other_metrics.get("demand_weight_coverage_rate")) or 0)
        distance_delta = (
            _number(other_metrics.get("average_service_distance")) or 0
        ) - (_number(winner_metrics.get("average_service_distance")) or 0)
        if coverage_delta > 0.001:
            reasons.append(f"覆盖能力提升 {coverage_delta * 100:.1f}%")
        if distance_delta > 1:
            reasons.append(f"平均服务距离缩短 {distance_delta:.0f} m")
        winner_cost = _number(
            evaluations[winner_index]["indicators"]["cost"].get("unit_cost")
        )
        other_cost = _number(evaluations[index]["indicators"]["cost"].get("unit_cost"))
        if (
            winner_cost is not None
            and other_cost is not None
            and other_cost > winner_cost
        ):
            reasons.append(f"单位覆盖成本降低 {other_cost - winner_cost:.0f} 元")
    if not reasons:
        reasons.append("动态目标评价与方案相对比较结果更优")
    return {"solution": winner.get("scheme_name"), "reason": reasons[:4]}


def evaluate_schemes(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return policy scores, TOPSIS scores, final scores, and recommendation."""
    evaluations = [evaluate_scheme_policy(item) for item in items]
    comparison_scores = _topsis_scores(evaluations)
    for evaluation, comparison_score in zip(evaluations, comparison_scores):
        policy_score = evaluation.get("policy_score")
        final_score = (
            round(
                float(policy_score) * FINAL_POLICY_WEIGHT
                + float(comparison_score) * FINAL_COMPARISON_WEIGHT,
                2,
            )
            if policy_score is not None and comparison_score is not None
            else policy_score
        )
        evaluation["comparison_score"] = comparison_score
        evaluation["final_score"] = final_score

    ordered_pairs = list(zip(items, evaluations))
    ordered_pairs.sort(
        key=lambda pair: (
            pair[1].get("final_score") if pair[1].get("final_score") is not None else -1
        ),
        reverse=True,
    )

    enriched = []
    ordered_evaluations = []
    for item, evaluation in ordered_pairs:
        enriched_item = dict(item)
        metrics = dict(enriched_item.get("metrics", {}))
        metrics["score_breakdown"] = {
            "coverage": evaluation["indicator_scores"].get("coverage"),
            "service_efficiency": evaluation["indicator_scores"].get("distance"),
            "spatial_balance": evaluation["indicator_scores"].get("balance"),
            "cost": evaluation["indicator_scores"].get("cost"),
            "feasibility": evaluation["indicator_scores"].get("feasibility"),
        }
        metrics["comprehensive_score"] = evaluation["final_score"]
        metrics["score_method"] = "dynamic_policy_topsis"
        enriched_item["metrics"] = metrics
        enriched_item.update(
            {
                "solution_name": enriched_item.get("scheme_name"),
                "policy_score": evaluation["policy_score"],
                "comparison_score": evaluation["comparison_score"],
                "final_score": evaluation["final_score"],
                "targets": evaluation["targets"],
                "indicators": evaluation["indicators"],
            }
        )
        enriched.append(enriched_item)
        ordered_evaluations.append(evaluation)

    return {
        "schemes": enriched,
        "recommendation": _recommendation(enriched, ordered_evaluations),
        "weights": dict(POLICY_EVALUATION_WEIGHTS),
        "method": "dynamic_policy_topsis",
    }
