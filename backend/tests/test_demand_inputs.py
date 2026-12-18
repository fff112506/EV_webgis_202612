"""Synthetic exports and process doubles only. Never open a DB connection."""

import csv
import json
import sys
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.dynamic import cache, remote, train
from app.dynamic.remote import ORDER, POI, SITE
from sqlalchemy.exc import OperationalError


def write(path, table, imported=False):
    rows = {
        POI: [
            [1, 1, "写字楼", "办公", "甲", "区", 114, 30],
            [2, 1, "机场", "机场", "乙", "区", 114.001, 30],
        ],
        SITE: [[4, 1, 1, 0, 114.002, 30]],
        ORDER: [
            [4, d.isoformat(), 10, "other", 5]
            for d in (
                date.fromordinal(date(2024, 1, 1).toordinal() + k) for k in range(40)
            )
        ]
        + [[None, "2024-01-01", 10, "missing_id", 1]],
    }[table]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(remote.FIELDS[table] + (["total_rows"] if imported else []))
        for r in rows:
            writer.writerow(r + ([len(rows)] if imported else []))


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr(train, "PATH", tmp_path / "model.json")
    monkeypatch.setattr(
        remote,
        "download",
        MagicMock(side_effect=lambda table, path, args: write(path, table)),
    )

    def cli(*args):
        monkeypatch.setattr(sys, "argv", ["train", *args])
        train.main()
        return json.loads((tmp_path / "build.json").read_text())

    return cli


def test_remote_cache(run, tmp_path):
    result = run()
    assert len(result["seconds"]) == 7
    assert result["meta"]["model_type"] == "M1"
    assert result["meta"]["screening"]["missing_id"] == 1
    assert result["meta"]["station_records"] == 1
    assert run("--offline")["inputs"] == run()["inputs"] == result["inputs"]
    assert remote.download.call_count == 3
    assert run("--refresh")["inputs"]["batch"] != result["inputs"]["batch"]
    assert remote.download.call_count == 6
    (
        tmp_path / "cache" / (result["inputs"]["tables"][POI]["sha256"] + ".csv")
    ).write_text("bad")
    with pytest.raises(SystemExit, match="校验失败"):
        run("--offline")
    assert remote.download.call_count == 6
    run()
    assert remote.download.call_count == 9


def test_csv_and_atomic_failure(run, tmp_path):
    for t in remote.FIELDS:
        write(tmp_path / (t + ".csv"), t, True)
    with pytest.raises(SystemExit):
        run("--offline")
    result = run("--csv-dir", str(tmp_path))
    assert result["inputs"]["source"] == "csv"
    assert run("--offline")["meta"]["orders"] == 190
    remote.download.assert_not_called()
    old = train.PATH.read_bytes()
    path = tmp_path / (POI + ".csv")
    rows = cache.parse(path, POI, True)
    assert rows[0]["x"] == pytest.approx(210590.35, abs=0.01)
    path.write_text("\n".join(path.read_text().splitlines()[:-1]))
    with pytest.raises(SystemExit, match=POI):
        run("--csv-dir", str(tmp_path))
    assert train.PATH.read_bytes() == old
    assert run()["inputs"] == result["inputs"]


def test_resume_and_protect(run, tmp_path):
    def fail(table, path, args):
        if table == ORDER:
            raise remote.ReadError("timeout")
        write(path, table)

    remote.download.side_effect = fail
    assert run()["meta"]["model_type"] == "M0"
    assert not (tmp_path / "cache/current.json").exists()
    remote.download.side_effect = lambda table, path, args: write(path, table)
    assert run()["meta"]["model_type"] == "M1"
    assert remote.download.call_count == 4
    old = train.PATH.read_bytes()
    remote.download.side_effect = fail
    with pytest.raises(SystemExit, match="timeout"):
        run("--refresh")
    assert train.PATH.read_bytes() == old
    remote.download.side_effect = KeyboardInterrupt
    with pytest.raises(SystemExit) as e:
        run("--refresh")
    assert e.value.code == 130
    assert not list((tmp_path / "cache").glob("*.part"))
    assert run("--offline")["meta"]["model_type"] == "M1"


