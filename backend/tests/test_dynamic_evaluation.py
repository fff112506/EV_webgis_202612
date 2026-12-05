from app.services.evaluation.evaluation_service import evaluate_schemes
from app.services.evaluation.target_service import build_dynamic_targets


def _scheme(name, coverage, distance, balance, covered_points, cost=64_000_000):
    return {
        "scheme_id": 1 if name == "A" else 2,
        "scheme_name": name,
        "metrics": {
            "recommended_site_count": 80,
            "total_demand_points": 19379,
            "covered_demand_points": covered_points,
            "demand_weight_coverage_rate": coverage,
            "average_service_distance": distance,
            "balance_index": balance,
            "estimated_investment": cost,
            "service_radius": 1500,
            "feasibility_score": None,
        },
    }


def test_dynamic_targets_for_80_sites():
    targets = build_dynamic_targets(80, 19379, 1500)

    assert targets["coverage_target"] == 0.55
    assert targets["distance_target"] == 2000
    assert targets["cost_target"] > 0


def test_46_percent_coverage_is_not_treated_as_a_failed_80_percent_target():
    result = evaluate_schemes(
        [
            _scheme("A", 0.46, 2200, 80, 8914),
            _scheme("B", 0.40, 3000, 70, 7752),
        ]
    )

    winner = next(item for item in result["schemes"] if item["scheme_name"] == "A")
    assert winner["indicators"]["coverage"]["score"] == 83.64
    assert winner["policy_score"] is not None
    assert winner["final_score"] is not None
    assert winner["indicators"]["feasibility"]["score"] is None
    assert winner["indicators"]["feasibility"]["status"] == "\u6682\u65e0\u8bc4\u4ef7"


def test_topsis_ranks_the_better_simulated_scheme_and_recommends_it():
    result = evaluate_schemes(
        [
            _scheme("A", 0.46, 2200, 80, 8914),
            _scheme("B", 0.40, 3000, 70, 7752),
        ]
    )

    assert result["schemes"][0]["scheme_name"] == "A"
    assert result["recommendation"]["solution"] == "A"
    assert (
        result["schemes"][0]["comparison_score"]
        > result["schemes"][1]["comparison_score"]
    )
