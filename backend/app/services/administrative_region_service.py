from sqlalchemy import text
from sqlalchemy.orm import Session


def get_administrative_regions(db: Session) -> list[dict]:
    """
    查询武汉市区级行政区列表。

    通过 fclass='admin_level6' 筛选区级行政区，
    不返回几何字段，避免接口数据过大。
    """

    sql = text(
        """
        SELECT
            smid AS id,
            code,
            name
        FROM public."cWH_administration"
        WHERE fclass = :fclass
        ORDER BY name;
        """
    )

    rows = (
        db.execute(
            sql,
            {
                "fclass": "admin_level6",
            },
        )
        .mappings()
        .all()
    )

    return [
        {
            "id": row["id"],
            "code": row["code"],
            "name": row["name"],
        }
        for row in rows
    ]
