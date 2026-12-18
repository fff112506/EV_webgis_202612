import pytest
from app.services.accessibility import evaluate
from app.services.coverage_network import build_network, reachable_coverage
from shapely.geometry import LineString, Point


@pytest.mark.parametrize("method,threshold", [("distance", 25), ("time", 0.15)])
def test_inbound_multi_source(method, threshold):
    graph = build_network(
        [
            dict(geometry=LineString([(0, y), (100, y)]).wkb, oneway="F", maxspeed=10)
            for y in [0, 100]
        ]
    )
    _, diag = reachable_coverage(
        graph,
        [dict(id=1, x=50, y=0), dict(id=2, x=60, y=0), dict(id=3, x=10, y=1000)],
        threshold,
        method,
        snap_tolerance=5,
        connector_speed=5,
        road_buffer=3,
        demand=[Point(40, 0), Point(90, 0), Point(40, 100), Point(40, 50)],
    )
    assert diag["flags"] == [True, False, False, None]
    assert diag["snapped_station_count"] == 2 and diag["skipped_station_count"] == 1


@pytest.mark.parametrize("mode", ["M0", "M1", "M2"])
def test_weighted(mode):
    meta = dict(
        model_type=mode,
        dynamic_supported=mode != "M0",
        scenes=["office", "public"],
        scale=[1, 1],
        curves=[[[1 / 24] * 24] * 2, [[1 / 24] * 24] * 2],
    )
    if mode == "M2":
        meta["curves"][1] = [[1] + [0] * 23] * 2
    result = evaluate(
        [
            (dict(scene="office", weight=7), True),
            (dict(scene="public", weight=3), None),
        ],
        meta,
    )
    assert result["static"] == 0.7 and result["total"] == 2 and result["unsnapped"] == 1
    if mode == "M2":
        assert result["curves"][0][1] == 1
    elif mode == "M1":
        assert result["curves"][1][3] == pytest.approx(0.7)
    else:
        assert result["curves"] is None


@pytest.mark.parametrize(
    "ids,district,expected",
    [
        (None, None, 2),
        ([1], None, 1),
        ([2, 1], None, 2),
        (None, "甲", 1),
        (None, "空区", 0),
    ],
)
def test_buffer_scope_and_weights(monkeypatch, ids, district, expected):
    import json
    from unittest.mock import MagicMock

    from app.services import accessibility as api
    from rasterio.warp import transform
    from shapely.geometry import GeometryCollection, mapping

    sites = [
        dict(id=i, lng=114, lat=30, name=str(i), district=d)
        for i, d in [(1, "甲"), (2, "乙")]
    ]
    monkeypatch.setattr(api, "inventory", lambda db: sites)
    xs, ys = transform("EPSG:4326", "EPSG:4547", [114], [30])
    zone = Point(xs[0], ys[0]).buffer(100) if expected else GeometryCollection()
    rows = [
        dict(id=i, lng=114, lat=30, scene="office", weight=i, district_id=i)
        for i in [1, 2]
    ]
    rows.append(dict(rows[0], id=3, lng=None))
    db = MagicMock()
    db.execute.return_value.scalar.return_value = zone.wkb
    db.execute.return_value.mappings.return_value.all.return_value = [
        dict(
            id=1,
            name="甲",
            area=1,
            served=zone.area / 1e6,
            geo=json.dumps(mapping(zone)),
        )
    ]
    p = api.Parameters(
        method="straight", area=1, ids=ids, district=district, threshold=100
    )
    out = api.calculate(
        db,
        p,
        dict(points=rows, meta=dict(dynamic_supported=False, model_type="M0")),
        lambda _: None,
        lambda: None,
    )
    assert len(out["stations"]) == expected
    assert out["evaluation"]["total"] == 2 and out["evaluation"]["covered"] == int(
        bool(expected)
    )
    assert out["evaluation"]["static"] == (0.5 if expected else 0)
    assert out["regions"][0]["served"] == pytest.approx(zone.area / 1e6)
    assert "ST_UnaryUnion" in str(db.execute.call_args_list[0].args[0])
    assert "ST_Intersection" in str(db.execute.call_args_list[1].args[0])


def test_job_reuse_and_conflict(monkeypatch):
    from threading import Event
    from unittest.mock import MagicMock

    from app.services import accessibility as api
    from fastapi import HTTPException

    monkeypatch.setattr(api, "jobs", {})
    monkeypatch.setattr(api, "SessionLocal", MagicMock())
    monkeypatch.setattr(api, "current", lambda: None)
    release = Event()

    def calculate(*args):
        release.wait(2)
        return dict(diagnostics={}, points=[], evaluation=None)

    monkeypatch.setattr(api, "calculate", calculate)
    p = api.Parameters(method="straight", threshold=500)
    k = api.start(p)
    try:
        with pytest.raises(HTTPException) as exc:
            api.start(p)
        assert exc.value.status_code == 409
    finally:
        release.set()
    import time

    for _ in range(100):
        if api.jobs[k]["status"] == "done":
            break
        time.sleep(0.01)
    assert api.start(p) == k
