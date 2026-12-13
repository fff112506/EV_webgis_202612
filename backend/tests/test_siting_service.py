import unittest

import numpy as np
import pandas as pd
from app.config.model_defaults import (
    get_model_catalog,
    get_model_metadata,
    resolve_model_parameters,
)
from app.schemas.siting import CandidateSource, SitingOptimizeBusinessRequest
from app.services.optimizers.siting_models import run_location_model


class SitingModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.demand_df = pd.DataFrame(
            [
                {"demand_id": 1, "longitude": 114.30, "latitude": 30.55, "weight": 10},
                {"demand_id": 2, "longitude": 114.31, "latitude": 30.56, "weight": 20},
                {"demand_id": 3, "longitude": 114.29, "latitude": 30.54, "weight": 15},
            ]
        )
        self.candidate_df = pd.DataFrame(
            [
                {"site_id": 101, "longitude": 114.30, "latitude": 30.55},
                {"site_id": 102, "longitude": 114.32, "latitude": 30.57},
                {"site_id": 103, "longitude": 114.28, "latitude": 30.53},
            ]
        )
        self.distance_matrix = np.array(
            [
                [0.0, 2500.0, 2600.0],
                [1500.0, 900.0, 3800.0],
                [1400.0, 3500.0, 1100.0],
            ]
        )

    def test_p_median_runs(self) -> None:
        result = run_location_model(
            "p_median",
            self.demand_df,
            self.candidate_df,
            self.distance_matrix,
            {"site_count": 2},
        )
        self.assertEqual(result.model_status, "optimal")
        self.assertEqual(len(result.selected_sites), 2)

    def test_mclp_runs(self) -> None:
        result = run_location_model(
            "mclp",
            self.demand_df,
            self.candidate_df,
            self.distance_matrix,
            {"site_count": 2, "service_radius": 1600},
        )
        self.assertEqual(result.model_status, "optimal")
        self.assertGreaterEqual(result.extra_metrics["covered_demand"], 0)

    def test_k_center_runs(self) -> None:
        result = run_location_model(
            "k_center",
            self.demand_df,
            self.candidate_df,
            self.distance_matrix,
            {"site_count": 2},
        )
        self.assertEqual(result.model_status, "optimal")
        self.assertIn("farthest_demand_id", result.extra_metrics)

    def test_kmeans_runs(self) -> None:
        result = run_location_model(
            "kmeans",
            self.demand_df,
            self.candidate_df,
            self.distance_matrix,
            {"site_count": 2},
        )
        self.assertEqual(result.model_status, "optimal")
        self.assertEqual(len(result.selected_sites), 2)

    def test_simulated_annealing_runs(self) -> None:
        result = run_location_model(
            "simulated_annealing",
            self.demand_df,
            self.candidate_df,
            self.distance_matrix,
            {
                "site_count": 2,
                "sa_max_iter": 20,
                "sa_initial_temp": 10,
                "sa_cooling_rate": 0.9,
            },
        )
        self.assertEqual(result.model_status, "optimal")

    def test_dynamic_game_runs(self) -> None:
        result = run_location_model(
            "dynamic_game",
            self.demand_df,
            self.candidate_df,
            self.distance_matrix,
            {"site_count": 2},
        )
        self.assertEqual(result.model_status, "optimal")

    def test_nsga2_runs(self) -> None:
        result = run_location_model(
            "nsga2",
            self.demand_df,
            self.candidate_df,
            self.distance_matrix,
            {"site_count": 2, "nsga2_population_size": 6, "nsga2_generations": 3},
        )
        self.assertEqual(result.model_status, "optimal")

    def test_site_count_exceeds_candidates(self) -> None:
        with self.assertRaises(ValueError):
            run_location_model(
                "p_median",
                self.demand_df,
                self.candidate_df,
                self.distance_matrix,
                {"site_count": 10},
            )

    def test_empty_demand_points(self) -> None:
        with self.assertRaises(ValueError):
            run_location_model(
                "p_median",
                pd.DataFrame(),
                self.candidate_df,
                self.distance_matrix,
                {"site_count": 1},
            )

    def test_unsupported_model(self) -> None:
        with self.assertRaises(ValueError):
            run_location_model(
                "unsupported",
                self.demand_df,
                self.candidate_df,
                self.distance_matrix,
                {"site_count": 2},
            )

    def test_multi_objective_not_implemented(self) -> None:
        with self.assertRaises(NotImplementedError):
            run_location_model(
                "multi_objective",
                self.demand_df,
                self.candidate_df,
                self.distance_matrix,
                {
                    "site_count": 2,
                    "coverage_weight": 0.4,
                    "cost_weight": 0.2,
                    "distance_weight": 0.3,
                    "fairness_weight": 0.1,
                },
            )

    def test_resolve_simulated_annealing_defaults(self) -> None:
        resolved = resolve_model_parameters("simulated_annealing", "standard", None, {})
        self.assertEqual(resolved["sa_max_iter"], 1000)
        self.assertEqual(resolved["sa_initial_temp"], 500.0)
        self.assertEqual(resolved["sa_cooling_rate"], 0.98)

    def test_resolve_dynamic_game_defaults(self) -> None:
        resolved = resolve_model_parameters("dynamic_game", None, "dispersed", {})
        self.assertEqual(resolved["dynamic_w_coverage"], 55.0)
        self.assertEqual(resolved["dynamic_min_spacing_meter"], 1200.0)

    def test_model_metadata_marks_multi_objective_disabled(self) -> None:
        models = get_model_metadata()
        multi_objective = next(
            item for item in models if item["model_type"] == "multi_objective"
        )
        self.assertFalse(multi_objective["enabled"])

    def test_model_metadata_contains_frontend_business_fields(self) -> None:
        models = get_model_metadata()
        dynamic_game = next(
            item for item in models if item["model_type"] == "dynamic_game"
        )

        self.assertEqual(dynamic_game["category"], "智能优化模型")
        self.assertEqual(dynamic_game["display_name"], "覆盖与布局协同")
        self.assertTrue(dynamic_game["business_fields"])
        planning_field = next(
            field
            for field in dynamic_game["business_fields"]
            if field["field"] == "planning_preference"
        )
        self.assertEqual(
            [option["value"] for option in planning_field["options"]],
            ["coverage_first", "balanced", "dispersed"],
        )

    def test_model_catalog_contains_default_values(self) -> None:
        catalog = get_model_catalog()
        self.assertIn("models", catalog)
        self.assertIn("model_groups", catalog)
        self.assertIn("field_catalog", catalog)
        self.assertEqual(
            catalog["default_values"]["demand_weight_field"], "demand_score"
        )
        self.assertEqual(catalog["recommended_model"], "p_median")
        self.assertTrue(catalog["model_groups"]["basic"])

    def test_business_request_maps_to_internal_candidate_set_request(self) -> None:
        request = SitingOptimizeBusinessRequest(
            scheme_name="武汉市测试方案",
            candidate_set_id=5,
            model_type="p_median",
            site_count=10,
            distance_type="euclidean",
        )

        internal_request = request.to_internal_request()

        self.assertEqual(
            internal_request.candidate_source, CandidateSource.CANDIDATE_SET
        )
        self.assertEqual(internal_request.candidate_set_id, 5)
        self.assertEqual(internal_request.demand_weight_field, "demand_score")
        self.assertEqual(internal_request.max_candidates, 300)
        self.assertEqual(internal_request.max_demands, 1000)

    def test_business_request_rejects_multi_objective(self) -> None:
        with self.assertRaises(ValueError):
            SitingOptimizeBusinessRequest(
                scheme_name="武汉市测试方案",
                candidate_set_id=5,
                model_type="multi_objective",
                site_count=10,
                distance_type="euclidean",
            )


if __name__ == "__main__":
    unittest.main()
