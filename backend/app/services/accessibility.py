"""Spatial analysis runs once per selection. Coverage curves reuse point flags."""

import json
import logging
from collections import defaultdict
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field
from rasterio.warp import transform
from shapely.geometry import Point, shape
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.dynamic.snapshot import current
from app.services.charging_station_service import facility_rows
from app.services.coverage_network import (
    get_network,
    network_generation,
    reachable_coverage,
)
from app.services.coverage_service import BUFFER_MERGE


class Parameters(BaseModel):
    area: int | None = None
    district: str | None = None
    ids: list[int] | None = None
    method: Literal["straight", "distance", "time"]
    threshold: float = Field(gt=0, le=100000, allow_inf_nan=False)


def inventory(db):
    return [
        dict(
            id=r["id"],
            name=r["poi_name"],
            district=r["district"],
            lng=r["lng_wgs84"],
            lat=r["lat_wgs84"],
        )
        for r in facility_rows(db)
    ]


def ratio(a, b):
    return a / b if b else None


def evaluate(rows, meta):
    weights = defaultdict(float)
    covered = defaultdict(float)
    for p, flag in rows:
        weights[p["scene"]] += p["weight"]
        if flag:
            covered[p["scene"]] += p["weight"]
    result = dict(
        total=len(rows),
        covered=sum(flag is True for _, flag in rows),
        unsnapped=sum(flag is None for _, flag in rows),
        static=ratio(sum(covered.values()), sum(weights.values())),
        curves=None,
    )
    if meta["dynamic_supported"]:
        curves = []
        for d in range(2):
            curve = []
            for h in range(24):
                factors = {
                    s: meta["curves"][i][d][h] * meta["scale"][d]
                    for i, s in enumerate(meta["scenes"])
                }
                curve.append(
                    ratio(
                        sum(covered[s] * v for s, v in factors.items()),
                        sum(weights[s] * v for s, v in factors.items()),
                    )
                )
            curves.append(curve)
        result["curves"] = curves
    return result


def calculate(db, p, model, progress, check):
    progress("读取设施与评价边界")
    sites = inventory(db)
    ids = set(p.ids) if p.ids is not None else None
    sites = [
        s
        for s in sites
        if (ids is None or s["id"] in ids)
        and (not p.district or s["district"] == p.district)
    ]
    if ids is not None and len(sites) != len(ids):
        raise ValueError("所选设施已变化，请重新选择")
    ids = [s["id"] for s in sites]
    pts = (
        [r for r in model["points"] if p.area is None or r["district_id"] == p.area]
        if model
        else []
    )

    def project(rows):
        if not rows:
            return []
        xs, ys = transform(
            "EPSG:4326", "EPSG:4547", [r["lng"] for r in rows], [r["lat"] for r in rows]
        )
        return list(zip(xs, ys))

    valid = [
        (i, r)
        for i, r in enumerate(pts)
        if isinstance(r.get("lng"), (float, int))
        and isinstance(r.get("lat"), (float, int))
        and 113 <= r["lng"] <= 116
        and 29 <= r["lat"] <= 32
    ]
    coords = project([r for _, r in valid])
    check()
    progress("计算合并服务范围")
    diag = {}
    if p.method == "straight":
        wkb = db.execute(
            text(
                f"WITH coverage AS ({BUFFER_MERGE}) SELECT ST_AsBinary(geom) FROM coverage"
            ),
            dict(distance=p.threshold, ids=ids),
        ).scalar()
        from shapely import from_wkb, prepare

        zone = (
            from_wkb(bytes(wkb))
            if wkb
            else shape({"type": "Polygon", "coordinates": []})
        )
        prepare(zone)
        flags = [bool(zone.covers(Point(xy))) for xy in coords]
    else:
        settings = get_settings()
        projected = [
            dict(id=s["id"], x=x, y=y) for s, (x, y) in zip(sites, project(sites))
        ]
        network = get_network(db)
        zone, diag = reachable_coverage(
            network,
            projected,
            p.threshold,
            p.method,
            snap_tolerance=settings.coverage_snap_tolerance_m,
            connector_speed=settings.coverage_connector_speed_kmh,
            road_buffer=settings.coverage_road_buffer_m,
            demand=[Point(xy) for xy in coords],
            check=check,
        )
        diag["road_generation"] = network_generation(network)
        flags = diag.pop("flags")
    check()
    progress("裁剪行政区并计算覆盖率")
    regions = (
        db.execute(
            text("""
    WITH bounds AS (SELECT id,name,ST_Transform(geom,4547) g FROM public.wh_district WHERE CAST(:area AS integer) IS NULL OR id=:area),
    clipped AS (SELECT *,ST_Intersection(g,ST_GeomFromWKB(:wkb,4547)) c FROM bounds)
    SELECT id,name,ST_Area(g)/1e6 area,ST_Area(c)/1e6 served,
    ST_AsGeoJSON(ST_Transform(c,4326),7) geo FROM clipped
    """),
            dict(area=p.area, wkb=zone.wkb),
        )
        .mappings()
        .all()
    )
    if not regions:
        raise ValueError("评价区域不存在")
    all_flags = [None] * len(pts)
    for (i, _), flag in zip(valid, flags):
        all_flags[i] = flag
    flags = all_flags
    diag["invalid_demand_coordinates"] = len(pts) - len(valid)
    by_area = defaultdict(list)
    for r, f in zip(pts, flags):
        by_area[r["district_id"]].append((r, f))
    stats = []
    features = []
    for r in regions:
        stats.append(
            dict(
                id=r["id"],
                name=r["name"],
                area=r["area"],
                served=r["served"],
                evaluation=evaluate(by_area[r["id"]], model["meta"]) if model else None,
            )
        )
        if r["served"]:
            features.append(
                dict(type="Feature", properties={}, geometry=json.loads(r["geo"]))
            )
    return dict(
        stations=sites,
        geometry=dict(type="FeatureCollection", features=features),
        regions=stats,
        diagnostics=diag,
        model=model["meta"]["model_type"] if model else None,
        evaluation=evaluate(list(zip(pts, flags)), model["meta"]) if model else None,
        points=[
            [r["id"], r["lng"], r["lat"], r["district_id"], f]
            for i, r in valid
            for f in [flags[i]]
        ],
    )


