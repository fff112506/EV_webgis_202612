"""Immutable table files. Only a complete, validated manifest becomes current."""

import hashlib
import json
import os
import shutil
import time
from uuid import uuid4

import pandas as pd
from legacy.demand import coordinates
from rasterio.warp import transform
from sqlalchemy.engine import make_url

from . import remote
from .remote import FIELDS, ORDER

SCHEMA = 1


class CacheError(RuntimeError):
    pass


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def origin():
    url = make_url(remote.DATABASE_URL)
    identity = (url.host, url.port, url.database, url.username)
    return hashlib.sha256(repr(identity).encode()).hexdigest()


def parse(path, table, csv_import):
    columns = FIELDS[table] + (["total_rows"] if csv_import else [])
    types = (
        {"station_id": "Int64", "hour": "Int64", "n": "int64", "tag": "category"}
        if table == ORDER
        else {
            "id": "int64",
            "district_id": "Int64",
            "longitude": "float64",
            "latitude": "float64",
        }
    )
    try:
        frame = pd.read_csv(
            path,
            encoding="utf-8-sig",
            keep_default_na=False,
            na_values=[""],
            dtype={k: types.get(k, "string") for k in columns},
            on_bad_lines="error",
        )
        if list(frame) != columns or not isinstance(frame.index, pd.RangeIndex):
            raise ValueError
        if csv_import:
            totals = frame.pop("total_rows")
            if (
                frame.empty
                or totals.isna().any()
                or not totals.eq(str(len(frame))).all()
            ):
                raise ValueError
        if table == ORDER:
            frame["day"] = pd.to_datetime(frame.day, format="%Y-%m-%d")
            if (
                frame.n.le(0).any()
                or not frame.hour.dropna().between(0, 23).all()
                or not frame.tag.isin(
                    ["private", "other", "missing_id", "missing_time", "bus"]
                ).all()
                or frame.duplicated(FIELDS[ORDER][:-1]).any()
                or (
                    frame.tag.isin(["private", "other"])
                    & frame[["station_id", "day", "hour"]].isna().any(axis=1)
                ).any()
            ):
                raise ValueError
            return frame
        if frame.empty or not frame.id.is_unique:
            raise ValueError
        rows = frame.sort_values("id").to_dict("records")
        valid = [r for r in rows if coordinates(r)]
        if not valid:
            raise ValueError
        xs, ys = transform(
            "EPSG:4326",
            "EPSG:32650",
            [r["longitude"] for r in valid],
            [r["latitude"] for r in valid],
        )
        for row, x, y in zip(valid, xs, ys):
            row.update(x=x, y=y)
        return rows
    except (ValueError, TypeError, OverflowError, KeyError) as exc:
        raise CacheError(
            f"{table} 字段、数量或数据校验失败 ({type(exc).__name__})"
        ) from None


def manifest(root, name, tables=None):
    try:
        m = json.loads((root / name).read_text(encoding="utf8"))
        if m["schema"] != SCHEMA or m["source"] not in ("csv", "postgres"):
            raise ValueError
        if m["source"] == "postgres" and m["identity"] != origin():
            raise ValueError
        if not isinstance(m["batch"], str) or not isinstance(
            m["created"], (int, float)
        ):
            raise ValueError
        for table, info in m["tables"].items():
            if tables is not None and table not in tables:
                continue
            if (
                info["fields"] != FIELDS[table]
                or info["table"] != "public." + table
                or not isinstance(info["rows"], int)
                or not isinstance(info["created"], (float, int))
            ):
                raise ValueError
            digest = info["sha256"]
            if table not in FIELDS or len(digest) != 64 or not digest.isalnum():
                raise ValueError
            if checksum(root / (digest + ".csv")) != digest:
                raise ValueError
        return m
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        raise CacheError(f"{name} 缺失、来源不匹配或校验失败") from None


def select(root, args):
    root.mkdir(exist_ok=True, parents=True)
    if not args.refresh and not args.csv_dir:
        try:
            m = manifest(root, "current.json")
            if set(m["tables"]) != set(FIELDS):
                raise CacheError("缓存不完整")
            return m, True
        except CacheError as exc:
            if args.offline:
                raise
            print(exc, "将尝试远程读取", flush=True)
        try:
            m = manifest(root, "partial.json")
            if m["source"] == "postgres" and time.time() - m["created"] < 86400:
                print("续用同一来源的未完成批次", m["batch"], flush=True)
                return m, False
        except CacheError:
            pass
    return dict(
        schema=SCHEMA,
        batch=uuid4().hex,
        created=time.time(),
        source="csv" if args.csv_dir else "postgres",
        identity=None if args.csv_dir else origin(),
        tables={},
    ), False


def acquire(root, m, table, args):
    info = m["tables"].get(table)
    if info:
        value = parse(root / (info["sha256"] + ".csv"), table, m["source"] == "csv")
        if len(value) != info["rows"]:
            raise CacheError(f"{table} 缓存行数不匹配")
    else:
        tmp = root / (uuid4().hex + ".part")
        try:
            if args.csv_dir:
                shutil.copyfile(args.csv_dir / (table + ".csv"), tmp)
            else:
                remote.download(table, tmp, args)
            value = parse(tmp, table, bool(args.csv_dir))
            digest = checksum(tmp)
            dest = root / (digest + ".csv")
            if not dest.exists() or checksum(dest) != digest:
                os.replace(tmp, dest)
            info = dict(
                sha256=digest,
                rows=len(value),
                created=time.time(),
                table="public." + table,
                fields=FIELDS[table],
            )
            m["tables"][table] = info
        finally:
            tmp.unlink(missing_ok=True)
    print(
        m["source"],
        m["batch"],
        table,
        len(value),
        "行",
        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(info["created"])),
        flush=True,
    )
    return value
