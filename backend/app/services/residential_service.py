"""Residential context; descriptive attributes never add residents to the raster."""

import json

from shapely import STRtree, from_wkb
from shapely.ops import unary_union
from sqlalchemy import text


def summarize_communities(rows):
    result = {"community_count": len(rows)}
    for field, flag in (
        ("household_count", "extreme_household_count"),
        ("parking_count", "high_parking_count"),
    ):
        valid = [
            r[field]
            for r in rows
            if r[field] is not None
            and flag not in (r["quality_flags"] or [])
            and r[field] >= 0
        ]
        result[field + "_known"] = sum(valid) if valid else None
        result[field + "_coverage"] = len(valid) / len(rows) if rows else None
    result["flagged_community_count"] = sum(bool(r["quality_flags"]) for r in rows)
    result["point_only_count"] = sum(r["spatial_type"] == "point_only" for r in rows)
    years = [r["built_year"] for r in rows if r["built_year"] is not None]
    result["built_year_range"] = [min(years), max(years)] if years else None
    return result


def residential_context(db, district_id, cells):
    available = db.execute(
        text(
            "SELECT to_regclass('public.residential_land') IS NOT NULL "
            "AND to_regclass('public.residential_community') IS NOT NULL"
        )
    ).scalar()
    if not available:
        return {}, {"available": False}, {"type": "FeatureCollection", "features": []}
    rows = [
        dict(r)
        for r in db.execute(
            text("""
        WITH region AS MATERIALIZED (SELECT geom FROM public.wh_district WHERE id=:id)
        SELECT c.id,c.name,c.household_count,c.parking_count,c.parking_type,c.built_year,
               c.quality_flags,c.spatial_type,c.match_confidence,
               ST_AsGeoJSON(c.geom) AS geometry,
               ST_AsBinary(ST_Transform(c.geom,32650)) AS wkb
        FROM public.residential_community c, region r
        WHERE (c.geom IS NOT NULL AND ST_Covers(r.geom,c.geom))
           OR (c.geom IS NULL AND c.district_id=:id)
        ORDER BY c.id
    """),
            {"id": district_id},
        ).mappings()
    ]
    lands = (
        db.execute(
            text("""
        WITH region AS MATERIALIZED (SELECT geom FROM public.wh_district WHERE id=:id)
        SELECT l.fid,l.name,ST_AsBinary(ST_Transform(ST_MakeValid(l.geom),32650)) AS wkb,
               ST_AsGeoJSON(ST_Intersection(ST_MakeValid(l.geom),r.geom)) AS geometry
        FROM public.residential_land l,region r WHERE ST_Intersects(l.geom,r.geom)
    """),
            {"id": district_id},
        )
        .mappings()
        .all()
    )
    shapes = [from_wkb(bytes(c["land_wkb"])) for c in cells]
    tree = STRtree(shapes)
    grouped = [[] for _ in cells]
    features = []
    assigned = 0
    for row in rows:
        if row["wkb"] is None:
            continue
        point = from_wkb(bytes(row["wkb"]))
        hits = sorted(int(i) for i in tree.query(point) if shapes[int(i)].covers(point))
        grid_id = None
        if hits:
            i = hits[0]  # A point on a grid edge belongs to exactly one cell.
            grouped[i].append(row)
            grid_id = f"{cells[i]['i']}_{cells[i]['j']}"
            assigned += 1
        props = {k: v for k, v in row.items() if k not in ("geometry", "wkb")}
        features.append(
            {
                "type": "Feature",
                "geometry": json.loads(row["geometry"]),
                "properties": {**props, "kind": "community", "grid_id": grid_id},
            }
        )
    land_union = unary_union([from_wkb(bytes(r["wkb"])) for r in lands])
    summaries = {}
    for i, cell in enumerate(cells):
        area = shapes[i].intersection(land_union).area
        summaries[(cell["i"], cell["j"])] = {
            **summarize_communities(grouped[i]),
            "residential_land_m2": area,
            "residential_land_coverage": min(1.0, area / cell["area_m2"]),
            "community_ids": [r["id"] for r in grouped[i]],
        }
    features.extend(
        {
            "type": "Feature",
            "geometry": json.loads(r["geometry"]),
            "properties": {
                "id": r["fid"],
                "name": r["name"],
                "kind": "residential_land",
            },
        }
        for r in lands
    )
    metadata = {
        "available": True,
        **summarize_communities(rows),
        "assigned_community_count": assigned,
        "unassigned_community_count": len(rows) - assigned,
        "land_count": len(lands),
        "sources": ["public.residential_land", "public.residential_community"],
    }
    return summaries, metadata, {"type": "FeatureCollection", "features": features}
