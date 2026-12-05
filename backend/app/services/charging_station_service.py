from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session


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
