import time
from typing import Any, Dict, List

import numpy as np
import pandas as pd
from pulp import (
    PULP_CBC_CMD,
    LpBinary,
    LpMaximize,
    LpMinimize,
    LpProblem,
    LpStatus,
    LpVariable,
    lpSum,
)

from app.services.optimizers import siting_solvers
from app.services.optimizers.base import (
    SolverResult,
    validate_distance_matrix,
    validate_solver_input,
)


def run_location_model(
    model_type: str,
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    distance_matrix: np.ndarray,
    parameters: Dict[str, Any],
) -> SolverResult:
    validate_solver_input(demand_df, candidate_df, int(parameters["site_count"]))
    validate_distance_matrix(distance_matrix, len(demand_df), len(candidate_df))

    if model_type == "p_median":
        return solve_p_median(demand_df, candidate_df, distance_matrix, parameters)
    if model_type == "mclp":
        return solve_mclp(demand_df, candidate_df, distance_matrix, parameters)
    if model_type == "k_center":
        return solve_k_center(demand_df, candidate_df, distance_matrix, parameters)
    if model_type == "kmeans":
        return solve_kmeans(demand_df, candidate_df, parameters)
    if model_type == "simulated_annealing":
        return solve_simulated_annealing(demand_df, candidate_df, parameters)
    if model_type == "dynamic_game":
        return solve_dynamic_game(demand_df, candidate_df, parameters)
    if model_type == "nsga2":
        return solve_nsga2(demand_df, candidate_df, parameters)
    if model_type == "multi_objective":
        raise NotImplementedError(
            "multi_objective 模型暂未实现，请先使用 p_median、mclp、k_center、kmeans、simulated_annealing、dynamic_game 或 nsga2"
        )
    raise ValueError("不支持的 model_type")


def solve_p_median(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    distance_matrix: np.ndarray,
    parameters: Dict[str, Any],
) -> SolverResult:
    start_time = time.perf_counter()
    if _should_use_fast_solver(distance_matrix, parameters):
        response = siting_solvers.solve_p_median(
            demand_df=_legacy_demand_df(demand_df),
            candidate_df=_legacy_candidate_df(candidate_df, demand_df),
            facility_count=int(parameters["site_count"]),
        )
        return _legacy_response_to_solver_result(
            response=response,
            demand_df=demand_df,
            candidate_df=candidate_df,
            runtime_seconds=time.perf_counter() - start_time,
            extra_metrics={"solver_mode": "fast_greedy"},
        )

    site_count = int(parameters["site_count"])
    weights = demand_df["weight"].to_numpy(dtype=float)
    demand_count, candidate_count = distance_matrix.shape

    problem = LpProblem("p_median", LpMinimize)
    y = {j: LpVariable(f"y_{j}", cat=LpBinary) for j in range(candidate_count)}
    x = {
        (i, j): LpVariable(f"x_{i}_{j}", cat=LpBinary)
        for i in range(demand_count)
        for j in range(candidate_count)
    }

    problem += lpSum(
        weights[i] * distance_matrix[i, j] * x[(i, j)]
        for i in range(demand_count)
        for j in range(candidate_count)
    )
    problem += lpSum(y[j] for j in range(candidate_count)) == site_count
    for i in range(demand_count):
        problem += lpSum(x[(i, j)] for j in range(candidate_count)) == 1
    for i in range(demand_count):
        for j in range(candidate_count):
            problem += x[(i, j)] <= y[j]

    status = problem.solve(PULP_CBC_CMD(msg=False))
    return _build_solver_result(
        "p_median",
        demand_df,
        candidate_df,
        distance_matrix,
        x,
        y,
        LpStatus[status],
        start_time,
    )


