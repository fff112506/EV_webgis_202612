"""Opt-in spatial regression checks against the user's existing water data."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.database import SessionLocal
from app.schemas.supply_demand import SupplyDemandRequest
from app.services import supply_demand_service as service
from app.services.water_service import get_water_mask
from sqlalchemy import text


@unittest.skipUnless(
    os.environ.get("RUN_SPATIAL_DB_TESTS") == "1", "requires spatial DB"
)
class WaterAnalysisTests(unittest.TestCase):
    def test_large_district_water_masks_finish_with_analysis_timeout(self):
        # These districts previously timed out because the region buffer was
        # recomputed for every water feature instead of materialized once.
        for district in (106, 117):
            with self.subTest(district=district), SessionLocal() as db:
                db.execute(text("SET LOCAL statement_timeout = '30000'"))
                mask = get_water_mask(db, district)
                self.assertGreater(mask["source_features"], 0)
                self.assertTrue(mask["wkb"])

    def test_river_cells_do_not_enter_land_evaluation(self):
        with tempfile.TemporaryDirectory() as folder, SessionLocal() as db:
            with patch.object(service, "RESULT_DIR", Path(folder)):
                result = service.analyze(db, SupplyDemandRequest(district_id=95, demand_model="resident_legacy"))
            stats = result["statistics"]
            cells = result["geojson"]["features"]
            wet = [
                c["properties"] for c in cells if c["properties"]["status"] == "water"
            ]
            self.assertGreater(len(wet), 0)
            self.assertEqual(len(wet), stats["excluded_water_grid_count"])
            self.assertEqual(
                sum(stats["counts"].values()), stats["evaluated_grid_count"]
            )
            self.assertEqual(stats["grid_count"], len(cells))
            self.assertAlmostEqual(
                sum(stats["area_m2"].values()), stats["land_area_m2"], places=5
            )
            self.assertAlmostEqual(
                stats["land_area_m2"] + stats["water_area_m2"],
                stats["total_area_m2"],
                places=5,
            )
            for p in wet:
                self.assertEqual(p["area_m2"], 0)
                for key in ("demand", "supply", "ratio", "grid_population"):
                    self.assertIsNone(p[key])
            self.assertGreater(stats["mixed_grid_count"], 0)
            self.assertGreaterEqual(stats["priority_population"], 0)
            self.assertEqual(stats["priority_grid_count"], sum(c["properties"].get("is_priority", False) for c in cells))
            for feature in cells:
                p = feature["properties"]
                if p["status"] == "water":
                    continue
                # The grid itself supplies residents; no surrounding demand circle.
                self.assertEqual(p["estimated_population"], p["grid_population"])
                if p["grid_population"] is not None:
                    self.assertAlmostEqual(p["demand"], p["grid_population"] * 0.05 * 0.2 * 5/7)
                if p["status"] == "low_insufficient":
                    self.assertFalse(p["is_priority"])
            self.assertLess(stats["population_in_grids"], 700000)
            self.assertTrue(
                any(
                    c["properties"]["grid_population"]
                    for c in cells
                    if c["properties"]["status"] != "water"
                    and c["properties"]["water_area_m2"] > 1
                )
            )

            # Independent geometry check: displayed land must not cover river water.
            mask = get_water_mask(db, 95)
            max_overlap = db.execute(
                text("""
                SELECT max(ST_Area(ST_Intersection(
                    ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(f->'geometry'),4326),32650),
                    ST_GeomFromWKB(:mask,32650))))
                FROM jsonb_array_elements(CAST(:features AS jsonb)) f
                WHERE f->'properties'->>'status'<>'water'
            """),
                {"mask": mask["wkb"], "features": json.dumps(cells)},
            ).scalar()
            # GeoJSON coordinates are rounded on export, so allow a sub-pixel edge sliver.
            self.assertLess(float(max_overlap or 0), 2)

    def test_polygon_subtraction_preserves_land_islands(self):
        with SessionLocal() as db:
            row = (
                db.execute(
                    text("""WITH shapes AS (
                SELECT ST_MakeEnvelope(0,0,10,10,32650) AS cell,
                ST_GeomFromText('POLYGON((0 0,10 0,10 10,0 10,0 0),(4 4,4 6,6 6,6 4,4 4))',32650) AS water
            ), land AS (SELECT cell,water,ST_Difference(cell,water) AS geom FROM shapes)
            SELECT ST_Area(geom) AS area,ST_Covers(geom,ST_PointOnSurface(geom)) AS land_center,
                ST_Covers(water,ST_PointOnSurface(geom)) AS water_center FROM land""")
                )
                .mappings()
                .one()
            )
            self.assertEqual(row["area"], 4)
            self.assertTrue(row["land_center"])
            self.assertFalse(row["water_center"])
