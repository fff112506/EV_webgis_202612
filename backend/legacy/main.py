import json
from typing import Literal, Optional

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from shapely.geometry import Point, Polygon

# 引入数据库持久化层
from .database import (
    create_user,
    get_all_scenarios_from_db,
    get_scenario_from_db,
    get_user_scenarios_from_db,
    save_scenario_to_db,
    verify_user,
)

from .demand import build_poi_candidates, coordinates, load_snapshot

# 引入优化算法
from .optimizer import (
    run_k_center_optimization,
    run_kmeans_optimization,
    run_mclp_optimization,
    run_optimization,
    run_p_median_optimization,
    run_sa_p_median,
)

router = APIRouter(tags=["主站登录与选址"])


# ==========================================
# 数据交互模型协议 (Pydantic)
# ==========================================
class UserAuthRequest(BaseModel):
    username: str
    password: str


PoiProfile = Literal["parking", "mixed"]


class OptimizeRequest(BaseModel):
    budget: float
    w_coverage: float
    min_spacing: float
    grid_limit: float
    avg_time: float
    max_dist: float
    selected_polygon: Optional[list] = None  # 允许为 null 防止422错误
    mode: str = "poi"
    poi_profile: Literal["all", "parking", "mixed"] = "all"
    manual_points: list = []
    uploaded_points: list = []
    algorithms: list = ["dynamic"]


class SaveScenarioRequest(BaseModel):
    name: str
    algorithms: list
    parameters: dict
    results: list


def weighted_points(snapshot, points, category, fallback, bonus=0):
    # Preserve the strict < 0.005 degree window used for grid/manual/upload.
    neighbors = snapshot.demand_tree.query_ball_point(points, np.nextafter(0.005, 0.0))
    weights = snapshot.demand["base_weight"].to_numpy()
    frame = pd.DataFrame(points, columns=["lat", "lng"])
    frame["category"] = category
    frame["base_weight"] = [
        np.log1p(weights[indices].sum()) * 5 + bonus if indices else fallback
        for indices in neighbors
    ]
    return frame


def build_candidate_preview(target_df: pd.DataFrame, limit: int = 500) -> list[dict]:
    """Return a deterministic, lightweight sample for background map context."""
    columns = ["lat", "lng", "category", "base_weight"]
    preview = target_df[columns].dropna(subset=["lat", "lng"]).copy()
    if len(preview) > limit:
        preview = preview.sample(n=limit, random_state=42)
    return preview.to_dict(orient="records")


def attach_poi_coverage(results: list[dict], service_radius_km: float, demand: pd.DataFrame) -> list[dict]:
    """Attach real POI category counts within each recommended site's radius."""
    radius = max(0.1, min(float(service_radius_km), 20.0))
    poi_lat = demand["lat"].to_numpy(dtype=float)
    poi_lng = demand["lng"].to_numpy(dtype=float)
    poi_categories = demand["category"].astype(str).to_numpy()

    weights = demand["base_weight"].to_numpy(dtype=float)
    for item in results:
        lat = float(item["lat"])
        lng = float(item["lng"])
        lat_km = (poi_lat - lat) * 111.0
        lng_km = (poi_lng - lng) * (111.0 * np.cos(np.radians(lat)))
        within_radius = (lat_km * lat_km + lng_km * lng_km) <= radius * radius
        categories, counts = np.unique(
            poi_categories[within_radius], return_counts=True
        )
        item["coverage_poi"] = {
            str(category): int(count) for category, count in zip(categories, counts)
        }
        item["coverage_poi_total"] = int(np.sum(within_radius))
        item["coverage_poi_weight"] = float(weights[within_radius].sum())
        item["coverage_basis"] = "charging_demand_v1"
        item["service_radius_km"] = radius

    return results


# ==========================================
# 业务路由接口实现
# ==========================================


@router.post("/api/register")
def register(req: UserAuthRequest):
    u_id = create_user(req.username, req.password)
    if u_id is None:
        raise HTTPException(status_code=400, detail="用户名已存在或注册异常！")
    return {"status": "success", "user_id": u_id}


@router.post("/api/login")
def login(req: UserAuthRequest):
    u_id = verify_user(req.username, req.password)
    if u_id is None:
        raise HTTPException(status_code=401, detail="用户名或密码不正确！")
    return {"status": "success", "user_id": u_id, "username": req.username}


@router.get("/api/poi-candidates/preview")
def preview_poi_candidates(profile: PoiProfile = "parking"):
    candidates = build_poi_candidates(load_snapshot(), profile)
    return {
        "total": len(candidates),
        "counts": {str(category): int(count) for category, count in candidates["category"].value_counts().items()},
        "points": build_candidate_preview(candidates),
    }


