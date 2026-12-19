"""Read-only, process-local POI snapshot for the portal siting workflow."""
import re
from dataclasses import dataclass
from math import isfinite
from threading import Lock
from time import monotonic
from unicodedata import normalize

import numpy as np
import pandas as pd
from fastapi import HTTPException
from scipy.spatial import cKDTree
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.services.charging_station_service import read_station_coordinates
from app.services.demand_service import read_demand_pois

# Relative attraction only, not calibrated orders, energy or service capacity.
WEIGHTS = {
    "transport": 9, "residential": 8, "office": 7, "commercial": 6,
    "education": 5, "healthcare": 5, "public_service": 5, "sports": 5, "other": 3,
}
RULES = {
    "transport": r"交通枢纽|火车站|高铁站|地铁站|公交枢纽|汽车站|长途汽车|机场|客运站|铁路车站",
    "residential": r"住宅区|住宅小区|居民区|公寓|居住区",
    "office": r"写字楼|办公楼|商务楼|产业园|科技园|工业园|办公园|公司企业|办公",
    "commercial": r"购物|商场|商厦|商店|超市|超级市场|商业|步行街|百货|餐饮",
    "education": r"教育|大学|学校|学院|中学|小学|幼儿园",
    "healthcare": r"医院|医疗|卫生院|诊所",
    "public_service": r"政府|机关|公共服务|公共设施|图书馆|会展|展览馆|社区服务|博物馆",
    "sports": r"体育|运动场|休闲|健身|球馆|公园",
}
MIXED = {
    "commercial": r"购物中心|商业综合体|商场|百货大楼|大型超市|超级市场",
    "office": r"写字楼|办公楼|商务楼|产业园|科技园|工业园|办公园",
    "public_facility": r"体育馆|体育场|体育中心|运动场|医院|图书馆|会展中心|公共文化中心|博物馆",
}
LOCATION = ["lat", "lng"]


def clean(value):
    return re.sub(r"\s+", "", normalize("NFKC", str(value or "")))


def classify(poi_type, keyword, name):
    """Return (demand category, candidate class, is charger). Safety vetoes span all tags."""
    paths = [path.split(";") for path in poi_type.split("|") if path]
    leaves = "|".join(path[-1] for path in paths)
    identity = poi_type + "|" + name
    if not poi_type and not name and re.search(r"停车|充电|出入口", keyword):
        return None, None, False
    if re.search(r"充电站|充电桩|充换电|充电设施|充电服务|换电站", identity):
        return None, None, True
    if re.search(r"出入口|入口|出口|进出口|进出通道", identity):
        return None, None, False
    if re.search(r"停车|车位|车库", identity):
        public = re.search(r"公共停车场|公共停车楼|社会停车场|公共停车库|P\+R停车场", identity, re.I)
        private = re.search(r"专用|私人|私有|内部|路边|路侧|占道|非公共|不对外|非机动车", identity)
        return None, "parking" if public and not private else None, False

    category = "other"
    # Prefer specific leaves across all hierarchies over generic parent labels.
    for source in (leaves, poi_type, name, keyword):
        for key, pattern in RULES.items():
            if re.search(pattern, source):
                category = key
                break
        if category != "other":
            break
    candidate = next((key for key, pattern in MIXED.items() if re.search(pattern, poi_type or name)), None)
    return category, candidate, False


def coordinates(row):
    try:
        lat, lng = float(row["latitude"]), float(row["longitude"])
    except (ValueError, TypeError):
        return None
    # Same broad Wuhan envelope as community_spatial; reject swapped axes and zero sentinels.
    if isfinite(lat) and isfinite(lng) and 29 <= lat <= 32 and 113 <= lng <= 116:
        return lat, lng
    return None


def xyz(points):
    """WGS84 lat/lng to spherical Cartesian metres for short proximity queries."""
    lat, lng = np.radians(np.asarray(points, dtype=float)).T
    return 6371008.8 * np.column_stack((
        np.cos(lat) * np.cos(lng), np.cos(lat) * np.sin(lng), np.sin(lat)
    ))