def solve_mclp(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    distance_matrix: np.ndarray,
    parameters: Dict[str, Any],
) -> SolverResult:
    start_time = time.perf_counter()
    if _should_use_fast_solver(distance_matrix, parameters):
        response = siting_solvers.solve_mclp(
            demand_df=_legacy_demand_df(demand_df),
            candidate_df=_legacy_candidate_df(candidate_df, demand_df),
            facility_count=int(parameters["site_count"]),
            service_radius_km=float(parameters["service_radius"]) / 1000.0,
        )
        return _legacy_response_to_solver_result(
            response=response,
            demand_df=demand_df,
            candidate_df=candidate_df,
            runtime_seconds=time.perf_counter() - start_time,
            extra_metrics={"solver_mode": "fast_greedy"},
        )

    site_count = int(parameters["site_count"])
    service_radius = float(parameters["service_radius"])
    weights = demand_df["weight"].to_numpy(dtype=float)
    demand_count, candidate_count = distance_matrix.shape

    problem = LpProblem("mclp", LpMaximize)
    y = {j: LpVariable(f"y_{j}", cat=LpBinary) for j in range(candidate_count)}
    z = {i: LpVariable(f"z_{i}", cat=LpBinary) for i in range(demand_count)}

    cover_sets = {
        i: [
            j for j in range(candidate_count) if distance_matrix[i, j] <= service_radius
        ]
        for i in range(demand_count)
    }

    problem += lpSum(weights[i] * z[i] for i in range(demand_count))
    problem += lpSum(y[j] for j in range(candidate_count)) == site_count
    for i in range(demand_count):
        if cover_sets[i]:
            problem += z[i] <= lpSum(y[j] for j in cover_sets[i])
        else:
            problem += z[i] == 0

    status = problem.solve(PULP_CBC_CMD(msg=False))
    x = _derive_assignment_from_selected(distance_matrix, y)
    result = _build_solver_result(
        "mclp",
        demand_df,
        candidate_df,
        distance_matrix,
        x,
        y,
        LpStatus[status],
        start_time,
    )
    selected_indices = [
        j for j in range(candidate_count) if y[j].value() and y[j].value() > 0.5
    ]
    if selected_indices:
        min_dist = np.min(distance_matrix[:, selected_indices], axis=1)
        covered_mask = min_dist <= service_radius
        result.extra_metrics["uncovered_demand_count"] = int(np.sum(~covered_mask))
        result.extra_metrics["covered_demand"] = float(np.sum(weights[covered_mask]))
    return result


