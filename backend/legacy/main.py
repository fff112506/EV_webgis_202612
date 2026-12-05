import json
import os
from pathlib import Path
from typing import Optional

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


class OptimizeRequest(BaseModel):
    budget: float
    w_coverage: float
    min_spacing: float
    grid_limit: float
    avg_time: float
    max_dist: float
    selected_polygon: Optional[list] = None  # 允许为 null 防止422错误
    mode: str = "poi"
    manual_points: list = []
    uploaded_points: list = []
    algorithms: list = ["dynamic"]


class SaveScenarioRequest(BaseModel):
    name: str
    algorithms: list
    parameters: dict
    results: list


# ==========================================
# 数据加载与预处理逻辑
# ==========================================
def load_and_fix_data():
    file_path = os.environ.get(
        "LEGACY_POI_CSV",
        str(Path(__file__).resolve().parents[1] / "data" / "export.csv"),
    )
    if not os.path.exists(file_path):
        print(f"数据文件不存在: {file_path}")
        return None
    try:
        df = pd.read_csv(file_path, encoding_errors="ignore")
        df = df.dropna(subset=["latitude", "longitude"])
        df = df.rename(columns={"latitude": "lat", "longitude": "lng"})
        df["lat"] = df["lat"].astype(float)
        df["lng"] = df["lng"].astype(float)

        weights_map = {
            "residential": 8,
            "commercial": 6,
            "office": 7,
            "transport": 9,
            "education": 5,
            "healthcare": 5,
            "fuel": 10,
            "parking": 10,
            "other": 3,
        }

        def classify_poi(row):
            a = str(row.get("amenity", "")).lower().strip()
            if a in ["parking", "parking_entrance"]:
                return "parking"
            if a in ["fuel", "charging_station"]:
                return "fuel"
            if a in ["bus_station", "taxi"]:
                return "transport"
            if a in ["hospital", "clinic"]:
                return "healthcare"
            if a in ["school", "university"]:
                return "education"
            if a in ["restaurant", "cafe", "bank"]:
                return "commercial"
            if "residential" in str(row.to_dict()).lower():
                return "residential"
            return "other"

        df["category"] = df.apply(classify_poi, axis=1)
        df["base_weight"] = df["category"].map(weights_map).fillna(3.0).astype(float)
        return df
    except Exception as e:
        print(f"加载POI异常: {e}")
        return None


df_global = load_and_fix_data()


def build_candidate_preview(target_df: pd.DataFrame, limit: int = 500) -> list[dict]:
    """Return a deterministic, lightweight sample for background map context."""
    columns = ["lat", "lng", "category", "base_weight"]
    preview = target_df[columns].dropna(subset=["lat", "lng"]).copy()
    if len(preview) > limit:
        preview = preview.sample(n=limit, random_state=42)
    return preview.to_dict(orient="records")


def attach_poi_coverage(results: list[dict], service_radius_km: float) -> list[dict]:
    """Attach real POI category counts within each recommended site's radius."""
    radius = max(0.1, min(float(service_radius_km), 20.0))
    poi_lat = df_global["lat"].to_numpy(dtype=float)
    poi_lng = df_global["lng"].to_numpy(dtype=float)
    poi_categories = df_global["category"].astype(str).to_numpy()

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


