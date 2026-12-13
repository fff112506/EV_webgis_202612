"""Synthetic POIs only. Never open a PostgreSQL connection."""
import math
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from legacy import demand


def poi(i, kind, lng, name=None, keyword=None, lat=30.55):
    return dict(id=i, poi_type=kind, keyword=keyword, poi_name=name, district="测试区",
                longitude=lng, latitude=lat)


STATIONS = [{"longitude": 114.35, "latitude": 30.55}]
ROWS = [
    poi(1, "交通设施服务;停车场;公共停车场", 114.30),
    poi(2, "交通设施服务;停车场;公共停车场", 114.32),
    poi(3, "商务住宅;楼宇;商务写字楼", 114.3005, "甲", "停车楼"),
    poi(4, "医疗保健服务;综合医院", 114.303),
    poi(5, "购物服务;超级市场;超市", 114.31, lat=30.57),
    poi(6, "交通设施服务;停车场;公共停车场", 114.35001),
    poi(7, "购物服务;商场|汽车服务;充电站", 114.34, keyword="高铁站"),
    poi(8, "交通设施服务;停车场;公共停车场", 114.34),
    poi(9, "停车场;公共停车场", 114.30),
    poi(10, "交通设施服务;停车场;公共停车场", 114.36, "车场北入口"),
    poi(11, "商务住宅;楼宇;商务写字楼", 114.3005, "甲", "商务楼"),
]
REQUEST = dict(budget=50, w_coverage=100, min_spacing=100, grid_limit=500,
               avg_time=30, max_dist=0.5, mode="poi", poi_profile="parking")


class DemandTests(unittest.TestCase):
    def test_keywords_do_not_override_hierarchies(self):
        for label, category, weight in [
            ("地铁站", "transport", 9), ("住宅区", "residential", 8),
            ("公司企业;产业园", "office", 7), ("购物服务;超级市场;超市", "commercial", 6),
            ("科教文化服务;学校;大学", "education", 5), ("综合医院", "healthcare", 5),
            ("政府机关", "public_service", 5), ("体育休闲;体育馆", "sports", 5),
            ("", "other", 3),
        ]:
            with self.subTest(label=label):
                actual = demand.classify(label, "高铁站" if label else "", "")[0]
                self.assertEqual(actual, category)
                self.assertEqual(demand.WEIGHTS[actual], weight)
        self.assertEqual(demand.classify("", "医院", "甲大学")[0], "education")
        self.assertEqual(demand.classify("", "医院", "")[:2], ("healthcare", None))
        self.assertEqual(demand.classify("", "P+R停车场", "")[:2], (None, None))
        self.assertEqual(demand.classify("购物服务;楼宇;商务写字楼", "停车场", "")[0], "office")

    def test_parking_and_chargers_never_contribute(self):
        for kind in ["路边停车场", "停车场;专用停车场", "停车场出入口", "停车场",
                     "公共停车场|停车场;路边停车位", "高铁站|充电站"]:
            self.assertEqual(demand.classify(kind, "停车场", "")[:2], (None, None))

    def test_invalid_duplicates_and_candidate_priority(self):
        rows = ROWS + [poi(20, None, x) for x in [None, "bad", 0, math.inf, math.nan, 30]]
        snapshot = demand.prepare(rows, STATIONS, 10)
        self.assertEqual(snapshot.demand.id.tolist(), [3, 4, 5])
        self.assertEqual(snapshot.demand.base_weight.tolist(), [7, 5, 6])
        self.assertEqual(snapshot.demand.iloc[0].district, "测试区")
        parking = demand.build_poi_candidates(snapshot, "parking")
        mixed = demand.build_poi_candidates(snapshot, "mixed")
        self.assertEqual(parking.id.tolist(), [1, 2])
        self.assertEqual(mixed.id.tolist(), [1, 2, 4, 5])
        self.assertAlmostEqual(parking.base_weight.iloc[0], 5 * math.log1p(12))
        self.assertEqual(parking.base_weight.iloc[1], 1)
        self.assertEqual(demand.build_poi_candidates(snapshot, "all").id.tolist(), mixed.id.tolist())

    def test_missing_inputs_fail_closed(self):
        for rows, stations in [([], STATIONS), (ROWS, []), ([ROWS[0]], STATIONS)]:
            with self.assertRaises(HTTPException) as raised:
                demand.prepare(rows, stations, 10)
            self.assertEqual(raised.exception.status_code, 503)