def solve_k_center(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    distance_matrix: np.ndarray,
    parameters: Dict[str, Any],
) -> SolverResult:
    start_time = time.perf_counter()
    if _should_use_fast_solver(distance_matrix, parameters):
        response = siting_solvers.solve_k_center(
            demand_df=_legacy_demand_df(demand_df),
            candidate_df=_legacy_candidate_df(candidate_df, demand_df),
            facility_count=int(parameters["site_count"]),
        )
        return _legacy_response_to_solver_result(
            response=response,
            demand_df=demand_df,
            candidate_df=candidate_df,
            runtime_seconds=time.perf_counter() - start_time,
            extra_metrics={"solver_mode": "fast_greedy"},
        )

    site_count = int(parameters["site_count"])
    demand_count, candidate_count = distance_matrix.shape
    upper_bound_value = float(np.max(distance_matrix))
    lower_bound_value = 0.0
    best_threshold = upper_bound_value
    best_solution: Dict[str, Any] = {}

    for _ in range(30):
        mid = (lower_bound_value + upper_bound_value) / 2
        problem = LpProblem("k_center_feasibility", LpMinimize)
        y = {j: LpVariable(f"y_{j}", cat=LpBinary) for j in range(candidate_count)}
        x = {
            (i, j): LpVariable(f"x_{i}_{j}", cat=LpBinary)
            for i in range(demand_count)
            for j in range(candidate_count)
            if distance_matrix[i, j] <= mid
        }
        problem += 0
        problem += lpSum(y[j] for j in range(candidate_count)) == site_count

        for i in range(demand_count):
            feasible_js = [j for j in range(candidate_count) if (i, j) in x]
            if not feasible_js:
                infeasible_lb = LpVariable(f"infeasible_lb_{i}", lowBound=1, upBound=1)
                infeasible_ub = LpVariable(f"infeasible_ub_{i}", lowBound=0, upBound=0)
                problem += infeasible_lb <= infeasible_ub
            else:
                problem += lpSum(x[(i, j)] for j in feasible_js) == 1
                for j in feasible_js:
                    problem += x[(i, j)] <= y[j]

        status = problem.solve(PULP_CBC_CMD(msg=False))
        if LpStatus[status] == "Optimal":
            upper_bound_value = mid
            best_threshold = mid
            best_solution = {"x": x, "y": y, "status": LpStatus[status]}
        else:
            lower_bound_value = mid

    if not best_solution:
        raise ValueError("K-center 模型无可行解")

    result = _build_solver_result(
        "k_center",
        demand_df,
        candidate_df,
        distance_matrix,
        best_solution["x"],
        best_solution["y"],
        best_solution["status"],
        start_time,
    )
    result.extra_metrics["maximum_distance"] = best_threshold
    selected_indices = [
        j
        for j in range(candidate_count)
        if best_solution["y"][j].value() and best_solution["y"][j].value() > 0.5
    ]
    if selected_indices:
        min_dist = np.min(distance_matrix[:, selected_indices], axis=1)
        farthest_idx = int(np.argmax(min_dist))
        result.extra_metrics["farthest_demand_id"] = int(
            demand_df.iloc[farthest_idx]["demand_id"]
        )
    return result


def solve_kmeans(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    parameters: Dict[str, Any],
) -> SolverResult:
    start_time = time.perf_counter()
    response = siting_solvers.solve_kmeans(
        demand_df=_legacy_demand_df(demand_df),
        candidate_df=_legacy_candidate_df(candidate_df, demand_df),
        facility_count=int(parameters["site_count"]),
    )
    return _legacy_response_to_solver_result(
        response=response,
        demand_df=demand_df,
        candidate_df=candidate_df,
        runtime_seconds=time.perf_counter() - start_time,
        extra_metrics={},
    )


def solve_simulated_annealing(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    parameters: Dict[str, Any],
) -> SolverResult:
    start_time = time.perf_counter()
    response = siting_solvers.solve_simulated_annealing(
        demand_df=_legacy_demand_df(demand_df),
        candidate_df=_legacy_candidate_df(candidate_df, demand_df),
        facility_count=int(parameters["site_count"]),
        max_iter=int(parameters.get("sa_max_iter", 1000)),
        initial_temp=float(parameters.get("sa_initial_temp", 500.0)),
        cooling_rate=float(parameters.get("sa_cooling_rate", 0.98)),
    )
    return _legacy_response_to_solver_result(
        response=response,
        demand_df=demand_df,
        candidate_df=candidate_df,
        runtime_seconds=time.perf_counter() - start_time,
        extra_metrics={
            "annealing_best_cost": response["statistics"].get("annealing_best_cost")
        },
    )


def solve_dynamic_game(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    parameters: Dict[str, Any],
) -> SolverResult:
    start_time = time.perf_counter()
    response = siting_solvers.solve_dynamic_game(
        demand_df=_legacy_demand_df(demand_df),
        candidate_df=_legacy_candidate_df(candidate_df, demand_df),
        facility_count=int(parameters["site_count"]),
        w_coverage=float(parameters.get("dynamic_w_coverage", 70.0)),
        min_spacing_meter=float(parameters.get("dynamic_min_spacing_meter", 800.0)),
        grid_limit=float(parameters.get("dynamic_grid_limit", 2000.0)),
        avg_charge_time_min=float(parameters.get("dynamic_avg_charge_time_min", 45.0)),
        max_dist_km=float(parameters.get("dynamic_max_dist_km", 3.0)),
    )
    return _legacy_response_to_solver_result(
        response=response,
        demand_df=demand_df,
        candidate_df=candidate_df,
        runtime_seconds=time.perf_counter() - start_time,
        extra_metrics={
            "selection_scores": response["statistics"].get("selection_scores", [])
        },
    )


