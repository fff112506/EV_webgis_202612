"""Synthetic model and HTTP tests. No database access."""

from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest
from app.api.demand import router
from app.dynamic import model as fitter
from app.dynamic import snapshot, train
from app.dynamic.data import profiles, read_base, read_orders, screen, spatial_features
from app.dynamic.train import build, save
from fastapi import FastAPI
from fastapi.testclient import TestClient


def fixture(n=48):
    raw, sites, orders = [], [], []
    for i in range(n):
        common = dict(
            id=i,
            x=i * 4000,
            y=100,
            district_id=i // 8,
            latitude=30,
            longitude=114 + i * 0.04,
        )
        sites.append(
            dict(
                common,
                station_type="混合",
                internal_station=False,
                station_name="公交开放站",
            )
        )
        p = dict(
            common,
            keyword=None,
            poi_name=str(i),
            district="区",
            poi_type=["办公楼", "商业", "机场", "医院"][i % 4],
        )
        p.update(x=i * 4000 + 100, latitude=30.001)
        raw.append(p)
        for day in pd.date_range("2024-01-01", periods=100):
            orders.append(
                (
                    i,
                    day,
                    i % 4 + day.weekday() // 5,
                    "private",
                    6 if day.weekday() < 5 else 3,
                )
            )
    return (
        raw,
        sites,
        pd.DataFrame(orders, columns=["station_id", "day", "hour", "tag", "n"]),
    )


def test_screen():
    _, sites, rows = fixture(4)
    sites[0]["station_type"] = "公交专用站"
    rows.loc[100, "tag"] = "bus"
    rows.loc[101, "station_id"] = 999
    rows.loc[102, "tag"] = "other"
    rows.loc[103, "station_id"] = np.nan
    kept, a = screen(rows, sites)
    assert a["bus"] == a["unlocated"] == a["missing_id"] == 6
    assert set(kept.station_id) == {1, 2, 3} and len(kept) == 297
    assert 102 in kept.index
    info, a = profiles(kept)
    p, r, n, days = info[2]
    assert days == 98 and n == 504
    np.testing.assert_allclose(r, [6, 3])
    np.testing.assert_allclose(p.sum(1), 1)
    assert p[0, 2] == p[1, 3] == 1
    assert not profiles(kept, minimum=600)[0]
    assert not profiles(kept, days=99)[0]


def test_groups_and_fallback():
    raw, sites, orders = fixture(4)
    sites[1]["x"] = 30
    sites[2]["x"] = 60
    raw.append(dict(raw[0], id=20, poi_type="停车场"))
    points, x, g = spatial_features(raw, sites, [0, 1, 2, 3])
    assert len(points) == 4 and g[0] == g[1] == g[2] != g[3]
    assert x[1, 0] == 1
    model = build(raw, sites, orders)
    assert model["meta"]["model_type"] == "M1"
    assert np.allclose(model["meta"]["curves"], model["meta"]["global_curve"])


def test_single_fit_and_api(tmp_path, monkeypatch):
    raw, sites, orders = fixture()
    from unittest.mock import patch

    with patch.object(fitter, "solve", wraps=fitter.solve) as solver:
        model = build(raw, sites, orders)
        solver.assert_called_once()
    meta = model["meta"]
    assert meta["model_type"] == "M2"
    assert not meta["fallback"]
    assert np.min(meta["curves"]) >= 0
    np.testing.assert_allclose(meta["curves"].sum(-1), 1)
    np.testing.assert_allclose(meta["scale"], [4 / 3, 2 / 3])
    monkeypatch.setattr(snapshot, "PATH", tmp_path / "model.json")
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    url = "/api/v1/demand/dynamic"
    assert client.get(url + "/model").status_code == 503
    save(snapshot.PATH, model)
    assert client.get(url + "/model").json()["data"]["stations"] == 48
    assert client.get(url + "/pois?source=raw").json()["data"]["total"] == 48
    assert (
        client.get(url + "/pois?district_id=1").json()["data"]["counts"]["scene"][
            "office"
        ]
        == 2
    )
    query = url + "?day=weekday&hour=0&district_id=1&scene=office"
    heat = client.get(query).json()["data"]
    points = client.get(query + "&detail=points").json()["data"]["points"]
    assert len(points) == 2
    assert heat["hourly"][0] == pytest.approx(sum(p["index"] for p in points))
    assert sum(heat["hourly"]) == pytest.approx(14 * 4 / 3)
    assert sum(v for x, y, v in heat["heat"]) == pytest.approx(
        heat["districts"][0]["index"]
    )
    assert client.get(url + "?day=weekday&hour=24").status_code == 422
    meta["created"] = 0
    save(snapshot.PATH, model)
    assert client.get(url + "/model").status_code == 503
    snapshot.PATH.write_text("invalid")
    assert client.get(url + "/model").status_code == 503


def test_read_only():
    db = MagicMock()
    db.execute.return_value.keys.return_value = [
        "station_id",
        "day",
        "hour",
        "tag",
        "n",
    ]
    db.execute.return_value.fetchmany.return_value = []
    read_base(db)
    assert read_orders(db).empty
    queries = [str(c.args[0]) for c in db.execute.call_args_list]
    assert "READ ONLY" in queries[0]
    assert len([q for q in queries if "charging_order" in q]) == 1
    db.commit.assert_not_called()


