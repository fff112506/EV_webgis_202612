import json

from sqlalchemy import text
from sqlalchemy.orm import Session


def population_sources(db: Session):
    if not db.execute(
        text("SELECT to_regclass('ev_analysis.population_sources')")
    ).scalar():
        return []
    return [
        dict(r)
        for r in db.execute(
            text("""
        SELECT id,filename,metadata,imported_at FROM ev_analysis.population_sources
        ORDER BY imported_at DESC,id
    """)
        ).mappings()
    ]


def raster_population(
    db: Session,
    cells,
    source_id: str | None,
    water_geometry: str | None = None,
    include_circles: bool = True,
):
    sources = population_sources(db)
    source = (
        next((s for s in sources if s["id"] == source_id), None)
        if source_id
        else (sources[0] if sources else None)
    )
    if source is None:
        raise ValueError("人口栅格尚未导入，或所选数据源不存在")
    rows = (
        db.execute(
            text("""
        WITH cells AS (
            SELECT i,j,x,y,ST_SetSRID(ST_GeomFromGeoJSON(geometry),4326) AS geom
            FROM jsonb_to_recordset(CAST(:cells AS jsonb)) AS c(i int,j int,x float8,y float8,geometry text)
        ), mask AS MATERIALIZED (
            SELECT CASE WHEN :water IS NULL THEN ST_GeomFromText('MULTIPOLYGON EMPTY',4326)
                ELSE ST_SetSRID(ST_GeomFromGeoJSON(:water),4326) END AS geom
        ), zones AS MATERIALIZED (
            SELECT i,j,'grid' AS kind,geom FROM cells
            UNION ALL
            SELECT i,j,'circle',ST_Difference(ST_Transform(
                ST_Buffer(ST_SetSRID(ST_MakePoint(x,y),32650),1000,24),4326),m.geom)
            FROM cells CROSS JOIN mask m WHERE :include_circles
        )
        SELECT z.i,z.j,z.kind,sum((s.stats).count) AS valid_pixels,
            sum((s.stats).sum) AS population
        FROM zones z LEFT JOIN ev_analysis.population_tiles t
          ON t.source_id=:source AND ST_Intersects(t.footprint,z.geom)
        LEFT JOIN LATERAL (
          SELECT ST_SummaryStats(ST_Clip(t.rast,1,z.geom,true),1,true) AS stats
          WHERE t.rast IS NOT NULL
        ) s ON true GROUP BY z.i,z.j,z.kind
    """),
            {
                "source": source["id"],
                "water": water_geometry,
                "include_circles": include_circles,
                "cells": json.dumps(
                    [{k: c[k] for k in ("i", "j", "x", "y", "geometry")} for c in cells]
                ),
            },
        )
        .mappings()
        .all()
    )
    values = {}
    for row in rows:
        count = int(row["valid_pixels"] or 0)
        values[(row["i"], row["j"], row["kind"])] = {
            "population": float(row["population"]) if count else None,
            "valid_pixels": count,
        }
    return source, values