def solve_nsga2(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    parameters: Dict[str, Any],
) -> SolverResult:
    start_time = time.perf_counter()
    response = siting_solvers.solve_nsga2(
        demand_df=_legacy_demand_df(demand_df),
        candidate_df=_legacy_candidate_df(candidate_df, demand_df),
        facility_count=int(parameters["site_count"]),
        population_size=int(parameters.get("nsga2_population_size", 40)),
        generations=int(parameters.get("nsga2_generations", 50)),
    )
    return _legacy_response_to_solver_result(
        response=response,
        demand_df=demand_df,
        candidate_df=candidate_df,
        runtime_seconds=time.perf_counter() - start_time,
        extra_metrics={
            "pareto_solution_count": response["statistics"].get(
                "pareto_solution_count", 0
            ),
            "nsga_coverage_score": response["statistics"].get("nsga_coverage_score"),
            "nsga_profit_score": response["statistics"].get("nsga_profit_score"),
        },
    )


def _build_solver_result(
    algorithm: str,
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    distance_matrix: np.ndarray,
    x_vars: Dict[Any, Any],
    y_vars: Dict[int, Any],
    model_status: str,
    start_time: float,
) -> SolverResult:
    if model_status != "Optimal":
        raise ValueError(f"模型求解失败，状态: {model_status}")

    selected_indices = [
        j for j, var in y_vars.items() if var.value() and var.value() > 0.5
    ]
    if not selected_indices:
        raise ValueError("模型没有返回选中站点")

    assignments: List[Dict[str, Any]] = []
    objective_value = 0.0
    weights = demand_df["weight"].to_numpy(dtype=float)
    selected_sites = candidate_df.iloc[selected_indices].copy().reset_index(drop=True)
    selected_sites["selected_order"] = range(1, len(selected_sites) + 1)
    selected_sites["algorithm"] = algorithm

    for i in range(len(demand_df)):
        assigned_j = None
        for j in selected_indices:
            variable = x_vars.get((i, j))
            if variable is not None and variable.value() and variable.value() > 0.5:
                assigned_j = j
                break
        if assigned_j is None:
            assigned_j = min(selected_indices, key=lambda j: distance_matrix[i, j])

        distance = float(distance_matrix[i, assigned_j])
        weight = float(weights[i])
        objective_value += distance * weight
        demand_row = demand_df.iloc[i]
        site_row = candidate_df.iloc[assigned_j]
        assignments.append(
            {
                "demand_id": int(demand_row["demand_id"]),
                "site_id": int(site_row["site_id"]),
                "distance": round(distance, 4),
                "travel_time": round(distance / 1000 / 30 * 60, 4),
                "demand_weight": round(weight, 4),
                "demand_longitude": float(demand_row["longitude"]),
                "demand_latitude": float(demand_row["latitude"]),
                "site_longitude": float(site_row["longitude"]),
                "site_latitude": float(site_row["latitude"]),
            }
        )

    return SolverResult(
        selected_sites=selected_sites,
        assignments=assignments,
        objective_value=round(objective_value, 4),
        runtime_seconds=round(time.perf_counter() - start_time, 4),
        model_status=model_status.lower(),
        extra_metrics={},
    )


def _derive_assignment_from_selected(
    distance_matrix: np.ndarray,
    y_vars: Dict[int, Any],
) -> Dict[Any, Any]:
    selected_indices = [
        j for j, var in y_vars.items() if var.value() and var.value() > 0.5
    ]
    x_vars: Dict[Any, Any] = {}
    for i in range(distance_matrix.shape[0]):
        if not selected_indices:
            continue
        assigned_j = min(selected_indices, key=lambda j: distance_matrix[i, j])
        x_vars[(i, assigned_j)] = _StaticBinaryVar()
    return x_vars


