import numpy as np
from scipy.spatial.distance import cdist
from sklearn.cluster import KMeans


# ==========================================
# 1. 原创：带非线性拥堵惩罚与动态空间压制的启发式选址算法
# ==========================================
def run_optimization(
    df, budget, w_coverage, min_spacing, grid_limit, avg_charge_time, max_dist
):
    coords = df[["lat", "lng"]].values.astype(float)
    base_weights = df["base_weight"].values.astype(float)
    k_limit = int(budget / 50)

    w_c = w_coverage / 100.0
    w_e = 1.0 - w_c

    service_capacity = (grid_limit / 500.0) / (avg_charge_time / 60.0 + 0.1)
    local_pressure = base_weights / service_capacity
    current_utilities = (base_weights * w_c * 5.0) - (
        np.power(local_pressure, 2.0) * w_e * 2.0
    )

    final_indices = []
    selection_scores = []
    min_dist_km = min_spacing / 1000.0

    for _ in range(min(k_limit, len(df))):
        best_idx = np.argmax(current_utilities)
        max_score = current_utilities[best_idx]

        # 🚨 商业逻辑1：宁缺毋滥。如果最高边际收益已经 <= 0，说明区域彻底饱和，拒绝继续投资！
        if max_score <= 0:
            break

        final_indices.append(best_idx)
        selection_scores.append(max_score)

        best_coord = coords[best_idx]
        dists = np.linalg.norm(coords - best_coord, axis=1) * 111
        current_utilities[dists < min_dist_km] = -9999999.0

        spatial_penalty = np.exp(-dists / max_dist) * (base_weights[best_idx] * 2.0)
        current_utilities -= spatial_penalty
        current_utilities[best_idx] = -9999999.0

    result_df = df.iloc[final_indices].copy()

    # 🚨 商业逻辑2：分数归一化 (Min-Max Scaling)
    # 把干瘪的数学得分映射成 60 ~ 100 的商业推荐指数，让表格看起来非常高级
    if len(selection_scores) > 0:
        max_s = max(selection_scores)
        min_s = min(selection_scores)
        if max_s == min_s:
            normalized_scores = [100.0] * len(selection_scores)
        else:
            # 最高分映射为 100，最低分（但仍大于0）映射为 60
            normalized_scores = [
                60.0 + 40.0 * (s - min_s) / (max_s - min_s) for s in selection_scores
            ]
        result_df["final_score"] = normalized_scores
    else:
        result_df["final_score"] = selection_scores

    result_df["algorithm"] = "Dynamic Game Theory"
    return result_df


# ==========================================
# 2. 经典：K-Means 均值聚类选址
# ==========================================
def run_kmeans_optimization(df, budget):
    k_limit = int(budget / 50)
    coords = df[["lat", "lng"]].values.astype(float)
    weights = df["base_weight"].values.astype(float)

    kmeans = KMeans(n_clusters=k_limit, random_state=42, n_init=10)
    kmeans.fit(coords, sample_weight=weights)
    theoretical_centers = kmeans.cluster_centers_

    distances = cdist(theoretical_centers, coords)

    final_indices = []
    for i in range(k_limit):
        best_poi_idx = np.argmin(distances[i])
        final_indices.append(best_poi_idx)
        distances[:, best_poi_idx] = np.inf

    result_df = df.iloc[final_indices].copy()
    result_df["algorithm"] = "K-Means"
    return result_df


# ==========================================
# 3. 经典：贪心 P-Median (最小化加权总距离)
# ==========================================
def run_p_median_optimization(df, budget):
    k_limit = int(budget / 50)
    coords = df[["lat", "lng"]].values.astype(float)
    weights = df["base_weight"].values.astype(float)
    n_points = len(df)

    final_indices = []
    min_dist_to_facilities = np.full(n_points, np.inf)

    for _ in range(min(k_limit, n_points)):
        best_idx = -1
        max_cost_reduction = -np.inf

        for candidate_idx in range(n_points):
            if candidate_idx in final_indices:
                continue
            dist_to_candidate = (
                np.linalg.norm(coords - coords[candidate_idx], axis=1) * 111
            )
            new_min_dist = np.minimum(min_dist_to_facilities, dist_to_candidate)

            if _ == 0:
                cost_reduction = -np.sum(new_min_dist * weights)
            else:
                cost_reduction = np.sum(
                    (min_dist_to_facilities - new_min_dist) * weights
                )

            if cost_reduction > max_cost_reduction:
                max_cost_reduction = cost_reduction
                best_idx = candidate_idx
                best_new_min_dist = new_min_dist

        final_indices.append(best_idx)
        min_dist_to_facilities = best_new_min_dist

    result_df = df.iloc[final_indices].copy()
    result_df["algorithm"] = "P-Median (Greedy)"
    return result_df


