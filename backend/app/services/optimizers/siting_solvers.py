from typing import Any, Dict, List

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist
from sklearn.cluster import KMeans


def solve_p_median(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
) -> Dict[str, Any]:
    _validate_input_frames(
        demand_df=demand_df,
        candidate_df=candidate_df,
        facility_count=facility_count,
    )

    demand_coords = demand_df[["lat", "lng"]].to_numpy(dtype=float)
    candidate_coords = candidate_df[["lat", "lng"]].to_numpy(dtype=float)
    weights = demand_df["weight"].to_numpy(dtype=float)

    distance_matrix = _build_distance_matrix_km(
        demand_coords=demand_coords,
        candidate_coords=candidate_coords,
    )

    selected_indices = _select_facilities_greedy(
        distance_matrix=distance_matrix,
        weights=weights,
        facility_count=facility_count,
    )

    assignment_result = _build_assignment_result(
        demand_df=demand_df,
        candidate_df=candidate_df,
        distance_matrix=distance_matrix,
        selected_indices=selected_indices,
        weights=weights,
    )

    selected_sites = candidate_df.iloc[selected_indices].copy().reset_index(drop=True)
    selected_sites["algorithm"] = "P-Median (Greedy)"
    selected_sites["selected_order"] = list(range(1, len(selected_sites) + 1))

    return {
        "selected_sites": selected_sites,
        "selected_indices": selected_indices,
        "assignments": assignment_result["assignments"],
        "statistics": assignment_result["statistics"],
    }


def solve_mclp(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
    service_radius_km: float,
) -> Dict[str, Any]:
    _validate_input_frames(
        demand_df=demand_df,
        candidate_df=candidate_df,
        facility_count=facility_count,
    )

    demand_coords = demand_df[["lat", "lng"]].to_numpy(dtype=float)
    candidate_coords = candidate_df[["lat", "lng"]].to_numpy(dtype=float)
    weights = demand_df["weight"].to_numpy(dtype=float)
    distance_matrix = _build_distance_matrix_km(
        demand_coords=demand_coords,
        candidate_coords=candidate_coords,
    )

    selected_indices = _select_facilities_mclp(
        distance_matrix=distance_matrix,
        weights=weights,
        facility_count=facility_count,
        service_radius_km=service_radius_km,
    )

    assignment_result = _build_assignment_result(
        demand_df=demand_df,
        candidate_df=candidate_df,
        distance_matrix=distance_matrix,
        selected_indices=selected_indices,
        weights=weights,
    )

    if not selected_indices:
        return {
            "selected_sites": candidate_df.iloc[[]].copy(),
            "selected_indices": [],
            "assignments": [],
            "statistics": {
                "objective_value": 0.0,
                "avg_weighted_distance_km": 0.0,
                "max_assigned_distance_km": 0.0,
                "covered_demand_count": 0,
                "covered_weight": 0.0,
                "coverage_ratio": 0.0,
                "service_radius_km": round(service_radius_km, 4),
            },
        }

    coverage_mask = (
        np.min(distance_matrix[:, selected_indices], axis=1) <= service_radius_km
    )
    covered_weight = float(np.sum(weights[coverage_mask]))
    total_weight = float(np.sum(weights))

    selected_sites = candidate_df.iloc[selected_indices].copy().reset_index(drop=True)
    selected_sites["algorithm"] = "MCLP"
    selected_sites["selected_order"] = list(range(1, len(selected_sites) + 1))

    assignment_result["statistics"].update(
        {
            "covered_demand_count": int(np.sum(coverage_mask)),
            "covered_weight": round(covered_weight, 4),
            "coverage_ratio": round(
                covered_weight / total_weight if total_weight > 0 else 0.0,
                4,
            ),
            "service_radius_km": round(service_radius_km, 4),
        }
    )

    return {
        "selected_sites": selected_sites,
        "selected_indices": selected_indices,
        "assignments": assignment_result["assignments"],
        "statistics": assignment_result["statistics"],
    }