lock = Lock()
jobs = {}


def start(p):
    if p.ids is not None and not p.ids:
        raise HTTPException(422, "请选择至少一个设施")
    if p.method == "time" and p.threshold > 120:
        raise HTTPException(422, "时间范围为 0 至 120 分钟")
    try:
        model = current()
    except HTTPException:
        model = None
    key = (
        p.area,
        p.district,
        tuple(sorted(set(p.ids))) if p.ids is not None else None,
        p.method,
        p.threshold,
        model["meta"]["created"] if model else None,
    )
    with lock:
        for k, j in list(jobs.items()):
            if j["status"] != "running" and monotonic() - j["at"] > min(
                300, get_settings().coverage_network_cache_seconds
            ):
                del jobs[k]
        for k, j in jobs.items():
            if (
                j["key"] == key
                and j["status"] == "done"
                and (
                    p.method == "straight"
                    or (
                        j["result"]["diagnostics"].get("road_generation") is not None
                        and j["result"]["diagnostics"]["road_generation"]
                        == network_generation()
                    )
                )
            ):
                logging.info("accessibility cache hit %s", k)
                return k
        if any(j["status"] == "running" for j in jobs.values()):
            raise HTTPException(409, "已有空间分析正在执行，请等待完成")
        token = uuid4().hex
        job = jobs[token] = dict(
            status="running", stage="准备计算", key=key, event=Event(), at=monotonic()
        )
        if len(jobs) > 8:
            del jobs[next(iter(jobs))]

    def run():
        def check():
            if job["event"].is_set():
                raise InterruptedError

        def progress(stage):
            check()
            job["stage"] = stage
            logging.info(
                "accessibility %s %s %.2fs", token, stage, monotonic() - job["at"]
            )

        try:
            with SessionLocal() as db:
                db.execute(text("SET TRANSACTION READ ONLY"))
                db.execute(text("SET LOCAL statement_timeout='120s'"))
                result = calculate(db, p, model, progress, check)
            check()
            logging.info(
                "accessibility completed %.2fs stations=%s demands=%s",
                monotonic() - job["at"],
                result["diagnostics"].get("snapped_station_count"),
                len(result["points"])
                - (result["evaluation"] or {}).get("unsnapped", 0),
            )
            job.update(result=result, status="done", at=monotonic())
        except InterruptedError:
            job.update(status="cancelled")
        except Exception as exc:
            job.update(
                status="failed",
                stage=str(exc) if isinstance(exc, ValueError) else "空间查询失败或超时",
            )

    Thread(target=run, daemon=True).start()
    return token