@router.post("/api/optimize")
def optimize(req: OptimizeRequest):
    if df_global is None:
        raise HTTPException(status_code=500, detail="数据集加载异常")

    real_pois = df_global[["lat", "lng", "base_weight"]].values

    if req.mode == "poi":
        target_df = df_global.copy()
    elif req.mode == "grid":
        if req.selected_polygon:
            poly = Polygon([(p[1], p[0]) for p in req.selected_polygon[0]])
        else:
            min_lng, max_lng = df_global["lng"].min(), df_global["lng"].max()
            min_lat, max_lat = df_global["lat"].min(), df_global["lat"].max()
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

        grid_points = []
        for lng in lngs:
            for lat in lats:
                if poly.contains(Point(lng, lat)):
                    # 🚨 空间对数衰减求和平滑，压低畸变数据
                    dists = np.sqrt(
                        (real_pois[:, 0] - lat) ** 2 + (real_pois[:, 1] - lng) ** 2
                    )
                    raw_sum = np.sum(real_pois[dists < 0.005][:, 2])
                    smooth_weight = np.log1p(raw_sum) * 5.0 if raw_sum > 0 else 1.0
                    grid_points.append(
                        {
                            "lat": lat,
                            "lng": lng,
                            "category": "grid_virtual",
                            "base_weight": float(smooth_weight),
                        }
                    )
        if not grid_points:
            raise HTTPException(
                status_code=400, detail="武汉市范围内无法生成网格候选点"
            )
        target_df = pd.DataFrame(grid_points)

    elif req.mode == "manual":
        if not req.manual_points:
            raise HTTPException(status_code=400, detail="请先打点")
        manual_data = []
        for pt in req.manual_points:
            lat, lng = pt[0], pt[1]
            dists = np.sqrt((real_pois[:, 0] - lat) ** 2 + (real_pois[:, 1] - lng) ** 2)
            raw_sum = np.sum(real_pois[dists < 0.005][:, 2])
            smooth_weight = (np.log1p(raw_sum) * 5.0 + 10.0) if raw_sum > 0 else 5.0
            manual_data.append(
                {
                    "lat": lat,
                    "lng": lng,
                    "category": "manual_selection",
                    "base_weight": float(smooth_weight),
                }
            )
        target_df = pd.DataFrame(manual_data)

    elif req.mode == "upload":
        if not req.uploaded_points:
            raise HTTPException(status_code=400, detail="缺少解析点")
        upload_data = []
        for pt in req.uploaded_points:
            # === 新增的兼容逻辑 ===
            if isinstance(pt, dict):
                # 如果前端传来的是带有表头的字典，尝试匹配中文或英文表头
                lat = float(pt.get("纬度") or pt.get("latitude") or pt.get("lat", 0))
                lng = float(pt.get("经度") or pt.get("longitude") or pt.get("lng", 0))
            else:
                # 如果前端传的是纯数组格式 [[30, 114.3], ...]
                lat, lng = float(pt[0]), float(pt[1])
            # =====================

            dists = np.sqrt((real_pois[:, 0] - lat) ** 2 + (real_pois[:, 1] - lng) ** 2)
            raw_sum = np.sum(real_pois[dists < 0.005][:, 2])
            smooth_weight = np.log1p(raw_sum) * 5.0 if raw_sum > 0 else 3.0
            upload_data.append(
                {
                    "lat": lat,
                    "lng": lng,
                    "category": "uploaded_point",
                    "base_weight": float(smooth_weight),
                }
            )
        target_df = pd.DataFrame(upload_data)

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

    all_results = []
    if "dynamic" in req.algorithms:
        all_results.append(
            run_optimization(
                target_df,
                req.budget,
                req.w_coverage,
                req.min_spacing,
                req.grid_limit,
                req.avg_time,
                req.max_dist,
            )
        )
    if "kmeans" in req.algorithms:
        all_results.append(run_kmeans_optimization(target_df, req.budget))
    if "pmedian" in req.algorithms:
        all_results.append(run_p_median_optimization(target_df, req.budget))
    if "mclp" in req.algorithms:
        all_results.append(
            run_mclp_optimization(target_df, req.budget, service_radius_km=req.max_dist)
        )
    if "kcenter" in req.algorithms:
        all_results.append(run_k_center_optimization(target_df, req.budget))
    if "sa" in req.algorithms:
        all_results.append(run_sa_p_median(target_df, req.budget))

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
    out = attach_poi_coverage(out, req.max_dist)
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
    if df_global is None:
        return {"data": []}
    sample = df_global.sample(min(1500, len(df_global)))
    return {"data": sample[["lat", "lng", "base_weight"]].values.tolist()}


# ==========================================
# 获取单条历史方案的详细参数与选址点位结果
# ==========================================
@router.get("/api/scenario_detail")
def get_scenario_detail(scenario_id: int):
    return get_report(scenario_id)
