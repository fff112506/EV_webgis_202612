"""Import a people-per-pixel GeoTIFF into dedicated PostGIS raster tables.

Run from the repository root with .venv/Scripts/python.exe scripts/import_population_raster.py PATH.
Existing business tables are never changed. File SHA256 makes imports idempotent.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio._env import set_proj_data_search_path
from rasterio.io import MemoryFile
from rasterio.windows import Window
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.database import engine


def import_raster(path: Path):
    # Isolate rasterio from the PostgreSQL install's older PROJ database.
    set_proj_data_search_path(str(Path(rasterio.__file__).parent / "proj_data"))
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    with rasterio.open(path) as src:
        crs_definition = src.crs.to_dict() if src.crs else {}
        if src.count != 1 or not (
            crs_definition.get("proj") == "longlat"
            and crs_definition.get("datum") == "WGS84"
        ):
            raise ValueError("Expected a single-band WGS84 GeoTIFF")
        if src.units[0] != "people per pixel":
            raise ValueError(
                "Population units must be explicitly verified as people per pixel"
            )
        values = src.read(1, masked=True)
        valid = values.compressed()
        if not np.all(np.isfinite(valid)) or np.any(valid < 0):
            raise ValueError("Valid population pixels must be finite and nonnegative")
        expected_count = int(valid.size)
        expected_sum = float(valid.sum(dtype=np.float64))
        meta = {
            "filename": path.name,
            "tags": src.tags(),
            "band_tags": src.tags(1),
            "crs": "EPSG:4326",
            "units": src.units[0],
            "nodata": src.nodata,
            "width": src.width,
            "height": src.height,
            "transform": list(src.transform),
            "valid_pixels": expected_count,
            "population_sum": expected_sum,
            "year": 2024 if "2024" in src.tags().get("SOURCE", "") else None,
            "aggregation": "Native pixel-center inclusion; no resampling",
        }
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis_raster"))
            conn.execute(text("CREATE SCHEMA IF NOT EXISTS ev_analysis"))
            conn.execute(
                text("""CREATE TABLE IF NOT EXISTS ev_analysis.population_sources (
                id text PRIMARY KEY, filename text NOT NULL, metadata jsonb NOT NULL,
                original_geotiff bytea NOT NULL, imported_at timestamptz NOT NULL DEFAULT now()
            )""")
            )
            conn.execute(
                text("""CREATE TABLE IF NOT EXISTS ev_analysis.population_tiles (
                source_id text NOT NULL REFERENCES ev_analysis.population_sources(id),
                tile_id integer NOT NULL, rast raster NOT NULL,
                footprint geometry(Polygon,4326) NOT NULL,
                PRIMARY KEY(source_id,tile_id)
            )""")
            )
            conn.execute(
                text("""CREATE INDEX IF NOT EXISTS population_tiles_footprint_gix
                ON ev_analysis.population_tiles USING gist(footprint)""")
            )
            if conn.execute(
                text("SELECT 1 FROM ev_analysis.population_sources WHERE id=:id"),
                {"id": digest},
            ).scalar():
                return {
                    "source_id": digest,
                    "status": "already_imported",
                    "metadata": meta,
                }
            conn.execute(text("SET LOCAL postgis.gdal_enabled_drivers = 'GTiff'"))
            conn.execute(
                text("""INSERT INTO ev_analysis.population_sources
                (id,filename,metadata,original_geotiff) VALUES (:id,:name,CAST(:meta AS jsonb),:raw)"""),
                {"id": digest, "name": path.name, "meta": json.dumps(meta), "raw": raw},
            )
            tile_id = 0
            for row in range(0, src.height, 128):
                for col in range(0, src.width, 128):
                    window = Window(
                        col, row, min(128, src.width - col), min(128, src.height - row)
                    )
                    data = src.read(1, window=window, masked=True)
                    if data.count() == 0:
                        continue
                    with MemoryFile() as mem:
                        with mem.open(
                            driver="GTiff",
                            width=int(window.width),
                            height=int(window.height),
                            count=1,
                            dtype=src.dtypes[0],
                            crs=src.crs,
                            nodata=src.nodata,
                            transform=src.window_transform(window),
                            compress="deflate",
                        ) as dst:
                            dst.write(data.filled(src.nodata), 1)
                        binary = mem.read()
                    conn.execute(
                        text("""INSERT INTO ev_analysis.population_tiles(source_id,tile_id,rast,footprint)
                        SELECT :id,:tile,r,ST_ConvexHull(r) FROM
                        (SELECT ST_FromGDALRaster(:data,4326) AS r) x"""),
                        {"id": digest, "tile": tile_id, "data": binary},
                    )
                    tile_id += 1
            actual = (
                conn.execute(
                    text("""SELECT sum((stats).count) AS pixels,sum((stats).sum) AS population
                FROM (SELECT ST_SummaryStats(rast,1,true) AS stats
                      FROM ev_analysis.population_tiles WHERE source_id=:id) x"""),
                    {"id": digest},
                )
                .mappings()
                .one()
            )
            if int(actual["pixels"]) != expected_count or not np.isclose(
                float(actual["population"]), expected_sum, rtol=1e-10
            ):
                raise ValueError(
                    "Imported raster count/sum differs from source; transaction rolled back"
                )
            return {
                "source_id": digest,
                "status": "imported",
                "tiles": tile_id,
                "metadata": meta,
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    print(json.dumps(import_raster(parser.parse_args().path), ensure_ascii=True))