def test_pagination():
    db = MagicMock()
    count, a, b = MagicMock(), MagicMock(), MagicMock()
    count.scalar_one.return_value = 3
    a.all.return_value = [(1,), (8,)]
    b.all.return_value = [(14,)]
    db.execute.side_effect = [count, a, b]
    assert list(remote.base_rows(db, POI, 2)) == [(1,), (8,), (14,)]
    query, params = db.execute.call_args.args
    assert "id > :last" in str(query) and params["last"] == 8
    b.all.return_value = [(8,)]
    db.execute.side_effect = [count, a, b]
    with pytest.raises(remote.ReadError):
        list(remote.base_rows(db, POI, 2))


def test_named_cursor_and_windows():
    db = MagicMock()
    db.execute.return_value.__enter__.return_value.partitions.return_value = [[(1,)]]
    assert list(remote.order_rows(db, 0)) == [(1,)]
    db.execute.assert_called_once()
    options = db.execute.call_args.args[0].get_execution_options()
    assert options["stream_results"] and options["yield_per"] == 10000
    db.execute.return_value.one.return_value = (date(2025, 1, 1), date(2025, 2, 1))
    a, b, c = list(remote.windows(db, 31))
    assert a[1]["end"] == b[1]["lo"] == date(2025, 2, 1)
    assert "IS NULL" in c[0]


def test_timeout_and_interrupt(tmp_path, monkeypatch):
    ctx = MagicMock()
    ctx.Pipe.return_value = (MagicMock(), MagicMock())
    monkeypatch.setattr(remote.multiprocessing, "get_context", lambda mode: ctx)
    proc = ctx.Process.return_value
    proc.is_alive.return_value = True
    with pytest.raises(remote.ReadError, match="超时"):
        remote.download(POI, tmp_path / "test", SimpleNamespace(read_timeout=0))
    assert proc.terminate.call_count == 2
    proc.join.side_effect = [KeyboardInterrupt, None, None]
    with pytest.raises(KeyboardInterrupt):
        remote.download(POI, tmp_path / "test", SimpleNamespace(read_timeout=5))
    assert proc.kill.call_count == 3


def test_db_errors(monkeypatch, tmp_path):
    engine = MagicMock()
    monkeypatch.setattr(remote, "create_engine", MagicMock(return_value=engine))
    db = engine.connect.return_value.__enter__.return_value
    error = OperationalError("sensitive", {}, SimpleNamespace(pgcode="57014"))
    db.execute.side_effect = [None, None, error]
    with pytest.raises(remote.ReadError, match="SQL超时") as exc:
        remote.export(POI, tmp_path / "test", SimpleNamespace(timeout=5, page_size=1))
    assert "sensitive" not in str(exc.value)
    assert "READ ONLY" in str(db.execute.call_args_list[0].args[0])
    engine.dispose.assert_called_once()


def test_publish_rollback(run, tmp_path, monkeypatch):
    run()
    files = [train.PATH, tmp_path / "build.json", tmp_path / "cache/current.json"]
    before = [p.read_bytes() for p in files]
    replace = train.os.replace

    def fail(src, dst):
        if dst == train.PATH:
            raise OSError("disk")
        replace(src, dst)

    monkeypatch.setattr(train.os, "replace", fail)
    with pytest.raises(SystemExit):
        run("--refresh")
    assert before == [p.read_bytes() for p in files]


def test_origin_mismatch(run, monkeypatch):
    run()
    monkeypatch.setattr(cache, "origin", lambda: "changed")
    with pytest.raises(SystemExit):
        run("--offline")
    assert remote.download.call_count == 3


def test_analysis_without_snapshot_or_orders(run, monkeypatch, tmp_path):
    from app.api.demand import router
    from app.dynamic import snapshot
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    monkeypatch.setattr(snapshot, "PATH", train.PATH)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    root = "/api/v1/demand/dynamic"
    assert client.get(root + "/base").status_code == 503
    run()
    a = client.get(root + "/atlas").json()["data"]
    assert a["meta"]["model_type"] == "M1"
    assert a["crs"] == "EPSG:4326" and abs(a["cells"][0][0] - 114) < 0.01
    train.PATH.unlink()
    manifest = json.loads((tmp_path / "cache/current.json").read_text())
    (tmp_path / "cache" / (manifest["tables"][ORDER]["sha256"] + ".csv")).unlink()
    assert client.get(root + "/base").json()["data"][0]["poi_name"] == "甲"
    b = client.get(root + "/atlas").json()["data"]
    assert b["meta"]["model_type"] == "M0" and b["meta"]["curves"] is None
    assert b["cells"] == a["cells"]
    assert remote.download.call_count == 3
