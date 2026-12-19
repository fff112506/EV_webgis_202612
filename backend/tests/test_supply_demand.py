import unittest

from pydantic import ValidationError

from app.schemas.supply_demand import SupplyDemandRequest
from app.services.supply_demand_service import balance_status, classify_residential, select_stations


class SupplyDemandTests(unittest.TestCase):
    def test_zero_supply_is_not_automatically_high_priority(self):
        self.assertEqual(classify_residential(1, 0, 500, 20), (0, "low_insufficient", "low", 4))
        self.assertEqual(classify_residential(50, 0, 500, 20), (0, "high_no_supply", "high", 200))
        self.assertEqual(classify_residential(5, 4, 500, 20), (0.8, "high_insufficient", "high", 20))
        self.assertEqual(classify_residential(5, 5, 500, 20), (1, "high_sufficient", "high", 20))
        self.assertEqual(classify_residential(1, 2, 500, 20), (2, "low_sufficient", "low", 4))

    def test_zero_and_missing_population_do_not_become_shortages(self):
        self.assertEqual(classify_residential(0, 0, 500, 20), (None, "zero_demand", "zero", 0))
        self.assertEqual(classify_residential(None, 0, 500, 20), (None, "missing_demand", "missing", None))

    def test_need_threshold_is_scale_normalized_and_does_not_change_raw_ratio(self):
        self.assertEqual(classify_residential(5, 0, 500, 20)[1], classify_residential(20, 0, 1000, 20)[1])
        low = classify_residential(5, 2, 500, 100)
        high = classify_residential(5, 2, 500, 20)
        self.assertEqual(low[0], high[0])
        self.assertEqual(low[1], "low_insufficient")
        self.assertEqual(high[1], "high_insufficient")

    def test_missing_and_zero_demand_do_not_divide(self):
        self.assertEqual(balance_status(None, 100), (None, "missing_demand"))
        self.assertEqual(balance_status(0, 100), (None, "zero_demand"))
        self.assertEqual(balance_status(100, 0), (0, "no_supply"))
        self.assertEqual(balance_status(100, 99), (0.99, "insufficient"))
        self.assertEqual(balance_status(100, 100), (1, "sufficient"))

    def test_station_filter_excludes_special_use_and_duplicates(self):
        def row(name, kind="汽车服务;充电站;充电站", lng=114.3):
            return {
                "poi_name": name,
                "poi_type": kind,
                "lng_wgs84": lng,
                "lat_wgs84": 30.5,
            }

        data = [
            row("A站"),
            row("A 站", lng=114.300001),
            row("私人站"),
            row("专用站"),
            row("换电站"),
            row("B站", "汽车销售"),
            row("C站", lng=None),
        ]
        self.assertEqual(len(select_stations(data)), 1)

    def test_parameters_reject_nonfinite_and_unsupported_values(self):
        for overrides in [
            {"grid_size": 300},
            {"ev_per_person": float("nan")},
            {"persons_per_footprint_m2": 0},
            {"district_id": -1},
            {"capacity_scenario": "unknown"},
            {"high_demand_threshold_per_km2": 0},
            {"high_demand_threshold_per_km2": float("inf")},
        ]:
            with self.assertRaises(ValidationError):
                SupplyDemandRequest(**{"district_id": 95, **overrides})
