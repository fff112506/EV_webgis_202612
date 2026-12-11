import unittest

from app.services.charging_network import allocate_capacity, road_connections
from shapely.geometry import MultiLineString, Polygon


class ChargingNetworkTests(unittest.TestCase):
    def test_oneway_and_time_threshold(self):
        road = {
            "wkb": MultiLineString([[(0, 0), (1000, 0)]]).wkb,
            "fclass": "residential",
            "maxspeed": 30,
            "oneway": "F",
        }
        origins = [{"x": 0, "y": 0}, {"x": 900, "y": 0}]
        stations = [{"x": 500, "y": 0}, {"x": 1000, "y": 0}]
        routes, origins_snapped, stations_snapped = road_connections(
            [road], origins, stations, Polygon(), 1.5
        )
        self.assertEqual(origins_snapped, [True, True])
        self.assertEqual(stations_snapped, [True, True])
        self.assertEqual([s for s, _ in routes[0]], [0])
        self.assertEqual([s for s, _ in routes[1]], [1])
        self.assertAlmostEqual(routes[1][0][1], 0.2)

    def test_connector_cannot_cross_open_water(self):
        road = {
            "wkb": MultiLineString([[(0, 0), (100, 0)]]).wkb,
            "fclass": "residential",
            "maxspeed": 30,
            "oneway": "B",
        }
        river = Polygon([(-10, 10), (110, 10), (110, 20), (-10, 20)])
        routes, snapped, _ = road_connections(
            [road], [{"x": 50, "y": 30}], [{"x": 50, "y": 0}], river, 10
        )
        self.assertEqual(snapped, [False])
        self.assertEqual(routes, [[]])

    def test_shared_capacity_and_alternative_station(self):
        served, used, allocations = allocate_capacity(
            [60, 100], [[(0, 1), (1, 3)], [(0, 2)]], 2, 90
        )
        self.assertEqual(served.tolist(), [60, 90])
        self.assertEqual(used.tolist(), [90, 60])
        self.assertEqual(allocations, [[(1, 3, 60.0)], [(0, 2, 90.0)]])