def solve_k_center(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
) -> Dict[str, Any]:
    _validate_input_frames(
        demand_df=demand_df,
        candidate_df=candidate_df,
        facility_count=facility_count,
    )

    demand_coords = demand_df[["lat", "lng"]].to_numpy(dtype=float)
    candidate_coords = candidate_df[["lat", "lng"]].to_numpy(dtype=float)
    weights = demand_df["weight"].to_numpy(dtype=float)
    distance_matrix = _build_distance_matrix_km(
        demand_coords=demand_coords,
        candidate_coords=candidate_coords,
    )

    selected_indices = _select_facilities_k_center(
        distance_matrix=distance_matrix,
        weights=weights,
        facility_count=facility_count,
    )

    assignment_result = _build_assignment_result(
        demand_df=demand_df,
        candidate_df=candidate_df,
        distance_matrix=distance_matrix,
        selected_indices=selected_indices,
        weights=weights,
    )

    selected_distance_matrix = distance_matrix[:, selected_indices]
    assignment_result["statistics"]["center_objective_value"] = round(
        float(np.max(np.min(selected_distance_matrix, axis=1))),
        4,
    )

    selected_sites = candidate_df.iloc[selected_indices].copy().reset_index(drop=True)
    selected_sites["algorithm"] = "K-Center"
    selected_sites["selected_order"] = list(range(1, len(selected_sites) + 1))

    return {
        "selected_sites": selected_sites,
        "selected_indices": selected_indices,
        "assignments": assignment_result["assignments"],
        "statistics": assignment_result["statistics"],
    }


def solve_kmeans(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
) -> Dict[str, Any]:
    _validate_input_frames(
        demand_df=demand_df,
        candidate_df=candidate_df,
        facility_count=facility_count,
    )

    weights = demand_df["weight"].to_numpy(dtype=float)
    candidate_coords = candidate_df[["lat", "lng"]].to_numpy(dtype=float)
    kmeans = KMeans(n_clusters=facility_count, random_state=42, n_init=10)
    kmeans.fit(
        candidate_coords, sample_weight=np.maximum(weights[: len(candidate_df)], 1.0)
    )
    theoretical_centers = kmeans.cluster_centers_
    center_distances = cdist(theoretical_centers, candidate_coords)

    selected_indices = []
    for i in range(facility_count):
        best_idx = int(np.argmin(center_distances[i]))
        if best_idx in selected_indices:
            center_distances[i, best_idx] = np.inf
            best_idx = int(np.argmin(center_distances[i]))
        selected_indices.append(best_idx)
        center_distances[:, best_idx] = np.inf

    return _build_selection_response(
        algorithm_name="K-Means",
        demand_df=demand_df,
        candidate_df=candidate_df,
        selected_indices=selected_indices,
    )


def solve_simulated_annealing(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
    max_iter: int,
    initial_temp: float,
    cooling_rate: float,
) -> Dict[str, Any]:
    _validate_input_frames(
        demand_df=demand_df,
        candidate_df=candidate_df,
        facility_count=facility_count,
    )

    np.random.seed(42)
    demand_coords = demand_df[["lat", "lng"]].to_numpy(dtype=float)
    candidate_coords = candidate_df[["lat", "lng"]].to_numpy(dtype=float)
    weights = demand_df["weight"].to_numpy(dtype=float)
    distance_matrix = _build_distance_matrix_km(demand_coords, candidate_coords)

    def calculate_cost(solution_indices: List[int]) -> float:
        selected_distance_matrix = distance_matrix[:, solution_indices]
        min_dists = np.min(selected_distance_matrix, axis=1)
        return float(np.sum(min_dists * weights))

    current_solution = list(
        np.random.choice(len(candidate_df), facility_count, replace=False)
    )
    current_cost = calculate_cost(current_solution)
    best_solution = current_solution.copy()
    best_cost = current_cost
    temp = initial_temp

    for _ in range(max_iter):
        if temp < 0.1:
            break
        neighbor = current_solution.copy()
        idx_to_remove = int(np.random.randint(facility_count))
        new_facility = int(np.random.randint(len(candidate_df)))
        while new_facility in neighbor:
            new_facility = int(np.random.randint(len(candidate_df)))
        neighbor[idx_to_remove] = new_facility
        neighbor_cost = calculate_cost(neighbor)
        delta_cost = neighbor_cost - current_cost

        if delta_cost < 0 or np.random.rand() < np.exp(-delta_cost / temp):
            current_solution = neighbor
            current_cost = neighbor_cost
            if current_cost < best_cost:
                best_solution = current_solution.copy()
                best_cost = current_cost
        temp *= cooling_rate

    response = _build_selection_response(
        algorithm_name="Simulated Annealing",
        demand_df=demand_df,
        candidate_df=candidate_df,
        selected_indices=best_solution,
    )
    response["statistics"]["annealing_best_cost"] = round(best_cost, 4)
    return response