class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
            os.environ, LEGACY_DATABASE_PATH=os.path.join(folder, "test.db")
        ), patch.object(demand, "SessionLocal") as session, patch("pandas.read_csv") as csv:
            from app.main import app
            cls.client = TestClient(app)
            session.assert_not_called()
            csv.assert_not_called()

    def setUp(self):
        self.enterContext(patch.object(demand, "_snapshot", None))
        self.enterContext(patch.object(demand, "_expires", 0))
        self.session = self.enterContext(patch.object(demand, "SessionLocal"))
        self.db = self.session.return_value.__enter__.return_value

        def execute(sql):
            result = MagicMock()
            statement = str(sql).strip()
            if statement.startswith("SET TRANSACTION"):
                self.assertIn("READ ONLY", statement)
            elif statement.startswith("SELECT"):
                self.assertNotIn("poi_id", statement)
                self.assertNotIn("distance_m", statement)
                if "charging_demand" in statement:
                    self.assertIn("lng_wgs84 AS longitude", statement)
                    result.mappings.return_value.all.return_value = ROWS
                else:
                    self.assertIn("public.charging_station", statement)
                    result.mappings.return_value.all.return_value = STATIONS
            else:
                self.fail(statement)
            return result

        self.db.execute.side_effect = execute

    def test_snapshot_and_multi_algorithm_api(self):
        preview = self.client.get("/api/poi-candidates/preview?profile=mixed").json()
        self.assertEqual(preview["total"], 4)
        self.assertEqual(len(self.client.get("/api/heatmap").json()["data"]), 3)
        algorithms = ["dynamic", "kmeans", "pmedian", "mclp", "kcenter", "sa"]
        response = self.client.post("/api/optimize", json=dict(REQUEST, algorithms=algorithms))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["count"], 6)
        self.assertEqual(len({r["algorithm"] for r in body["data"]}), 6)
        self.assertEqual(len(body["candidate_preview"]), 2)
        first = next(r for r in body["data"] if r["lng"] == 114.3)
        self.assertEqual(first["coverage_poi"], {"office": 1, "healthcare": 1})
        self.assertEqual(first["coverage_poi_total"], 2)
        self.assertEqual(first["coverage_poi_weight"], 12)
        self.assertEqual(first["service_radius_km"], 0.5)
        self.session.assert_called_once()
        self.assertEqual(self.db.execute.call_count, 3)
        self.db.commit.assert_not_called()

    def test_grid_manual_upload_and_full_selection(self):
        for extra in [dict(mode="grid"),
                      dict(mode="manual", manual_points=[[30.55, 114.35], [30.55, 114.30]]),
                      dict(mode="upload", uploaded_points=[{"经度": 114.3, "纬度": 30.55}]),
                      dict(mode="poi", budget=500)]:
            response = self.client.post("/api/optimize", json={**REQUEST, **extra, "algorithms": ["sa"]})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()["count"])
            self.assertNotIn(114.35, [p["lng"] for p in response.json()["candidate_preview"]])

    def test_snapshot_refresh_never_serves_expired_data_on_failure(self):
        self.assertEqual(self.client.get("/api/heatmap").status_code, 200)
        with patch.object(demand, "_expires", 0):
            self.session.side_effect = OperationalError("offline", {}, Exception())
            self.assertEqual(self.client.get("/api/heatmap").status_code, 503)

    def test_local_report_roundtrip_and_import_contract(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool
        from legacy import database
        from app.schemas.siting import LegacySchemeImportRequest

        local = create_engine("sqlite://", poolclass=StaticPool,
                              connect_args={"check_same_thread": False})
        self.addCleanup(local.dispose)
        database.Base.metadata.create_all(local)
        results = self.client.post("/api/optimize", json=REQUEST).json()["data"]
        with patch.object(database, "SessionLocal", sessionmaker(bind=local)):
            report = dict(name="test", algorithms=["dynamic"], parameters=REQUEST, results=results)
            saved = self.client.post("/api/save_scenario", json=report).json()
            restored = self.client.get(f"/api/reports/{saved['id']}").json()["data"]
            self.assertEqual(restored["results"], results)
            request = LegacySchemeImportRequest(report_id=saved["id"], report_name="test",
                                                parameters=REQUEST, results=results)
            self.assertEqual(request.results[0].lng, results[0]["lng"])

    def test_unavailable_db_is_retryable_and_does_not_leak(self):
        self.session.side_effect = OperationalError("test", {}, Exception("sensitive-value"))
        for path in ["/api/poi-candidates/preview", "/api/heatmap"]:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("sensitive-value", response.text)
        self.assertEqual(self.client.post("/api/optimize", json=REQUEST).status_code, 503)
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.session.side_effect = None
        self.assertEqual(self.client.get("/api/poi-candidates/preview").status_code, 200)