@router.post("/api/optimize")
def optimize(req: OptimizeRequest):
    snapshot = load_snapshot()
    demand = snapshot.demand

    if req.mode == "poi":
        target_df = build_poi_candidates(snapshot, req.poi_profile)
    elif req.mode == "grid":
        if req.selected_polygon:
            poly = Polygon([(p[1], p[0]) for p in req.selected_polygon[0]])
        else:
            min_lng, max_lng = demand["lng"].min(), demand["lng"].max()
            min_lat, max_lat = demand["lat"].min(), demand["lat"].max()
            poly = Polygon(
                [
                    (min_lng, min_lat),
                    (max_lng, min_lat),
                    (max_lng, max_lat),
                    (min_lng, max_lat),
                ]
            )
        minx, miny, maxx, maxy = poly.bounds
        lngs = np.arange(minx, maxx, 0.005)
        lats = np.arange(miny, maxy, 0.005)

        points = [(lat, lng) for lng in lngs for lat in lats if poly.contains(Point(lng, lat))]
        if not points:
            raise HTTPException(400, "武汉市范围内无法生成网格候选点")
        target_df = weighted_points(snapshot, points, "grid_virtual", fallback=1)
    elif req.mode in {"manual", "upload"}:
        manual = req.mode == "manual"
        points = []
        for point in (req.manual_points if manual else req.uploaded_points):
            if isinstance(point, dict):
                lat = point.get("纬度") or point.get("latitude") or point.get("lat")
                lng = point.get("经度") or point.get("longitude") or point.get("lng")
            elif isinstance(point, (list, tuple)) and len(point) >= 2:
                lat, lng = point[:2]
            else:
                continue
            valid = coordinates({"latitude": lat, "longitude": lng})
            if valid:
                points.append(valid)
        if not points:
            raise HTTPException(400, "缺少有效的武汉市范围内候选点坐标")
        target_df = weighted_points(
            snapshot, points, "manual_selection" if manual else "uploaded_point",
            fallback=5 if manual else 3, bonus=10 if manual else 0,
        )
    else:
        raise HTTPException(422, "未知候选点模式")

    if req.mode != "poi":
        target_df = snapshot.exclude_existing(target_df)

    # 预先裁剪区域（仅针对 POI 筛选模式）
    if req.mode == "poi" and req.selected_polygon:
        poly = Polygon([(p[1], p[0]) for p in req.selected_polygon[0]])
        target_df = target_df[
            target_df.apply(
                lambda r: poly.intersects(Point(r["lng"], r["lat"])), axis=1
            )
        ]

    if target_df.empty:
        raise HTTPException(status_code=400, detail="候选数据为空")

    # Filtering can leave fewer candidates than the requested facility count.
    if req.budget < 50:
        raise HTTPException(422, "预算不足一个站点")
    budget = min(req.budget, 50 * len(target_df))
    all_results = []
    if "dynamic" in req.algorithms:
        all_results.append(
            run_optimization(
                target_df,
                budget,
                req.w_coverage,
                req.min_spacing,
                req.grid_limit,
                req.avg_time,
                req.max_dist,
            )
        )
    if "kmeans" in req.algorithms:
        all_results.append(run_kmeans_optimization(target_df, budget))
    if "pmedian" in req.algorithms:
        all_results.append(run_p_median_optimization(target_df, budget))
    if "mclp" in req.algorithms:
        all_results.append(
            run_mclp_optimization(target_df, budget, service_radius_km=req.max_dist)
        )
    if "kcenter" in req.algorithms:
        all_results.append(run_k_center_optimization(target_df, budget))
    if "sa" in req.algorithms:
        if int(budget / 50) == len(target_df):
            # The only feasible set is the full set. No unselected swap exists.
            all_results.append(target_df.assign(algorithm="Simulated Annealing"))
        else:
            all_results.append(run_sa_p_median(target_df, budget))

    if not all_results:
        return {"status": "success", "data": [], "count": 0}

    final_df = pd.concat(all_results, ignore_index=True)
    if "final_score" not in final_df.columns:
        final_df["final_score"] = 0.0
    else:
        final_df["final_score"] = final_df["final_score"].fillna(0.0)
    final_df = final_df.replace({np.nan: None})

    out = final_df[
        ["lat", "lng", "category", "algorithm", "final_score", "base_weight"]
    ].to_dict(orient="records")
    out = attach_poi_coverage(out, req.max_dist, demand)
    candidate_preview = build_candidate_preview(target_df)
    return {
        "status": "success",
        "count": len(out),
        "data": out,
        "candidate_preview": candidate_preview,
    }


@router.post("/api/save_scenario")
def save_scenario(req: SaveScenarioRequest):
    report_id = save_scenario_to_db(
        req.name,
        ",".join(req.algorithms),
        req.parameters,
        req.results,
    )
    if report_id is not None:
        return {"status": "success", "id": report_id, "message": "选址报告已保存"}
    raise HTTPException(status_code=500, detail="选址报告保存失败")


@router.get("/api/reports")
def get_reports():
    records = get_all_scenarios_from_db()
    return {
        "status": "success",
        "data": [
            {
                "id": record.id,
                "scenario_name": record.scenario_name,
                "algorithm_used": record.algorithm_used,
                "result_count": len(json.loads(record.results)),
                "created_at": record.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            }
            for record in records
        ],
    }


@router.get("/api/reports/{scenario_id}")
def get_report(scenario_id: int):
    record = get_scenario_from_db(scenario_id)
    if not record:
        raise HTTPException(status_code=404, detail="该历史报告不存在")
    return {
        "status": "success",
        "data": {
            "id": record.id,
            "scenario_name": record.scenario_name,
            "algorithm_used": record.algorithm_used,
            "parameters": json.loads(record.parameters),
            "results": json.loads(record.results),
            "created_at": record.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        },
    }


@router.get("/api/my_scenarios")
def get_my_scenarios(user_id: int):
    records = get_user_scenarios_from_db(user_id)
    return {
        "status": "success",
        "data": [
            {
                "id": r.id,
                "scenario_name": r.scenario_name,
                "algorithm_used": r.algorithm_used,
                "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            }
            for r in records
        ],
    }


@router.get("/api/heatmap")
def get_heatmap():
    demand = load_snapshot().demand
    sample = demand.sample(min(1500, len(demand)))
    return {"data": sample[["lat", "lng", "base_weight"]].values.tolist()}


# ==========================================
# 获取单条历史方案的详细参数与选址点位结果
# ==========================================
@router.get("/api/scenario_detail")
def get_scenario_detail(scenario_id: int):
    return get_report(scenario_id)