def solve_dynamic_game(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
    w_coverage: float,
    min_spacing_meter: float,
    grid_limit: float,
    avg_charge_time_min: float,
    max_dist_km: float,
) -> Dict[str, Any]:
    _validate_input_frames(
        demand_df=demand_df,
        candidate_df=candidate_df,
        facility_count=facility_count,
    )

    coords = candidate_df[["lat", "lng"]].to_numpy(dtype=float)
    base_weights = candidate_df["weight"].to_numpy(dtype=float)
    w_c = w_coverage / 100.0
    w_e = 1.0 - w_c
    service_capacity = (grid_limit / 500.0) / (avg_charge_time_min / 60.0 + 0.1)
    local_pressure = base_weights / service_capacity
    current_utilities = (
        base_weights * w_c * 5.0 - np.power(local_pressure, 2.0) * w_e * 2.0
    )

    final_indices = []
    selection_scores = []
    min_dist_km = min_spacing_meter / 1000.0

    for _ in range(min(facility_count, len(candidate_df))):
        best_idx = int(np.argmax(current_utilities))
        max_score = float(current_utilities[best_idx])
        if max_score < -1e5:
            break

        final_indices.append(best_idx)
        selection_scores.append(max_score)
        best_coord = coords[best_idx]
        dists = np.linalg.norm(coords - best_coord, axis=1) * 111.0
        current_utilities[dists < min_dist_km] = -99999.0
        spatial_penalty = np.exp(-dists / max_dist_km) * (base_weights[best_idx] * 2.0)
        current_utilities -= spatial_penalty
        current_utilities[best_idx] = -99999.0

    response = _build_selection_response(
        algorithm_name="Dynamic Game Theory",
        demand_df=demand_df,
        candidate_df=candidate_df,
        selected_indices=final_indices,
    )
    response["statistics"]["selection_scores"] = [
        round(score, 4) for score in selection_scores
    ]
    return response


