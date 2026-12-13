"""Offline service areas: real directed routing, stubbed PostGIS boundary."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException
from pydantic import ValidationError
from shapely import from_wkb
from shapely.geometry import LineString, mapping

from app.schemas.siting import SitingSchemeAnalysisRequest
from app.services import siting_service as service
from app.services.coverage_network import build_network


class ServiceAreaTests(unittest.TestCase):
    def setUp(self):
        self.site = SimpleNamespace(site_id=7, name="A", longitude=114.3, latitude=30.5)
        self.db = Mock()

    def test_buffer_kilometers_read_only(self):
        polygon = mapping(LineString([(0, 0), (1, 0)]).buffer(1))
        self.db.execute.return_value.scalar_one.return_value = json.dumps(polygon)
        result = service._build_scheme_service_area_geojson(
            self.db, [self.site], "buffer", 1.5, "kilometer"
        )
        self.assertEqual(result["type"], "FeatureCollection")
        self.assertEqual(result["features"][0]["properties"]["site_id"], 7)
        self.db.execute.assert_called_once()
        sql, params = self.db.execute.call_args.args
        self.assertTrue(str(sql).strip().startswith("SELECT ST_AsGeoJSON(ST_Buffer"))
        self.assertIn("::geography", str(sql))
        self.assertEqual(params["radius"], 1500)
        self.db.commit.assert_not_called()

    def route(self, mode, threshold, unit, centers):
        road = LineString([(0, 0), (1000, 0)])
        network = build_network([{"geometry": road.wkb, "oneway": "F", "maxspeed": 30}])
        sites = [SimpleNamespace(site_id=i, name=str(i), longitude=114, latitude=30)
                 for i in range(len(centers))]
        settings = SimpleNamespace(coverage_snap_tolerance_m=30,
                                   coverage_connector_speed_kmh=5,
                                   coverage_road_buffer_m=5)
        areas = []
        points = iter(centers)

        def execute(sql, params):
            result = Mock()
            if "geometry" in params:
                self.assertIn("ST_GeomFromWKB(:geometry, 4547), 4326", str(sql))
                area = from_wkb(params["geometry"])
                areas.append(area)
                result.scalar_one.return_value = json.dumps(mapping(area))
            else:
                self.assertIn("ST_Transform", str(sql))
                x, y = next(points)
                result.mappings.return_value.one.return_value = {"x": x, "y": y}
            return result

        self.db.execute.side_effect = execute
        with patch.object(service, "get_network", return_value=network), \
             patch.object(service, "get_settings", return_value=settings):
            result = service._build_scheme_service_area_geojson(
                self.db, sites, mode, threshold, unit
            )
        self.assertEqual(len(result["features"]), len(sites))
        self.assertNotIn("coverage-origin", network.graph)
        return areas

    def test_distance_upstream_and_independent_sites(self):
        areas = self.route("network_distance", 0.2, "kilometer", [(800, 0), (400, 0)])
        self.assertEqual(areas[0].bounds, (595, -5, 805, 5))
        self.assertEqual(areas[1].bounds, (195, -5, 405, 5))

    def test_time_in_minutes(self):
        area, = self.route("network_time", 1, "minute", [(800, 0)])
        self.assertEqual(area.bounds, (295, -5, 805, 5))

    def test_unsnapped_site_never_falls_back_to_circle(self):
        with self.assertRaises(HTTPException) as raised:
            self.route("network_distance", 200, "meter", [(800, 60)])
        self.assertEqual(raised.exception.status_code, 422)
        self.assertIn("吸附", raised.exception.detail)
        self.db.execute.assert_called_once()

    def test_units_and_unknown_modes(self):
        self.assertEqual(SitingSchemeAnalysisRequest().analysis_type, "buffer")
        self.assertEqual(SitingSchemeAnalysisRequest(
            analysis_type="network_time", distance_value=10
        ).distance_unit, "minute")
        for mode, unit in [("other", "meter"), ("network_distance", "minute"),
                           ("network_time", "kilometer")]:
            with self.assertRaises(ValidationError):
                SitingSchemeAnalysisRequest(analysis_type=mode, distance_unit=unit)
