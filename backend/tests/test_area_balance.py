import json
import os
import unittest
from uuid import uuid4

from sqlalchemy import text

from app.core.database import SessionLocal
from app.services.area_balance import _aggregate


def cell(db, grid_id, bounds, demand, supply, status, priority=False):
    x1, y1, x2, y2 = bounds
    geom = db.execute(text("""
        SELECT ST_AsGeoJSON(ST_Transform(ST_MakeEnvelope(:x1,:y1,:x2,:y2,32650),4326),12)
    """), {"x1": x1, "y1": y1, "x2": x2, "y2": y2}).scalar_one()
    return {"type": "Feature", "geometry": json.loads(geom),
            "properties": {"id": grid_id, "area_m2": (x2 - x1) * (y2 - y1), "demand": demand, "supply": supply,
                           "status": status, "service_status": status, "is_priority": priority,
                           "unmet_demand": None if supply is None else demand - supply}}


@unittest.skipUnless(os.environ.get("EV_TEST_POSTGIS"), "requires the migrated PostGIS test database")
class AreaBalanceTests(unittest.TestCase):
    def test_area_weights_ratios_boundary_stations_and_grid_versions(self):
        version = uuid4().hex
        with SessionLocal() as db:
            # Fixtures are deliberately rolled back when the session closes.
            db.execute(text("""
                INSERT INTO sd_area_versions(version,city_area_m2,covered_area_m2)
                VALUES (:version,2000000,2000000)
            """), {"version": version})
            db.execute(text("""
                INSERT INTO sd_areas(version,area_id,name,geom) VALUES
                     (:version,1,'A',ST_Multi(ST_MakeEnvelope(250000,3380000,250500,3382000,32650))),
                     (:version,2,'B',ST_Multi(ST_MakeEnvelope(250500,3380000,251000,3382000,32650)))
            """), {"version": version})
            point = json.loads(db.execute(text("""
                SELECT ST_AsGeoJSON(ST_Transform(ST_SetSRID(ST_MakePoint(250200,3380200),32650),4326),12)
            """)).scalar_one())
            first = cell(db, "1_1", (250000,3380000,251000,3381000), 100, 40, "insufficient", True)
            second = cell(db, "1_2", (250000,3381000,250500,3382000), 20, None, "missing_network")
            result = {"parameters": {"district_id": 0, "grid_size": 1000},
                      "geojson": {"features": [first, second]},
                      "stations": {"features": [{"geometry": point, "properties": {"id": 1}}]}}
            got = _aggregate(db, result, version)
            a, b = sorted(got["areas"], key=lambda row: row["id"])
            self.assertAlmostEqual(a["demand"], 70, places=5)
            self.assertAlmostEqual(a["ratio"], .4, places=5)
            self.assertAlmostEqual(a["evaluation_coverage"], .5, places=5)
            self.assertAlmostEqual(a["capacity_gap"], 30, places=5)
            self.assertAlmostEqual(a["pending_network_demand"], 20, places=5)
            self.assertAlmostEqual(a["unmet_demand"] + b["unmet_demand"], 60, places=5)
            self.assertEqual([a["station_count"], b["station_count"]], [1, 0])
            result["parameters"]["grid_size"] = 500
            result["geojson"]["features"] = [cell(db, "1_1", (250000,3380000,250500,3380500), 25, 0, "no_supply")]
            finer = _aggregate(db, result, version)
            self.assertNotEqual(finer["grid_version"], got["grid_version"])
            self.assertAlmostEqual(finer["areas"][0]["coverage_blind_gap"], 25, places=5)
            self.assertAlmostEqual(finer["areas"][1]["unmet_demand"], 0, places=5)