def solve_nsga2(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
    population_size: int,
    generations: int,
) -> Dict[str, Any]:
    _validate_input_frames(
        demand_df=demand_df,
        candidate_df=candidate_df,
        facility_count=facility_count,
    )

    import random

    random.seed(42)
    np.random.seed(42)

    num_candidate = min(max(40, facility_count * 3), 240, len(candidate_df))
    sub_df = candidate_df.head(num_candidate).copy().reset_index(drop=True)
    coords = sub_df[["lat", "lng"]].to_numpy(dtype=float)
    nominal_demand = sub_df["weight"].to_numpy(dtype=float) * 10.0
    demand_fluctuation = nominal_demand * 0.2

    data = {
        "demand_coords": coords,
        "candidate_coords": coords,
        "nominal_demand": nominal_demand,
        "demand_fluctuation": demand_fluctuation,
        "fix_cost": np.random.randint(200, 400, num_candidate),
        "unit_cost": np.random.randint(8, 15, num_candidate),
        "oper_cost": np.random.uniform(1.5, 3.0, num_candidate),
        "min_piles": np.full(num_candidate, 2),
        "max_piles": np.random.randint(10, 25, num_candidate),
        "nominal_mu": np.random.uniform(3.5, 5.0, num_candidate),
        "mu_fluctuation": np.random.uniform(3.5, 5.0, num_candidate) * 0.15,
        "a": np.ones((num_candidate, num_candidate)),
        "single_power": 150,
        "total_power_limit": 20000,
        "total_budget": facility_count * 50,
        "service_fee": 40,
        "epsilon_loss": 0.10,
        "capacity_factor": 2.5,
        "hours_per_year": 8760,
    }

    min_piles = data["min_piles"]
    max_piles = data["max_piles"]
    population = [
        _random_individual(num_candidate, min_piles, max_piles)
        for _ in range(population_size)
    ]

    def eval_pop(pop: List[List[int]]) -> List[Dict[str, Any]]:
        individuals = []
        for chrom in pop:
            y, n = _decode_individual(chrom, num_candidate, min_piles, max_piles)
            cov, profit = _evaluate_objectives(y, n, data)
            individuals.append(
                {
                    "chromosome": chrom,
                    "objectives": (cov, profit),
                    "y": y,
                    "n": n,
                }
            )
        return individuals

    for _ in range(generations):
        individuals = eval_pop(population)
        rank = _fast_non_dominated_sort(individuals)
        distance = _crowding_distance(individuals)
        sorted_idx = sorted(
            range(len(individuals)), key=lambda i: (rank[i], -distance[i])
        )
        elite_size = max(1, population_size // 3)
        new_population = [
            individuals[sorted_idx[i]]["chromosome"] for i in range(elite_size)
        ]

        while len(new_population) < population_size:
            p1 = _selection(individuals, rank, distance)["chromosome"]
            p2 = _selection(individuals, rank, distance)["chromosome"]
            c1, c2 = _crossover(p1, p2, crossover_prob=0.9)
            new_population.append(
                _mutate(c1, num_candidate, min_piles, max_piles, mutation_prob=0.3)
            )
            if len(new_population) < population_size:
                new_population.append(
                    _mutate(
                        c2,
                        num_candidate,
                        min_piles,
                        max_piles,
                        mutation_prob=0.3,
                    )
                )
        population = new_population

    final_individuals = eval_pop(population)
    feasible = [ind for ind in final_individuals if ind["objectives"][0] > -1e5]
    pareto_solutions = _get_pareto_front(feasible)

    if not pareto_solutions:
        return {
            "selected_sites": candidate_df.iloc[[]].copy(),
            "selected_indices": [],
            "assignments": [],
            "statistics": {
                "objective_value": 0.0,
                "avg_weighted_distance_km": 0.0,
                "max_assigned_distance_km": 0.0,
                "pareto_solution_count": 0,
            },
        }

    first_solution = pareto_solutions[0]
    active_indices = [i for i, v in enumerate(first_solution["y"]) if v == 1]
    active_indices = active_indices[:facility_count]
    if len(active_indices) < facility_count:
        fallback_indices = [
            int(idx)
            for idx in np.argsort(-nominal_demand)
            if int(idx) not in active_indices
        ]
        active_indices.extend(fallback_indices[: facility_count - len(active_indices)])

    response = _build_selection_response(
        algorithm_name="NSGA-II",
        demand_df=demand_df,
        candidate_df=sub_df,
        selected_indices=active_indices,
    )
    response["statistics"].update(
        {
            "pareto_solution_count": len(pareto_solutions),
            "nsga_coverage_score": round(first_solution["objectives"][0], 4),
            "nsga_profit_score": round(first_solution["objectives"][1], 4),
        }
    )
    return response


def _build_selection_response(
    algorithm_name: str,
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    selected_indices: List[int],
) -> Dict[str, Any]:
    weights = demand_df["weight"].to_numpy(dtype=float)
    distance_matrix = _build_distance_matrix_km(
        demand_df[["lat", "lng"]].to_numpy(dtype=float),
        candidate_df[["lat", "lng"]].to_numpy(dtype=float),
    )
    assignment_result = _build_assignment_result(
        demand_df=demand_df,
        candidate_df=candidate_df,
        distance_matrix=distance_matrix,
        selected_indices=selected_indices,
        weights=weights,
    )
    selected_sites = candidate_df.iloc[selected_indices].copy().reset_index(drop=True)
    selected_sites["algorithm"] = algorithm_name
    selected_sites["selected_order"] = list(range(1, len(selected_sites) + 1))
    return {
        "selected_sites": selected_sites,
        "selected_indices": selected_indices,
        "assignments": assignment_result["assignments"],
        "statistics": assignment_result["statistics"],
    }


def _validate_input_frames(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    facility_count: int,
) -> None:
    demand_required_columns = {"demand_id", "lng", "lat", "weight"}
    candidate_required_columns = {"candidate_id", "lng", "lat"}

    if demand_df.empty:
        raise ValueError("需求点为空，无法执行选址分析")
    if candidate_df.empty:
        raise ValueError("候选点为空，无法执行选址分析")
    if facility_count <= 0:
        raise ValueError("facility_count 必须大于 0")

    if not demand_required_columns.issubset(set(demand_df.columns)):
        raise ValueError("需求点数据缺少必要字段")
    if not candidate_required_columns.issubset(set(candidate_df.columns)):
        raise ValueError("候选点数据缺少必要字段")

    if facility_count > len(candidate_df):
        raise ValueError("facility_count 不能大于候选点数量")


def _build_distance_matrix_km(
    demand_coords: np.ndarray,
    candidate_coords: np.ndarray,
) -> np.ndarray:
    lat_diff = demand_coords[:, np.newaxis, 0] - candidate_coords[np.newaxis, :, 0]
    lng_diff = demand_coords[:, np.newaxis, 1] - candidate_coords[np.newaxis, :, 1]
    euclidean_degree = np.sqrt(np.square(lat_diff) + np.square(lng_diff))
    return euclidean_degree * 111.0


def _select_facilities_greedy(
    distance_matrix: np.ndarray,
    weights: np.ndarray,
    facility_count: int,
) -> List[int]:
    selected_indices = []
    current_min_dist = np.full(distance_matrix.shape[0], np.inf)

    for _ in range(facility_count):
        best_candidate_idx = -1
        best_cost = np.inf
        best_new_min_dist = None

        for candidate_idx in range(distance_matrix.shape[1]):
            if candidate_idx in selected_indices:
                continue

            candidate_dist = distance_matrix[:, candidate_idx]
            new_min_dist = np.minimum(current_min_dist, candidate_dist)
            total_cost = float(np.sum(new_min_dist * weights))

            if total_cost < best_cost:
                best_cost = total_cost
                best_candidate_idx = candidate_idx
                best_new_min_dist = new_min_dist

        if best_candidate_idx < 0 or best_new_min_dist is None:
            break

        selected_indices.append(best_candidate_idx)
        current_min_dist = best_new_min_dist

    return selected_indices


def _select_facilities_mclp(
    distance_matrix: np.ndarray,
    weights: np.ndarray,
    facility_count: int,
    service_radius_km: float,
) -> List[int]:
    selected_indices = []
    covered_mask = np.zeros(distance_matrix.shape[0], dtype=bool)

    for _ in range(facility_count):
        best_candidate_idx = -1
        best_covered_weight = -1.0

        for candidate_idx in range(distance_matrix.shape[1]):
            if candidate_idx in selected_indices:
                continue

            candidate_cover_mask = (
                distance_matrix[:, candidate_idx] <= service_radius_km
            )
            newly_covered_mask = candidate_cover_mask & (~covered_mask)
            covered_weight = float(np.sum(weights[newly_covered_mask]))

            if covered_weight > best_covered_weight:
                best_covered_weight = covered_weight
                best_candidate_idx = candidate_idx

        if best_candidate_idx < 0:
            break

        selected_indices.append(best_candidate_idx)
        covered_mask = covered_mask | (
            distance_matrix[:, best_candidate_idx] <= service_radius_km
        )

    return selected_indices


def _select_facilities_k_center(
    distance_matrix: np.ndarray,
    weights: np.ndarray,
    facility_count: int,
) -> List[int]:
    if distance_matrix.shape[1] == 0:
        return []

    weighted_distance_sum = np.sum(distance_matrix * weights[:, np.newaxis], axis=0)
    first_idx = int(np.argmin(weighted_distance_sum))
    selected_indices = [first_idx]
    current_min_dist = distance_matrix[:, first_idx].copy()

    for _ in range(1, facility_count):
        best_candidate_idx = -1
        best_max_dist = np.inf
        best_new_min_dist = None

        for candidate_idx in range(distance_matrix.shape[1]):
            if candidate_idx in selected_indices:
                continue

            new_min_dist = np.minimum(
                current_min_dist,
                distance_matrix[:, candidate_idx],
            )
            max_dist = float(np.max(new_min_dist))

            if max_dist < best_max_dist:
                best_max_dist = max_dist
                best_candidate_idx = candidate_idx
                best_new_min_dist = new_min_dist

        if best_candidate_idx < 0 or best_new_min_dist is None:
            break

        selected_indices.append(best_candidate_idx)
        current_min_dist = best_new_min_dist

    return selected_indices


def _build_assignment_result(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    distance_matrix: np.ndarray,
    selected_indices: List[int],
    weights: np.ndarray,
) -> Dict[str, Any]:
    if not selected_indices:
        return {
            "assignments": [],
            "statistics": {
                "objective_value": 0.0,
                "avg_weighted_distance_km": 0.0,
                "max_assigned_distance_km": 0.0,
            },
        }

    selected_distance_matrix = distance_matrix[:, selected_indices]
    assigned_relative_indices = np.argmin(selected_distance_matrix, axis=1)
    assigned_distance_km = np.min(selected_distance_matrix, axis=1)

    assignments = []
    weighted_distance_sum = 0.0
    total_weight = float(np.sum(weights))

    for demand_position, selected_position in enumerate(assigned_relative_indices):
        candidate_row = candidate_df.iloc[selected_indices[selected_position]]
        demand_row = demand_df.iloc[demand_position]
        distance_km = float(assigned_distance_km[demand_position])
        weight = float(demand_row["weight"])
        weighted_distance_sum += distance_km * weight

        assignments.append(
            {
                "demand_id": int(demand_row["demand_id"]),
                "candidate_id": int(candidate_row["candidate_id"]),
                "distance_km": round(distance_km, 4),
                "weight": round(weight, 4),
            }
        )

    return {
        "assignments": assignments,
        "statistics": {
            "objective_value": round(weighted_distance_sum, 4),
            "avg_weighted_distance_km": round(
                weighted_distance_sum / total_weight if total_weight > 0 else 0.0,
                4,
            ),
            "max_assigned_distance_km": round(
                float(np.max(assigned_distance_km)),
                4,
            ),
        },
    }


def _decode_individual(
    individual: List[int],
    num_candidate: int,
    min_piles: np.ndarray,
    max_piles: np.ndarray,
) -> Any:
    y = individual[:num_candidate]
    n = individual[num_candidate:]
    for i in range(num_candidate):
        if y[i] == 0:
            n[i] = 0
        else:
            n[i] = max(min_piles[i], min(max_piles[i], n[i]))
    return y, n


def _encode_individual(y: List[int], n: List[int]) -> List[int]:
    return list(y) + list(n)


def _random_individual(
    num_candidate: int,
    min_piles: np.ndarray,
    max_piles: np.ndarray,
) -> List[int]:
    import random

    y = [random.randint(0, 1) for _ in range(num_candidate)]
    n = []
    for i in range(num_candidate):
        if y[i] == 1:
            n.append(random.randint(int(min_piles[i]), int(max_piles[i])))
        else:
            n.append(0)
    return _encode_individual(y, n)


def _check_constraints_soft(y: List[int], n: List[int], data: Dict[str, Any]) -> float:
    fix_cost = data["fix_cost"]
    unit_cost = data["unit_cost"]
    single_power = data["single_power"]
    total_budget = data["total_budget"]
    total_power_limit = data["total_power_limit"]
    min_piles = data["min_piles"]
    max_piles = data["max_piles"]

    total_cost = sum(fix_cost[i] * y[i] + unit_cost[i] * n[i] for i in range(len(y)))
    total_power = sum(single_power * n[i] for i in range(len(y)))
    penalty = 1.0

    if total_cost > total_budget:
        penalty *= max(0, 1 - (total_cost - total_budget) / total_budget)
    if total_power > total_power_limit:
        penalty *= max(0, 1 - (total_power - total_power_limit) / total_power_limit)

    active_indices = [i for i, v in enumerate(y) if v == 1]
    if len(active_indices) > 1:
        active_coords = data["candidate_coords"][active_indices]
        from scipy.spatial.distance import pdist

        dist_matrix_km = pdist(active_coords) * 111.0
        num_violations = np.sum(dist_matrix_km < 0.8)
        if num_violations > 0:
            penalty *= 0.1 ** int(num_violations)

    for i in range(len(y)):
        if y[i] == 1 and (n[i] < min_piles[i] or n[i] > max_piles[i]):
            penalty *= 0.5
        if y[i] == 0 and n[i] != 0:
            penalty *= 0.5

    return penalty


def _evaluate_objectives(y: List[int], n: List[int], data: Dict[str, Any]) -> Any:
    import random

    nominal_demand = data["nominal_demand"]
    demand_fluctuation = data["demand_fluctuation"]
    a = data["a"]
    nominal_mu = data["nominal_mu"]
    mu_fluctuation = data["mu_fluctuation"]
    service_fee = data["service_fee"]
    epsilon_loss = data["epsilon_loss"]
    fix_cost = data["fix_cost"]
    unit_cost = data["unit_cost"]
    oper_cost = data["oper_cost"]
    capacity_factor = data["capacity_factor"]
    hours_per_year = data["hours_per_year"]
    num_demand = len(nominal_demand)
    num_candidate = len(y)

    feasibility = _check_constraints_soft(y, n, data)
    robust_demand = nominal_demand + demand_fluctuation
    dist_matrix = cdist(data["demand_coords"], data["candidate_coords"])
    mu_min = [nominal_mu[i] - mu_fluctuation[i] for i in range(num_candidate)]
    max_service_rate = [
        n[i] * mu_min[i] * capacity_factor for i in range(num_candidate)
    ]

    assigned_demand = np.zeros(num_candidate)
    coverage = 0.0
    for j in range(num_demand):
        candidates = [i for i in range(num_candidate) if y[i] == 1 and a[i][j] == 1]
        if not candidates:
            continue
        best_i = min(candidates, key=lambda i: dist_matrix[j, i])
        if assigned_demand[best_i] + robust_demand[j] <= max_service_rate[best_i]:
            assigned_demand[best_i] += robust_demand[j]
            coverage += nominal_demand[j]

    total_revenue_per_hour = service_fee * (1 - epsilon_loss) * assigned_demand.sum()
    total_revenue_year = total_revenue_per_hour * hours_per_year / 10000
    total_cost_year = sum(
        fix_cost[i] * y[i] + (unit_cost[i] + oper_cost[i]) * n[i]
        for i in range(num_candidate)
    )
    profit = total_revenue_year - total_cost_year
    coverage *= feasibility
    profit *= feasibility
    coverage += random.uniform(-0.1, 0.1)
    profit += random.uniform(-0.5, 0.5)
    return coverage, profit


def _get_pareto_front(individuals: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    pareto = []
    for ind in individuals:
        dominated = False
        for other in individuals:
            if (
                other["objectives"][0] >= ind["objectives"][0]
                and other["objectives"][1] >= ind["objectives"][1]
                and (
                    other["objectives"][0] > ind["objectives"][0]
                    or other["objectives"][1] > ind["objectives"][1]
                )
            ):
                dominated = True
                break
        if not dominated:
            pareto.append(ind)
    unique = {}
    for ind in pareto:
        key = (
            round(ind["objectives"][0], 3),
            round(ind["objectives"][1], 3),
            tuple(ind["chromosome"]),
        )
        if key not in unique:
            unique[key] = ind
    return list(unique.values())


def _fast_non_dominated_sort(individuals: List[Dict[str, Any]]) -> List[int]:
    n = len(individuals)
    dominated_count = [0] * n
    dominates = [[] for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            cov_i, pro_i = individuals[i]["objectives"]
            cov_j, pro_j = individuals[j]["objectives"]
            if cov_i >= cov_j and pro_i >= pro_j and (cov_i > cov_j or pro_i > pro_j):
                dominates[i].append(j)
            elif cov_j >= cov_i and pro_j >= pro_i and (cov_j > cov_i or pro_j > pro_i):
                dominated_count[i] += 1
    rank = [0] * n
    current_rank = 1
    front = [i for i in range(n) if dominated_count[i] == 0]
    while front:
        for i in front:
            rank[i] = current_rank
        next_front = []
        for i in front:
            for j in dominates[i]:
                dominated_count[j] -= 1
                if dominated_count[j] == 0:
                    next_front.append(j)
        front = next_front
        current_rank += 1
    return rank


def _crowding_distance(individuals: List[Dict[str, Any]]) -> List[float]:
    n = len(individuals)
    distance = [0.0] * n
    if n == 0:
        return distance
    sorted_idx = sorted(range(n), key=lambda i: individuals[i]["objectives"][0])
    distance[sorted_idx[0]] = distance[sorted_idx[-1]] = float("inf")
    if n > 2:
        f_max = individuals[sorted_idx[-1]]["objectives"][0]
        f_min = individuals[sorted_idx[0]]["objectives"][0]
        if f_max > f_min:
            for k in range(1, n - 1):
                distance[sorted_idx[k]] += (
                    individuals[sorted_idx[k + 1]]["objectives"][0]
                    - individuals[sorted_idx[k - 1]]["objectives"][0]
                ) / (f_max - f_min)

    sorted_idx = sorted(range(n), key=lambda i: individuals[i]["objectives"][1])
    distance[sorted_idx[0]] = distance[sorted_idx[-1]] = float("inf")
    if n > 2:
        f_max = individuals[sorted_idx[-1]]["objectives"][1]
        f_min = individuals[sorted_idx[0]]["objectives"][1]
        if f_max > f_min:
            for k in range(1, n - 1):
                distance[sorted_idx[k]] += (
                    individuals[sorted_idx[k + 1]]["objectives"][1]
                    - individuals[sorted_idx[k - 1]]["objectives"][1]
                ) / (f_max - f_min)
    return distance


def _selection(
    individuals: List[Dict[str, Any]],
    rank: List[int],
    distance: List[float],
) -> Dict[str, Any]:
    import random

    idx1, idx2 = random.sample(range(len(individuals)), 2)
    if rank[idx1] < rank[idx2]:
        return individuals[idx1]
    if rank[idx1] > rank[idx2]:
        return individuals[idx2]
    return individuals[idx1] if distance[idx1] > distance[idx2] else individuals[idx2]


def _crossover(
    parent1: List[int],
    parent2: List[int],
    crossover_prob: float = 0.9,
) -> Any:
    import random

    if random.random() < crossover_prob:
        point = random.randint(1, len(parent1) - 1)
        return (
            parent1[:point] + parent2[point:],
            parent2[:point] + parent1[point:],
        )
    return parent1.copy(), parent2.copy()


def _mutate(
    individual: List[int],
    num_candidate: int,
    min_piles: np.ndarray,
    max_piles: np.ndarray,
    mutation_prob: float = 0.3,
) -> List[int]:
    import random

    if random.random() < mutation_prob:
        idx = random.randint(0, len(individual) - 1)
        if idx < num_candidate:
            individual[idx] = 1 - individual[idx]
            if individual[idx] == 0:
                individual[idx + num_candidate] = 0
        else:
            site_idx = idx - num_candidate
            if individual[site_idx] == 1:
                individual[idx] = random.randint(
                    int(min_piles[site_idx]),
                    int(max_piles[site_idx]),
                )
    return individual