class _StaticBinaryVar:
    def value(self) -> float:
        return 1.0


def _legacy_demand_df(demand_df: pd.DataFrame) -> pd.DataFrame:
    legacy = demand_df.copy()
    legacy["lng"] = legacy["longitude"]
    legacy["lat"] = legacy["latitude"]
    return legacy


def _legacy_candidate_df(
    candidate_df: pd.DataFrame, demand_df: pd.DataFrame
) -> pd.DataFrame:
    legacy = candidate_df.copy()
    legacy["candidate_id"] = legacy["site_id"]
    legacy["lng"] = legacy["longitude"]
    legacy["lat"] = legacy["latitude"]
    if "weight" not in legacy.columns:
        demand_weights = demand_df.set_index("demand_id")["weight"].to_dict()
        fallback_weight = (
            float(demand_df["weight"].mean()) if not demand_df.empty else 1.0
        )
        legacy["weight"] = legacy["site_id"].map(demand_weights).fillna(fallback_weight)
    return legacy


def _legacy_response_to_solver_result(
    response: Dict[str, Any],
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    runtime_seconds: float,
    extra_metrics: Dict[str, Any],
) -> SolverResult:
    selected_sites = response["selected_sites"].copy()
    if "candidate_id" in selected_sites.columns:
        selected_sites["site_id"] = selected_sites["candidate_id"]
    if "lng" in selected_sites.columns:
        selected_sites["longitude"] = selected_sites["lng"]
    if "lat" in selected_sites.columns:
        selected_sites["latitude"] = selected_sites["lat"]

    assignments: List[Dict[str, Any]] = []
    demand_map = demand_df.set_index("demand_id").to_dict(orient="index")
    candidate_map = candidate_df.set_index("site_id").to_dict(orient="index")

    for item in response["assignments"]:
        site_id = int(item.get("candidate_id", item.get("site_id")))
        demand_id = int(item["demand_id"])
        demand_row = demand_map[demand_id]
        site_row = candidate_map[site_id]
        distance_m = float(item.get("distance_km", 0.0)) * 1000.0
        assignments.append(
            {
                "demand_id": demand_id,
                "site_id": site_id,
                "distance": round(distance_m, 4),
                "travel_time": round(distance_m / 1000 / 30 * 60, 4),
                "demand_weight": float(item.get("weight", demand_row["weight"])),
                "demand_longitude": float(demand_row["longitude"]),
                "demand_latitude": float(demand_row["latitude"]),
                "site_longitude": float(site_row["longitude"]),
                "site_latitude": float(site_row["latitude"]),
            }
        )

    stats = response.get("statistics", {})
    normalized_extra = {
        key: value for key, value in extra_metrics.items() if value is not None
    }
    if "covered_weight" in stats:
        normalized_extra["covered_demand"] = float(stats["covered_weight"])
    if "covered_demand_count" in stats and len(demand_df) >= int(
        stats["covered_demand_count"]
    ):
        normalized_extra["uncovered_demand_count"] = len(demand_df) - int(
            stats["covered_demand_count"]
        )

    return SolverResult(
        selected_sites=selected_sites,
        assignments=assignments,
        objective_value=float(stats.get("objective_value", 0.0)),
        runtime_seconds=round(runtime_seconds, 4),
        model_status="optimal",
        extra_metrics=normalized_extra,
    )


def _should_use_fast_solver(
    distance_matrix: np.ndarray, parameters: Dict[str, Any]
) -> bool:
    site_count = int(parameters.get("site_count", 0))
    calculation_mode = parameters.get("calculation_mode")
    if calculation_mode == "precise":
        return False
    if calculation_mode == "fast":
        return True
    return site_count >= 30 or distance_matrix.size > 400_000
