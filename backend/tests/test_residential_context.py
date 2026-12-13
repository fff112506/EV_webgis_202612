import json
import unittest
from unittest.mock import MagicMock

from pydantic import ValidationError
from shapely.geometry import Point, box, mapping

from app.schemas.supply_demand import SupplyDemandRequest
from app.services.residential_service import residential_context, summarize_communities


class ResidentialContextTests(unittest.TestCase):
    def test_unknown_attributes_are_not_zero_and_flags_exclude_extremes(self):
        rows = [dict(household_count=None, parking_count=None, quality_flags=[],
                     spatial_type="point_only", built_year=None),
                dict(household_count=999999, parking_count=0,
                     quality_flags=["extreme_household_count"],
                     spatial_type="point_polygon", built_year=2000)]
        s = summarize_communities(rows)
        self.assertIsNone(s["household_count_known"])
        self.assertEqual(s["household_count_coverage"], 0)
        self.assertEqual(s["parking_count_known"], 0)
        self.assertEqual(s["parking_count_coverage"], .5)
        self.assertIsNone(summarize_communities([])["parking_count_coverage"])

    def test_boundary_point_once_and_overlapping_land_union(self):
        # Projected shapes deliberately share an edge and land overlaps itself.
        point = Point(10, 5)
        row = dict(id=1, name="sample", household_count=10, parking_count=None,
                   parking_type=None, built_year=2000, quality_flags=[],
                   spatial_type="point_only", match_confidence="unmatched",
                   wkb=point.wkb, geometry=json.dumps(mapping(point)))
        land = box(0, 0, 20, 10)
        landrow = dict(fid=1, name="land", wkb=land.wkb, geometry=json.dumps(mapping(land)))
        available, communities, lands = MagicMock(), MagicMock(), MagicMock()
        available.scalar.return_value = True
        communities.mappings.return_value = [row]
        lands.mappings.return_value.all.return_value = [landrow, {**landrow, "fid": 2}]
        db = MagicMock()
        db.execute.side_effect = [available, communities, lands]
        cells = [dict(i=i, j=0, land_wkb=box(i*10, 0, (i+1)*10, 10).wkb,
                      area_m2=100) for i in range(2)]
        summary, meta, geo = residential_context(db, 1, cells)
        self.assertEqual(sum(s["community_count"] for s in summary.values()), 1)
        self.assertEqual(meta["assigned_community_count"], 1)
        self.assertTrue(all(s["residential_land_m2"] == 100 for s in summary.values()))
        self.assertEqual(geo["features"][0]["properties"]["grid_id"], "0_0")

    def test_scenario_parameter_bounds(self):
        for params in ({"internal_charging_share": -.1}, {"internal_charging_share": 1.1},
                       {"custom_capacity_per_station_day": 0},
                       {"custom_capacity_per_station_day": float("nan")}):
            with self.assertRaises(ValidationError):
                SupplyDemandRequest(district_id=1, **params)
        self.assertEqual(SupplyDemandRequest(district_id=1, internal_charging_share=1)
                         .internal_charging_share, 1)
