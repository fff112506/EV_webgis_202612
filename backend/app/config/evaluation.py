"""Configuration for dynamic scheme evaluation."""

from typing import Dict, Optional, Tuple

# The 80-site example in the planning brief uses a 55% dynamic target.
# Keep these values outside the business logic so planners can tune them.
COVERAGE_TARGET_RULES: Tuple[Dict[str, Optional[float]], ...] = (
    {"max_sites": 50, "target": 0.45},
    {"max_sites": 100, "target": 0.55},
    {"max_sites": 150, "target": 0.70},
    {"max_sites": None, "target": 0.80},
)

DISTANCE_TARGET_METERS = 2000.0
AVERAGE_SITE_COST_YUAN = 800000.0

POLICY_EVALUATION_WEIGHTS = {
    "coverage": 0.35,
    "distance": 0.25,
    "balance": 0.15,
    "cost": 0.15,
    "feasibility": 0.10,
}

FINAL_POLICY_WEIGHT = 0.70
FINAL_COMPARISON_WEIGHT = 0.30
