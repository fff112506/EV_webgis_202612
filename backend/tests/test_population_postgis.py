"""Opt-in checks: RUN_SPATIAL_DB_TESTS=1; uses SELECT only on the configured DB."""

import hashlib
import os
import unittest

import numpy as np
from app.core.database import engine
from rasterio.io import MemoryFile
from sqlalchemy import text


@unittest.skipUnless(
    os.environ.get("RUN_SPATIAL_DB_TESTS") == "1", "requires spatial DB"
)
class PopulationPostGISTests(unittest.TestCase):
    def test_import_preserves_original_and_pixel_totals(self):
        with engine.connect() as db:
            row = (
                db.execute(
                    text("""SELECT id,metadata,original_geotiff
                FROM ev_analysis.population_sources ORDER BY imported_at DESC LIMIT 1""")
                )
                .mappings()
                .one()
            )
            raw = bytes(row["original_geotiff"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row["id"])
            with MemoryFile(raw) as mem, mem.open() as src:
                values = src.read(1, masked=True).compressed()
                expected_sum = float(values.sum(dtype=np.float64))
                expected_count = len(values)
            stats = (
                db.execute(
                    text("""SELECT sum((s).count) AS n,sum((s).sum) AS pop
                FROM (SELECT ST_SummaryStats(rast,1,true) AS s
                      FROM ev_analysis.population_tiles WHERE source_id=:id) x"""),
                    {"id": row["id"]},
                )
                .mappings()
                .one()
            )
            self.assertEqual(int(stats["n"]), expected_count)
            self.assertAlmostEqual(float(stats["pop"]), expected_sum, places=5)
            self.assertEqual(row["metadata"]["units"], "people per pixel")

    def test_valid_zero_is_distinct_from_nodata(self):
        with engine.connect() as db:
            row = (
                db.execute(
                    text("""WITH r AS (
                SELECT ST_SetValues(ST_AddBand(
                    ST_MakeEmptyRaster(3,1,0,1,1,-1,0,0,4326),'32BF'::text,-99999,-99999),
                    1,1,1,ARRAY[[0,10,-99999]]::double precision[][]) AS rast)
                SELECT
                    (ST_SummaryStats(ST_Clip(rast,1,ST_MakeEnvelope(0,0,1,1,4326),true),1,true)).count AS zero_count,
                    (ST_SummaryStats(ST_Clip(rast,1,ST_MakeEnvelope(0,0,1,1,4326),true),1,true)).sum AS zero_sum,
                    (ST_SummaryStats(ST_Clip(rast,1,ST_MakeEnvelope(1,0,2,1,4326),true),1,true)).sum AS population,
                    (ST_SummaryStats(ST_Clip(rast,1,ST_MakeEnvelope(2,0,3,1,4326),true),1,true)).count AS missing_count
                FROM r""")
                )
                .mappings()
                .one()
            )
            self.assertEqual(row["zero_count"], 1)
            self.assertEqual(row["zero_sum"], 0)
            self.assertEqual(row["population"], 10)
            self.assertEqual(row["missing_count"], 0)
