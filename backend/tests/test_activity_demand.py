import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.schemas.supply_demand import ActivityShares, SupplyDemandRequest
from app.services.activity_demand import (
    PRESETS,
    activity_demand,
    allocate,
    prepare_destinations,
)
from app.services.supply_demand_service import classify_residential
from pydantic import ValidationError
from shapely.geometry import box


class ActivityDemandTests(unittest.TestCase):
    def test_missing_target_stays_unknown_while_zero_population_receives_visitors(self):
        cells = [
            dict(
                i=i,
                j=0,
                x=i * 1000,
                y=0,
                land_wkb=box(i * 1000 - 100, -100, i * 1000 + 100, 100).wkb,
            )
            for i in range(3)
        ]
        rows = [
            dict(id=i, poi_name=str(i), poi_type="商务住宅;写字楼", x=i * 1000, y=0)
            for i in [1, 2]
        ]
        db = MagicMock()
        db.execute.return_value.mappings.return_value.all.return_value = rows
        request = SupplyDemandRequest(
            district_id=95,
            activity_shares=ActivityShares(
                residential=0, work=1, leisure=0, services=0
            ),
        )
        details, model = activity_demand(db, 95, cells, [100, None, 0], request)
        self.assertIsNone(details[(1, 0)]["demand"])
        self.assertGreater(details[(1, 0)]["allocated_known_demand"], 0)
        self.assertFalse(details[(1, 0)]["demand_complete"])
        self.assertGreater(details[(2, 0)]["demand"], 0)
        self.assertTrue(details[(2, 0)]["demand_complete"])
        self.assertAlmostEqual(
            sum(p["allocated_known_demand"] for p in details.values()), 1
        )
        self.assertAlmostEqual(
            model["allocated_to_missing_population_grids"],
            details[(1, 0)]["allocated_known_demand"],
        )

    def test_destinations_compete_for_same_origin_budget(self):
        origins = [dict(x=0, y=0, budget=100), dict(x=2000, y=0, budget=0)]
        destinations = [
            dict(x=500, y=0, category="work", cell=0, attraction=1),
            dict(x=1000, y=0, category="work", cell=1, attraction=1),
        ]
        parts, fallback = allocate(
            origins,
            destinations,
            dict(residential=0.4, work=0.6, leisure=0, services=0),
            5000,
            2,
        )
        self.assertAlmostEqual(sum(sum(p.values()) for p in parts), 100)
        self.assertAlmostEqual(parts[0]["work"], 48)
        self.assertAlmostEqual(parts[1]["work"], 12)
        self.assertEqual(sum(fallback), 0)

    def test_no_destination_retains_budget_and_zero_stays_zero(self):
        parts, fallback = allocate(
            [dict(x=0, y=0, budget=10), dict(x=10, y=0, budget=0)],
            [],
            PRESETS["weekday"],
            5000,
            2,
        )
        self.assertAlmostEqual(parts[0]["residential"], 10)
        self.assertAlmostEqual(fallback[0], 6)
        self.assertEqual(sum(parts[1].values()), 0)

    def test_missing_origin_can_receive_known_inflow_without_creating_budget(self):
        parts, _ = allocate(
            [dict(x=0, y=0, budget=100), dict(x=300, y=0, budget=None)],
            [dict(x=300, y=0, category="work", cell=1, attraction=1)],
            dict(residential=0, work=1, leisure=0, services=0),
            5000,
            2,
        )
        self.assertEqual(parts[1]["work"], 100)
        self.assertEqual(sum(sum(p.values()) for p in parts), 100)

    def test_radius_prevents_unbounded_remote_allocation(self):
        parts, fallback = allocate(
            [dict(x=0, y=0, budget=10)],
            [dict(x=6000, y=0, category="work", cell=0, attraction=1)],
            dict(residential=0, work=1, leisure=0, services=0),
            5000,
            2,
        )
        self.assertEqual(fallback, [10])
        self.assertEqual(parts[0]["work"], 0)

    def test_parking_and_mall_children_do_not_multiply_attraction(self):
        cells = [dict(land_wkb=box(0, 0, 1000, 1000).wkb)]
        rows = [
            dict(poi_name="商场", poi_type="购物服务;商场", x=300, y=300),
            dict(poi_name="店铺", poi_type="购物服务;商店", x=310, y=310),
            dict(poi_name="停车场", poi_type="交通设施服务;停车场", x=320, y=320),
            dict(poi_name="商场", poi_type="购物服务;商场", x=300, y=300),
            dict(poi_name="河上办公", poi_type="商务住宅;写字楼", x=2000, y=2000),
        ]
        destinations, excluded = prepare_destinations(rows, cells)
        self.assertEqual(len(destinations), 1)
        self.assertEqual(excluded["parking"], 1)
        self.assertEqual(excluded["duplicate"], 1)
        self.assertEqual(excluded["outside_land"], 1)
        self.assertEqual(excluded["near_mall_child_proxy"], 1)

    def test_boundary_point_has_unique_grid_owner_and_zero_attraction_distance_is_safe(
        self,
    ):
        cells = [
            dict(land_wkb=box(0, 0, 100, 100).wkb),
            dict(land_wkb=box(100, 0, 200, 100).wkb),
        ]
        ds, _ = prepare_destinations(
            [dict(poi_name="办公", poi_type="写字楼", x=100, y=50)], cells
        )
        self.assertEqual(len(ds), 1)
        self.assertEqual(ds[0]["cell"], 0)
        parts, _ = allocate(
            [dict(x=100, y=50, budget=10), dict(x=150, y=50, budget=0)],
            ds,
            dict(residential=0, work=1, leisure=0, services=0),
            5000,
            2,
        )
        self.assertEqual(parts[0]["work"], 10)

    def test_scenario_and_parameters_are_validated(self):
        for shares in [
            dict(residential=0.8, work=0.4, leisure=0, services=0),
            dict(residential=-0.1),
            dict(work=float("nan")),
        ]:
            with self.assertRaises(ValidationError):
                ActivityShares(**shares)
        for args in [
            dict(activity_radius_m=0),
            dict(activity_distance_beta=float("inf")),
            dict(activity_scenario="unknown"),
        ]:
            with self.assertRaises(ValidationError):
                SupplyDemandRequest(district_id=95, **args)
        for preset in PRESETS.values():
            self.assertAlmostEqual(sum(preset.values()), 1)

    def test_sparse_demand_does_not_become_priority_when_unserved(self):
        self.assertEqual(classify_residential(0.2, 0, 500, 20)[1], "low_insufficient")
        self.assertEqual(classify_residential(100, 0, 500, 20)[1], "high_no_supply")
        self.assertEqual(classify_residential(None, 0, 500, 20)[1], "missing_demand")
        self.assertEqual(classify_residential(0, 0, 500, 20)[1], "zero_demand")