@dataclass
class Snapshot:
    demand: pd.DataFrame
    candidates: pd.DataFrame
    stations: cKDTree
    tolerance: float
    demand_tree: cKDTree

    def exclude_existing(self, frame):
        if frame.empty:
            return frame
        distance, _ = self.stations.query(xyz(frame[LOCATION]))
        return frame.loc[distance > self.tolerance].drop_duplicates(LOCATION)


def demand_frame(rows, occupied):
    """Shared POI filters. Charger coordinates found in POI tags extend occupied."""
    records = []
    for row in rows:
        point = coordinates(row)
        if point is None:
            continue
        kind, keyword, name = (clean(row[key]) for key in ("poi_type", "keyword", "poi_name"))
        category, candidate, charger = classify(kind, keyword, name)
        if charger:
            occupied.add(point)
        if category or candidate:
            records.append(dict(id=row["id"], poi_name=row["poi_name"], district=row["district"],
                                keyword=keyword, poi_type=kind, lat=point[0], lng=point[1],
                                category=category, candidate=candidate, normalized_name=name))
    if not records:
        raise HTTPException(503, "charging_demand 无有效需求数据，请检查坐标与分类")
    frame = pd.DataFrame(records)
    # A co-located charger is not a demand POI. Nearby shops still contribute demand.
    demand = frame.loc[frame.category.notna() & ~frame[LOCATION].apply(tuple, axis=1).isin(occupied)]
    demand = demand.drop_duplicates([*LOCATION, "normalized_name"]).copy()
    if demand.empty:
        raise HTTPException(503, "过滤后无有效需求 POI，请检查数据")
    demand["base_weight"] = demand.category.map(WEIGHTS).astype(float)
    return demand, frame


def prepare(rows, stations, tolerance):
    occupied = {point for row in stations if (point := coordinates(row)) is not None}
    if not occupied:
        raise HTTPException(503, "现有充电站缺少有效坐标，无法核验重复建设")
    demand, frame = demand_frame(rows, occupied)
    candidates = frame.loc[frame.candidate.notna()].copy()
    candidates["category"] = candidates.candidate
    return Snapshot(demand, candidates, cKDTree(xyz(list(occupied))), tolerance, cKDTree(demand[LOCATION]))


_lock = Lock()
_snapshot = None
_expires = 0.0


def load_snapshot():
    global _snapshot, _expires
    with _lock:
        if _snapshot is not None and monotonic() < _expires:
            return _snapshot
        settings = get_settings()
        try:
            with SessionLocal() as db:
                db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                rows = read_demand_pois(db)
                stations = read_station_coordinates(db)
        except SQLAlchemyError as exc:
            raise HTTPException(503, "无法读取需求 POI 或现有充电站，请检查 PostgreSQL 连接及只读权限") from exc
        _snapshot = prepare(rows, stations, settings.legacy_station_tolerance_m)
        _expires = monotonic() + settings.legacy_poi_cache_seconds
        return _snapshot


def build_poi_candidates(snapshot, profile):
    frame = snapshot.candidates
    parking = snapshot.exclude_existing(frame.loc[frame.category == "parking"])
    candidates = parking
    if profile in ("mixed", "all"):
        refs = snapshot.exclude_existing(frame.loc[frame.category != "parking"])
        if not parking.empty and not refs.empty:
            distance, _ = cKDTree(xyz(parking[LOCATION])).query(xyz(refs[LOCATION]))
            refs = refs.loc[distance > get_settings().legacy_parking_priority_m]
        candidates = pd.concat([parking, refs])
    if candidates.empty:
        raise HTTPException(422, "当前 POI 数据中没有符合条件的候选点")
    demand = snapshot.demand
    nearby = snapshot.demand_tree.query_ball_point(candidates[LOCATION], r=0.005)
    weights = demand.base_weight.to_numpy()
    return candidates.assign(base_weight=[
        np.log1p(weights[indices].sum()) * 5.0 if indices else 1.0 for indices in nearby
    ])
