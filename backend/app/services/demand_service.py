from typing import Any, Dict, List

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.demand import DemandHotspotRequest


DEMAND_TABLE = "charging_demand"
DEFAULT_SEARCH_RADIUS_METER = 1000.0

# Normalized initial weights for the client heatmap. Parking demand is the
# strongest signal; other categories represent activity or trip attraction.
KEYWORD_WEIGHTS: Dict[str, float] = {
    "停车场": 1.00,
    "停车楼": 1.00,
    "P+R停车场": 0.98,
    "地铁站": 0.92,
    "高铁站": 0.95,
    "机场": 0.92,
    "汽车站": 0.86,
    "公交枢纽": 0.82,
    "写字楼": 0.78,
    "商务楼": 0.78,
    "办公园区": 0.74,
    "产业园": 0.76,
    "科技园": 0.76,
    "购物中心": 0.74,
    "商业综合体": 0.74,
    "商场": 0.70,
    "商业设施": 0.66,
    "步行街": 0.68,
    "超市": 0.62,
    "医院": 0.65,
    "体育馆": 0.60,
    "大学": 0.58,
    "学校": 0.54,
    "会展中心": 0.70,
    "政府机关": 0.42,
}


async def analyze_demand_hotspot(
    db: Session,
    request: DemandHotspotRequest,
) -> Dict[str, Any]:
    points = _get_demand_points(db)
    search_radius = request.search_radius or DEFAULT_SEARCH_RADIUS_METER

    return {
        "points": _build_feature_collection(points),
        "statistics": _build_statistics(points),
        "parameters": {
            "search_radius": search_radius,
            "weight_field": "keyword",
            "weight_status": "initial_rule_based",
        },
    }


def read_demand_pois(db: Session):
    sql = text(
        f'''
        SELECT
            id,
            keyword,
            poi_name,
            poi_type,
            district,
            lng_wgs84 AS longitude,
            lat_wgs84 AS latitude
        FROM public."{DEMAND_TABLE}"
        WHERE lng_wgs84 IS NOT NULL
          AND lat_wgs84 IS NOT NULL
          AND lng_wgs84 BETWEEN -180 AND 180
          AND lat_wgs84 BETWEEN -90 AND 90
        ORDER BY id
        '''
    )

    return db.execute(sql).mappings().all()


def _get_demand_points(db: Session) -> List[Dict[str, Any]]:
    rows = read_demand_pois(db)
    return [
        {
            **dict(row),
            "demand_weight": _keyword_weight(row.get("keyword")),
        }
        for row in rows
    ]


def _keyword_weight(keyword: Any) -> float:
    value = str(keyword or "").strip()
    return float(KEYWORD_WEIGHTS.get(value, 0.50))


def _build_feature_collection(points: List[Dict[str, Any]]) -> Dict[str, Any]:
    features = []

    for point in points:
        weight = float(point["demand_weight"])
        features.append(
            {
                "type": "Feature",
                "id": int(point["id"]),
                "geometry": {
                    "type": "Point",
                    "coordinates": [
                        float(point["longitude"]),
                        float(point["latitude"]),
                    ],
                },
                "properties": {
                    "id": int(point["id"]),
                    "keyword": point.get("keyword"),
                    "poi_type": point.get("poi_type"),
                    "district": point.get("district"),
                    "demand_weight": weight,
                    "heatmap_weight": weight,
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _build_statistics(points: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not points:
        return {
            "count": 0,
            "weighted_total": 0,
            "max_weight": 0,
            "avg_weight": 0,
        }

    weights = [float(point["demand_weight"]) for point in points]
    return {
        "count": len(points),
        "weighted_total": round(sum(weights), 4),
        "max_weight": max(weights),
        "avg_weight": round(sum(weights) / len(weights), 4),
    }