"""Grid clipping with a spatial index over individual water polygons."""

import json
from math import floor

from shapely import (
    STRtree,
    box,
    difference,
    get_parts,
    intersection,
    normalize,
    prepare,
    to_wkb,
    union_all,
)
from shapely.geometry import MultiPolygon
from sqlalchemy import text


def polygons(geometry):
    if geometry.geom_type == "Polygon":
        return [] if geometry.is_empty else [geometry]
    return [
        polygon
        for part in get_parts(geometry)
        if part.geom_type in {"Polygon", "MultiPolygon"}
        for polygon in polygons(part)
    ]


def analysis_cells(db, region, water, size, buffer_m, outside_offset):
    water_parts = polygons(water)
    water_tree = STRtree(water_parts)
    zones = [(True, region, size)]
    if buffer_m:
        zones.append(
            (False, difference(region.buffer(buffer_m), region), max(size, 250))
        )
    cells = []
    for visible, zone, scale in zones:
        prepare(zone)
        xmin, ymin, xmax, ymax = zone.bounds
        for i in range(floor(xmin / scale), floor(xmax / scale) + 1):
            for j in range(floor(ymin / scale), floor(ymax / scale) + 1):
                grid = box(i * scale, j * scale, (i + 1) * scale, (j + 1) * scale)
                if not zone.intersects(grid):
                    continue
                clipped = (
                    grid
                    if zone.covers(grid)
                    else intersection(grid, zone, grid_size=0.001)
                )
                if clipped.area <= 0:
                    continue
                pieces = water_tree.query(grid)
                wet = union_all(
                    [
                        intersection(clipped, water_parts[k], grid_size=0.001)
                        for k in pieces
                        if clipped.intersects(water_parts[k])
                    ],
                    grid_size=0.001,
                )
                wet = MultiPolygon(polygons(wet))
                land = MultiPolygon(polygons(difference(clipped, wet, grid_size=0.001)))
                location = normalize(land).representative_point() if land.area else None
                cells.append(
                    {
                        "visible": visible,
                        "i": i if visible else i + outside_offset,
                        "j": j,
                        "total_area_m2": float(clipped.area),
                        "area_m2": float(land.area),
                        "water_area_m2": max(0.0, float(clipped.area - land.area)),
                        "land_wkb": to_wkb(land),
                        "x": location.x if location is not None else None,
                        "y": location.y if location is not None else None,
                        "display_wkb": to_wkb(
                            land if land.area else MultiPolygon(polygons(clipped)),
                            hex=True,
                        ),
                        "water_wkb": to_wkb(wet, hex=True)
                        if visible and not wet.is_empty
                        else None,
                    }
                )
    for start in range(0, len(cells), 1000):
        batch = cells[start : start + 1000]
        rows = db.execute(
            text("""
            SELECT ST_AsGeoJSON(ST_Transform(ST_GeomFromWKB(decode(item->>'display', 'hex'),32650),4326),12) AS geometry,
                ST_AsGeoJSON(ST_Transform(ST_GeomFromWKB(decode(item->>'water', 'hex'),32650),4326),12) AS water_geometry
            FROM jsonb_array_elements(CAST(:geometries AS jsonb)) WITH ORDINALITY AS g(item, ordinal)
            ORDER BY ordinal
        """),
            {
                "geometries": json.dumps(
                    [
                        {"display": c.pop("display_wkb"), "water": c.pop("water_wkb")}
                        for c in batch
                    ]
                )
            },
        ).mappings()
        for cell, row in zip(batch, rows, strict=True):
            cell.update(row)
    return cells