@unittest.skipUnless(
    os.environ.get("RUN_SPATIAL_DB_TESTS") == "1", "requires spatial DB"
)
class ActivityDatabaseTests(unittest.TestCase):
    def test_real_population_and_poi_budget_conservation(self):
        from app.core.database import SessionLocal
        from app.services import supply_demand_service as service

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(service, "RESULT_DIR", Path(folder)),
            SessionLocal() as db,
        ):
            result = service.analyze(db, SupplyDemandRequest(district_id=95))
            model = result["activity_model"]
            self.assertGreater(model["destination_proxy_count"], 0)
            self.assertAlmostEqual(
                model["origin_public_demand"], model["allocated_known_demand"], places=7
            )
            parts = [
                f["properties"]
                for f in result["geojson"]["features"]
                if f["properties"]["status"] != "water"
            ]
            self.assertAlmostEqual(
                sum(p["allocated_known_demand"] for p in parts),
                model["selected_district_allocated_known_demand"],
                places=7,
            )
            self.assertGreater(
                model["origin_public_demand"],
                model["selected_district_allocated_known_demand"],
            )
            for p in parts:
                if p["grid_population"] is None:
                    self.assertIsNone(p["demand"])
                    self.assertEqual(p["status"], "missing_demand")
                else:
                    self.assertAlmostEqual(
                        p["demand"],
                        sum(p["demand_" + k] for k in PRESETS["weekday"]),
                        places=8,
                    )
            self.assertEqual(result["parameters"]["activity_shares"], model["shares"])
            # Internal share scales the single source budget, including all components.
            other = service.analyze(
                db,
                SupplyDemandRequest(
                    district_id=95,
                    internal_charging_share=0.4,
                    activity_scenario="weekend",
                ),
            )
            self.assertAlmostEqual(
                other["activity_model"]["origin_public_demand"],
                model["origin_public_demand"] * 0.6,
                places=7,
            )
            for task in (result, other):
                stations = [f["properties"] for f in task["stations"]["features"]]
                self.assertTrue(all(s["allocated_sessions"] <= s["capacity"] + 1e-7 for s in stations))
                self.assertGreater(task["network"]["assigned_outside_district"], 0)
                self.assertAlmostEqual(
                    sum(p["properties"]["supply"] or 0 for p in task["geojson"]["features"])
                    + task["network"]["assigned_outside_district"],
                    task["network"]["assigned_sessions"],
                    places=6,
                )
