from datetime import date
from app.services.supply_operations import summarize


def test_filters_and_unlocated():
    row = dict(
        day=date(2024, 1, 1),
        station_id=1,
        catalog_id=1,
        station_name="测试站",
        district="测试区",
        lng=114,
        lat=30,
        hour=9,
        n=3,
        energy=60,
        measured=2,
        short=1,
        medium=1,
        long=0,
        extended=0,
    )
    rows = [
        row,
        dict(row, station_id=None, catalog_id=None, lng=None, lat=None, district=None),
        dict(row, day=date(2024, 1, 3)),
    ]
    total = summarize(rows)
    assert (
        total["orders"] == 9
        and total["missing_id"] == 3
        and len(total["stations"]) == 1
    )
    s = summarize(rows, "测试区", 2024, "节假日", 1)
    assert s["orders"] == 3 and s["energy"] == 60 and s["days"] == s["active"] == 1
    assert sum(map(sum, s["matrix"])) == sum(s["duration"]) == sum(s["hourly"]) == 3
    assert summarize(rows, year=2026)["energy"] is None
