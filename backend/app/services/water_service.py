"""Permanent open-water mask; wetlands are not automatically treated as water."""

import hashlib

from sqlalchemy import text
from sqlalchemy.orm import Session


def get_water_mask(db: Session, district_id: int):
    # Keep buffering and the water union outside per-feature loops. Inlining
    # these CTEs makes larger districts exceed the analysis query timeout.
    row = (
        db.execute(
            text("""
        WITH region AS MATERIALIZED (
            SELECT ST_Buffer(ST_Transform(ST_MakeValid(geom),32650),1100) AS geom
            FROM public.wh_district WHERE id=:district
        ), water AS (
            SELECT ST_CollectionExtract(ST_Intersection(
                ST_Transform(ST_MakeValid(w.geom),32650),r.geom),3) AS geom
            FROM public."WHwater" w,region r
            WHERE w.fclass IN ('water','riverbank','reservoir')
              AND ST_Intersects(w.geom,ST_Transform(r.geom,4326))
        ), merged AS MATERIALIZED (
            SELECT count(*) AS source_features,COALESCE(
                ST_UnaryUnion(ST_Collect(geom)),
                ST_GeomFromText('MULTIPOLYGON EMPTY',32650)) AS geom FROM water
        )
        SELECT source_features,ST_AsBinary(geom) AS wkb,
            ST_AsGeoJSON(ST_Transform(geom,4326),12) AS geometry FROM merged
    """),
            {"district": district_id},
        )
        .mappings()
        .one()
    )
    binary = bytes(row["wkb"])
    return {
        "wkb": binary,
        "geometry": row["geometry"],
        "source_features": row["source_features"],
        "sha256": hashlib.sha256(binary).hexdigest(),
    }
