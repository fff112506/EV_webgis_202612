from dataclasses import dataclass
from typing import Any, Dict, List

import numpy as np
import pandas as pd


@dataclass
class SolverResult:
    selected_sites: pd.DataFrame
    assignments: List[Dict[str, Any]]
    objective_value: float
    runtime_seconds: float
    model_status: str
    extra_metrics: Dict[str, Any]


def validate_solver_input(
    demand_df: pd.DataFrame,
    candidate_df: pd.DataFrame,
    site_count: int,
) -> None:
    demand_required_columns = {"demand_id", "longitude", "latitude", "weight"}
    candidate_required_columns = {"site_id", "longitude", "latitude"}

    if demand_df.empty:
        raise ValueError("需求点为空，无法执行选址计算")
    if candidate_df.empty:
        raise ValueError("候选点为空，无法执行选址计算")
    if site_count <= 0:
        raise ValueError("site_count 必须大于 0")
    if site_count > len(candidate_df):
        raise ValueError("site_count 不能超过候选点数量")
    if not demand_required_columns.issubset(demand_df.columns):
        raise ValueError("需求点字段不完整")
    if not candidate_required_columns.issubset(candidate_df.columns):
        raise ValueError("候选点字段不完整")


def validate_distance_matrix(
    distance_matrix: np.ndarray,
    demand_count: int,
    candidate_count: int,
) -> None:
    if distance_matrix.shape != (demand_count, candidate_count):
        raise ValueError("距离矩阵维度不正确")
    if np.isnan(distance_matrix).any():
        raise ValueError("距离矩阵存在空值")
    if np.isinf(distance_matrix).any():
        raise ValueError("距离矩阵存在无穷大")
