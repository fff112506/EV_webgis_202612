"""Dynamic target generation for scheme policy evaluation."""

from typing import Any, Dict, Optional

from app.config.evaluation import (
    AVERAGE_SITE_COST_YUAN,
    COVERAGE_TARGET_RULES,
    DISTANCE_TARGET_METERS,
)


def coverage_target_for_sites(site_number: int) -> float:
    """Return the configured coverage target for a construction scale."""
    count = max(int(site_number or 0), 0)
    for rule in COVERAGE_TARGET_RULES:
        maximum = rule.get("max_sites")
        if maximum is None or count <= int(maximum):
            return float(rule["target"])
    return float(COVERAGE_TARGET_RULES[-1]["target"])


def build_dynamic_targets(
    site_number: int,
    demand_count: int,
    service_radius: Optional[float],
) -> Dict[str, Any]:
    """Build scale-aware coverage, distance, and unit-cost targets."""
    site_count = max(int(site_number or 0), 0)
    total_demand = max(int(demand_count or 0), 0)
    coverage_target = coverage_target_for_sites(site_count)

    radius = float(service_radius or 0.0)
    distance_target = (
        max(DISTANCE_TARGET_METERS, radius) if radius > 0 else DISTANCE_TARGET_METERS
    )

    expected_covered_demand = max(total_demand * coverage_target, 1.0)
    expected_cost = site_count * AVERAGE_SITE_COST_YUAN
    cost_target = expected_cost / expected_covered_demand

    return {
        "coverage_target": round(coverage_target, 4),
        "distance_target": round(distance_target, 2),
        "cost_target": round(cost_target, 2),
    }
