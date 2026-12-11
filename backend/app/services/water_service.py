"""Permanent open-water mask; wetlands are not automatically treated as water."""

import hashlib
from threading import Lock

from shapely import from_wkb, intersection, to_wkb, union_all
from sqlalchemy import text
from sqlalchemy.orm import Session

_city_mask_lock = Lock()
_city_mask_cache = None


def city_water_mask(db: Session, region):
    global _city_mask_cache
    boundary = to_wkb(region)
    rows = db.execute(text("""
        WITH scope AS MATERIALIZED (
            SELECT ST_Transform(ST_GeomFromWKB(:boundary,32650),4326) AS geom
        )
        SELECT ST_AsBinary(ST_Transform(ST_MakeValid(w.geom),32650))
        FROM public."WHwater" w, scope
        WHERE w.fclass IN ('water','riverbank','reservoir') AND ST_Intersects(w.geom,scope.geom)
    """), {"boundary": boundary}).scalars().all()
    geometries = [bytes(row) for row in rows]
    digest = hashlib.sha256(boundary)
    for fingerprint in sorted(hashlib.sha256(geometry).digest() for geometry in geometries):
        digest.update(fingerprint)
    key = digest.digest()
    with _city_mask_lock:
        if _city_mask_cache is None or _city_mask_cache[0] != key:
            shape = intersection(union_all(from_wkb(geometries), grid_size=.001),
                                 region, grid_size=.001)
            _city_mask_cache = (key, to_wkb(shape))
        binary = _city_mask_cache[1]
    return {"wkb": binary, "source_features": len(rows), "sha256": hashlib.sha256(binary).hexdigest()}


def get_water_mask(db: Session, district_id: int, buffer_m: int = 1100):
    # Keep buffering and the water union outside per-feature loops. Inlining
    # these CTEs makes larger districts exceed the analysis query timeout.
    row = (
        db.execute(
            text("""
        WITH region AS MATERIALIZED (
            SELECT ST_Buffer(ST_Transform(ST_MakeValid(geom),32650),:buffer) AS geom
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
            {"district": district_id, "buffer": buffer_m},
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