def test_mixed_decay_and_missing_scene():
    raw, sites, _ = fixture(2)
    raw[1]["x"] = 800
    _, x, _ = spatial_features(raw, sites, [0, 1])
    assert x[0, 0] > 7 / 13
    assert x[1].sum() == 0


@pytest.mark.parametrize("bad", [None, np.nan, np.inf, -1, 1, "error"])
def test_failed_fit(monkeypatch, bad):
    def fail(*args):
        if bad == "error":
            raise np.linalg.LinAlgError()
        return None if bad is None else np.full((4, 2, 24), bad)

    monkeypatch.setattr(fitter, "solve", fail)
    meta = build(*fixture(8))["meta"]
    assert meta["model_type"] == "M1" and meta["fallback"]
    assert np.allclose(meta["curves"], meta["global_curve"])
    assert np.allclose(meta["curves"].sum(-1), 1)


def test_numeric_codes_and_manual_exclusion():
    _, sites, orders = fixture(3)
    for site in sites:
        site.update(station_type=1, internal_station=2)
    kept, stats = screen(orders, sites, [1])
    assert set(kept.station_id) == {0, 2}
    assert stats["dedicated"] > 0


def test_static(tmp_path, monkeypatch):
    raw, sites, rows = fixture(4)
    for orders in [None, rows.iloc[:0], rows.iloc[:5]]:
        result = build(raw, sites, orders)
        assert result["meta"]["model_type"] == "M0"
        assert result["meta"]["curves"] is None
    monkeypatch.setattr(snapshot, "PATH", tmp_path / "model.json")
    save(snapshot.PATH, result)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    for day, hour in [("weekday", 5), ("weekend", 21)]:
        d = client.get(
            f"/api/v1/demand/dynamic?day={day}&hour={hour}&detail=points"
        ).json()["data"]
        assert not d["dynamic_supported"] and d["hourly"] is None
        assert d["intensity"] == 27
        assert all(p["weight"] == p["index"] for p in d["points"])


def test_no_pois():
    from fastapi import HTTPException

    _, sites, orders = fixture(1)
    with pytest.raises(HTTPException, match="需求"):
        build([], sites, orders)


@pytest.mark.parametrize("failure", ["base", "orders", "interrupt", "ok", "first"])
def test_cli(tmp_path, monkeypatch, failure, capsys):
    import json
    import sys

    from sqlalchemy.exc import OperationalError

    monkeypatch.setattr(sys, "argv", ["train"])
    path = tmp_path / "model.json"
    monkeypatch.setattr(train, "PATH", path)
    if failure != "first":
        path.write_bytes(b"previous")
    engine, session = MagicMock(), MagicMock()
    monkeypatch.setattr(train, "create_engine", engine)
    monkeypatch.setattr(train, "SessionLocal", session)
    raw, sites, orders = fixture(8)
    error = OperationalError("query", {}, Exception("sensitive"))
    base = MagicMock(return_value=(raw, sites))
    read = MagicMock(return_value=orders)
    if failure == "base":
        base.side_effect = error
    if failure in ("orders", "first"):
        read.side_effect = error
    if failure == "interrupt":
        read.side_effect = KeyboardInterrupt
    monkeypatch.setattr(train.data, "read_base", base)
    monkeypatch.setattr(train.data, "read_orders", read)
    if failure in ("ok", "first"):
        train.main()
        report = json.loads((tmp_path / "build.json").read_text())
        assert len(report["seconds"]) == 7
        assert report["meta"]["model_type"] == ("M2" if failure == "ok" else "M0")
        assert "[7/7]" in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit) as exc:
            train.main()
        assert "sensitive" not in str(exc.value)
        assert path.read_bytes() == b"previous"
    assert engine.call_args.kwargs["connect_args"]["connect_timeout"] == 10
    session.return_value.__exit__.assert_called_once()
    engine.return_value.dispose.assert_called_once()


def test_atomic_interrupt(monkeypatch, tmp_path):
    path = tmp_path / "model.json"
    path.write_bytes(b"previous")
    monkeypatch.setattr(train.os, "replace", MagicMock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        save(path, {"test": 1})
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_bytes() == b"previous"


def test_aggregate_batch():
    db = MagicMock()
    db.execute.return_value.keys.return_value = [
        "station_id",
        "day",
        "hour",
        "tag",
        "n",
    ]
    db.execute.return_value.fetchmany.side_effect = [
        [(1, "2025-01-01", 4, "other", 8)],
        [(2, "2025-02-01", 3, "bus", 1)],
        [],
    ]
    orders = read_orders(db)
    assert orders.n.sum() == 9
    assert orders.day.dt.month.tolist() == [1, 2]


def test_legacy_snapshot(tmp_path):
    result = build(*fixture(8))
    result["meta"]["version"] = "3.1.0"
    del result["meta"]["dynamic_supported"]
    del result["meta"]["model_type"]
    path = tmp_path / "model.json"
    save(path, result)
    assert snapshot.load(path, 1)["meta"]["model_type"] == "M2"


def test_ill_conditioned_and_invalid_global():
    _, _, orders = fixture(8)
    samples, _ = profiles(orders)
    x = np.tile(np.eye(4), (2, 1)) * 0.001 + 0.999 / 4
    state = fitter.fit(samples, x, np.arange(8))
    assert state["model_type"] == "M1" and state["fallback"] == "ill_conditioned"
    samples[0][0][0, 0] = np.nan
    state = fitter.fit(samples, x, np.arange(8))
    assert state["model_type"] == "M0" and not state["dynamic_supported"]
