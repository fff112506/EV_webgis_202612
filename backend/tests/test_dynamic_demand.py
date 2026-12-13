"""Synthetic model and HTTP tests. No database access."""

from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest
from app.api.demand import router
from app.dynamic import snapshot
from app.dynamic.data import profiles, read, screen, spatial_features
from app.dynamic.train import build, save, temporal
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
    points, x, g, report = spatial_features(raw, sites, [0, 1, 2, 3])
    assert len(points) == 4 and g[0] == g[1] == g[2] != g[3]
    assert x[500, 0.5][1, 0] == 1
    model, _ = build(raw, sites, orders, pd.Timestamp("2024-02-20"))
    assert model["meta"]["fallback"]
    assert np.allclose(model["meta"]["curves"], model["meta"]["global_curve"])


def test_experiment_and_api(tmp_path, monkeypatch):
    raw, sites, orders = fixture()
    cutoff = pd.Timestamp("2024-02-20")
    model, report = build(raw, sites, orders, cutoff)
    meta = model["meta"]
    assert not meta["fallback"]
    assert len(report["inner_trials"]) == 10
    assert len(report["district"]) == 6
    assert np.min(meta["curves"]) >= 0
    np.testing.assert_allclose(meta["curves"].sum(-1), 1)
    np.testing.assert_allclose(meta["scale"], [4 / 3, 2 / 3])
    for result in [report["temporal"], *report["spatial"]]:
        scores = result["scores"]
        assert scores["M2"]["mae"] < scores["M1"]["mae"]
    orders.loc[orders.day >= cutoff, "hour"] = 22
    ids = report["station_ids"]
    _, features, _, _ = spatial_features(raw, sites, ids)
    changed = temporal(sites, orders, cutoff, ids, features)
    assert changed["config"] == report["temporal"]["config"]
    assert changed["scores"] != report["temporal"]["scores"]
    monkeypatch.setattr(snapshot, "PATH", tmp_path / "model.json")
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    url = "/api/v1/demand/dynamic"
    assert client.get(url + "/model").status_code == 503
    save(snapshot.PATH, model)
    save(tmp_path / "experiment.json", report)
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
    db.execute.return_value.mappings.return_value.all.return_value = [
        dict(day="2024-01-01")
    ]
    read(db)
    queries = [str(c.args[0]) for c in db.execute.call_args_list]
    assert "READ ONLY" in queries[0]
    assert len([q for q in queries if "charging_order" in q]) == 1
    db.commit.assert_not_called()


def test_mixed_decay_and_missing_scene():
    raw, sites, _ = fixture(2)
    raw[1]["x"] = 800
    _, features, _, report = spatial_features(raw, sites, [0, 1])
    assert report[500]["empty"] == 1
    assert features[500, 0.5][0, 0] == 1
    assert features[1000, 0.5][0, 0] > features[1000, 0][0, 0]
    assert features[1500, 0.5][1].sum() == 0


def test_db_failure_does_not_publish(monkeypatch, tmp_path):
    import sys

    from app.dynamic import train
    from sqlalchemy.exc import OperationalError

    monkeypatch.setattr(sys, "argv", ["train", "--cutoff", "2025-01-01"])
    monkeypatch.setattr(train, "PATH", tmp_path / "model.json")
    db = MagicMock()
    db.execute.side_effect = OperationalError("query", {}, Exception("sensitive"))
    session = MagicMock()
    session.return_value.__enter__.return_value = db
    monkeypatch.setattr(train, "SessionLocal", session)
    with pytest.raises(SystemExit, match="只读查询") as exc:
        train.main()
    assert "sensitive" not in str(exc.value)
    assert not list(tmp_path.iterdir())