# ==========================================
# 4. 经典：MCLP 最大覆盖选址
# ==========================================
def run_mclp_optimization(df, budget, service_radius_km=2.0):
    k_limit = int(budget / 50)
    coords = df[["lat", "lng"]].values.astype(float)
    weights = df["base_weight"].values.astype(float)
    n_points = len(df)

    final_indices = []
    is_covered = np.zeros(n_points, dtype=bool)

    for _ in range(min(k_limit, n_points)):
        best_idx = -1
        max_covered_weight = -1

        for candidate_idx in range(n_points):
            if candidate_idx in final_indices:
                continue
            dist_to_candidate = (
                np.linalg.norm(coords - coords[candidate_idx], axis=1) * 111
            )
            within_radius_mask = dist_to_candidate <= service_radius_km
            newly_covered_mask = within_radius_mask & (~is_covered)
            covered_weight = np.sum(weights[newly_covered_mask])

            if covered_weight > max_covered_weight:
                max_covered_weight = covered_weight
                best_idx = candidate_idx
                best_coverage_mask = newly_covered_mask

        if max_covered_weight <= 0:
            break
        final_indices.append(best_idx)
        is_covered = is_covered | best_coverage_mask

    result_df = df.iloc[final_indices].copy()
    result_df["algorithm"] = "MCLP"
    return result_df


# ==========================================
# 5. 经典：K-Center (最小化最大距离)
# ==========================================
def run_k_center_optimization(df, budget):
    k_limit = int(budget / 50)
    coords = df[["lat", "lng"]].values.astype(float)
    n_points = len(df)

    final_indices = [0]  # 默认从索引0开始
    min_dists = np.linalg.norm(coords - coords[final_indices[0]], axis=1) * 111

    for _ in range(1, min(k_limit, n_points)):
        furthest_idx = np.argmax(min_dists)
        final_indices.append(furthest_idx)
        dist_to_new_station = (
            np.linalg.norm(coords - coords[furthest_idx], axis=1) * 111
        )
        min_dists = np.minimum(min_dists, dist_to_new_station)

    result_df = df.iloc[final_indices].copy()
    result_df["algorithm"] = "K-Center"
    return result_df


# ==========================================
# 6. 智能：Simulated Annealing 模拟退火
# ==========================================
def run_sa_p_median(df, budget, max_iter=1000, initial_temp=500.0, cooling_rate=0.98):
    k_limit = int(budget / 50)
    coords = df[["lat", "lng"]].values.astype(float)
    weights = df["base_weight"].values.astype(float)
    n_points = len(df)

    def calculate_cost(solution_indices):
        centers = coords[solution_indices]
        dists = cdist(coords, centers) * 111
        min_dists = np.min(dists, axis=1)
        return np.sum(min_dists * weights)

    current_sol = list(np.random.choice(n_points, k_limit, replace=False))
    current_cost = calculate_cost(current_sol)

    best_sol = current_sol.copy()
    best_cost = current_cost
    temp = initial_temp

    for _ in range(max_iter):
        if temp < 0.1:
            break
        neighbor_sol = current_sol.copy()
        idx_to_remove = np.random.randint(k_limit)
        new_facility = np.random.randint(n_points)
        while new_facility in neighbor_sol:
            new_facility = np.random.randint(n_points)

        neighbor_sol[idx_to_remove] = new_facility
        neighbor_cost = calculate_cost(neighbor_sol)
        delta_cost = neighbor_cost - current_cost

        if delta_cost < 0 or np.random.rand() < np.exp(-delta_cost / temp):
            current_sol = neighbor_sol
            current_cost = neighbor_cost
            if current_cost < best_cost:
                best_sol = current_sol.copy()
                best_cost = current_cost
        temp *= cooling_rate

    result_df = df.iloc[best_sol].copy()
    result_df["algorithm"] = "Simulated Annealing"
    return result_df
