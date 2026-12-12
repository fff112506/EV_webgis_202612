from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.supply_demand_service import select_stations


def get_map_stations(db: Session) -> list[dict]:
    rows = db.execute(text("""
        SELECT p.id, p.poi_name, p.poi_type, p.lng_wgs84, p.lat_wgs84, district.name AS district
        FROM public.charging_poi p
        JOIN LATERAL (
            SELECT d.name FROM public.wh_district d
            WHERE ST_Intersects(d.geom, p.geom)
            ORDER BY d.id LIMIT 1
        ) AS district ON true
        WHERE p.poi_type LIKE '%充电站%'
        ORDER BY p.id
    """)).mappings()
    return [
        {
            "name": row["poi_name"] or "未命名充电站",
            "coordinates": [row["lng_wgs84"], row["lat_wgs84"]],
            "district": row["district"],
        }
        for row in select_stations(rows)
    ]


def get_charging_stations(
    db: Session,
    district: Optional[str] = None,
) -> list[dict]:
    """
    查询充电站列表。

    支持按所属行政区筛选。
    """

    sql = """
        SELECT
            smid AS id,
            "poi名称" AS name,
            "poi类型" AS poi_type,
            "所属区" AS district,
            "地址" AS address,
            lng_wgs84 AS longitude,
            lat_wgs84 AS latitude
        FROM public."cWH_POI_EV"
        WHERE lng_wgs84 IS NOT NULL
          AND lat_wgs84 IS NOT NULL
    """

    params: dict = {}

    if district:
        sql += """
          AND "所属区" = :district
        """
        params["district"] = district

    sql += """
        ORDER BY "所属区", "poi名称";
    """

    rows = (
        db.execute(
            text(sql),
            params,
        )
        .mappings()
        .all()
    )

    return [
        {
            "id": row["id"],
            "name": row["name"],
            "poi_type": row["poi_type"],
            "district": row["district"],
            "address": row["address"],
            "longitude": row["longitude"],
            "latitude": row["latitude"],
        }
        for row in rows
    ]
