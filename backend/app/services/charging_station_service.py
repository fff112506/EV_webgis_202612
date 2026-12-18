from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.supply_demand_service import select_stations


def facility_rows(db):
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
    return select_stations(rows)


def get_map_stations(db: Session) -> list[dict]:
    return [
        {
            "name": row["poi_name"] or "未命名充电站",
            "coordinates": [row["lng_wgs84"], row["lat_wgs84"]],
            "district": row["district"],
        }
        for row in facility_rows(db)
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
            p.id,
            p.poi_name AS name,
            p.poi_type,
            d.name AS district,
            p.address,
            ST_X(p.geom) AS longitude,
            ST_Y(p.geom) AS latitude
        FROM public.charging_poi p
        LEFT JOIN public.wh_district d ON d.id = p.district_id
        WHERE p.geom IS NOT NULL AND NOT ST_IsEmpty(p.geom)
    """

    params: dict = {}

    if district:
        sql += """
          AND EXISTS (
              SELECT 1 FROM public.wh_district area
              WHERE area.name = :district AND ST_Covers(area.geom, p.geom)
          )
        """
        params["district"] = district

    sql += """
        ORDER BY d.name, p.poi_name, p.id;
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


def read_station_coordinates(db: Session):
    """Use the daily order map's WGS84 fields, including stations without orders."""
    return db.execute(text("""
        SELECT wgs84_lng AS longitude, wgs84_lat AS latitude
        FROM public.charging_station
        WHERE wgs84_lng IS NOT NULL AND wgs84_lat IS NOT NULL
    """)).mappings().all()
