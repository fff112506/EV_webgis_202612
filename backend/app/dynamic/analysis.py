"""Read local inputs only. A failed order export must not hide the POI inventory."""

import math
from collections import Counter
from functools import lru_cache

from fastapi import HTTPException
from rasterio.warp import transform

from . import cache, data, snapshot
from .remote import POI, SITE


def inputs(read=True):
    root = snapshot.PATH.parent / "cache"
    for name in ("current.json", "partial.json"):
        try:
            m = cache.manifest(root, name, {POI})
            info = m["tables"][POI]
            if not read:
                return None, m, name
            raw = cache.parse(
                root / (info["sha256"] + ".csv"), POI, m["source"] == "csv"
            )
            if len(raw) == info["rows"]:
                return raw, m, name
        except (OSError, KeyError, cache.CacheError):
            continue
    raise HTTPException(
        503,
        "缺少可用 POI 缓存，请在 backend 运行 python -m app.dynamic.train 或导入 CSV",
    )


def base():
    try:
        raw, _, _ = inputs()
    except HTTPException as error:
        try:
            return snapshot.current()["raw"]
        except HTTPException:
            raise error from None
    for p in raw:
        p.pop("x", None)
        p.pop("y", None)
        for k in ("longitude", "latitude"):
            if p[k] is not None and not math.isfinite(p[k]):
                p[k] = None
    return raw


@lru_cache(maxsize=2)
def static_model(root, batch, name, station_hash):
    raw, m, source = inputs()
    if batch != m["batch"] or name != source:
        raise HTTPException(503, "数据已更新，请重试")
    sites = []
    if SITE in m["tables"]:
        try:
            checked = cache.manifest(root, name, {SITE})
            if checked["batch"] != batch:
                raise HTTPException(503, "缓存更新中，请重试")
            sites = cache.parse(
                root / (m["tables"][SITE]["sha256"] + ".csv"),
                SITE,
                m["source"] == "csv",
            )
        except (cache.CacheError, OSError):
            raise HTTPException(503, "充电站缓存损坏，请刷新缓存") from None
    points, _, _ = data.spatial_features(raw, sites, [])
    return dict(
        points=points,
        cells=data.aggregate_cells(points),
        meta=dict(
            model_type="M0",
            dynamic_supported=False,
            scenes=data.SCENES,
            days=data.DAYS,
            grid_m=data.GRID,
            curves=None,
            scale=None,
            fallback="no_valid_snapshot",
            sources=["public." + POI] + (["public." + SITE] if sites else []),
            input_batch=batch,
        ),
    )


def atlas():
    try:
        model = snapshot.current()
    except HTTPException:
        _, m, name = inputs(False)
        model = static_model(
            snapshot.PATH.parent / "cache",
            m["batch"],
            name,
            m["tables"].get(SITE, {}).get("sha256"),
        )
    meta = model["meta"]
    cells = model["cells"]
    size = meta["grid_m"]
    lng, lat = (
        transform(
            "EPSG:32650",
            "EPSG:4326",
            [(c[0] + 0.5) * size for c in cells],
            [(c[1] + 0.5) * size for c in cells],
        )
        if cells
        else ([], [])
    )
    counts = Counter((p["district_id"], p["scene"]) for p in model["points"])
    return dict(
        meta=meta,
        crs="EPSG:4326",
        counts=[[*k, v] for k, v in counts.items()],
        cells=[[x, y, *c[2:]] for x, y, c in zip(lng, lat, cells)],
    )
