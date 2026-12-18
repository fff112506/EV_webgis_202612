from collections import Counter, defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dynamic.snapshot import current
from app.schemas.demand import DemandHotspotRequest
from app.services.demand_service import analyze_demand_hotspot

router = APIRouter(
    prefix="/api/v1/demand",
    tags=["需求热点分析"],
)


@router.post("/hotspot")
async def demand_hotspot(
    request: DemandHotspotRequest,
    db: Session = Depends(get_db),
) -> dict:
    result = await analyze_demand_hotspot(
        db=db,
        request=request,
    )

    return {
        "code": 0,
        "message": "success",
        "data": result,
    }


def success(data):
    return {"code": 0, "message": "success", "data": data}


@router.get("/dynamic/model")
def model_status():
    return success(current()["meta"])


@router.get("/dynamic/pois")
def inventory(
    source: Literal["raw", "effective"] = "effective",
    district_id: int | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=2000),
):
    rows = current()["raw" if source == "raw" else "points"]
    if district_id is not None:
        rows = [r for r in rows if r["district_id"] == district_id]
    fields = ("keyword", "poi_type") if source == "raw" else ("category", "scene")
    return success(
        dict(
            total=len(rows),
            counts={f: Counter(r[f] or "未分类" for r in rows) for f in fields},
            items=rows[offset : offset + limit],
        )
    )


@router.get("/dynamic")
def dynamic(
    day: Literal["weekday", "weekend"],
    hour: int = Query(ge=0, le=23),
    scene: Literal["office", "commercial", "transport", "public"] | None = None,
    district_id: int | None = None,
    detail: Literal["heat", "points", "summary"] = "heat",
):
    snapshot = current()
    meta = snapshot["meta"]
    d = meta["days"].index(day)
    dynamic_supported = meta["dynamic_supported"]
    curves = (
        {
            s: [v * meta["scale"][d] for v in t[d]]
            for s, t in zip(meta["scenes"], meta["curves"])
        }
        if dynamic_supported
        else {}
    )
    totals = Counter()
    districts = Counter()
    heat = defaultdict(float)
    size = meta["grid_m"]
    for x, y, region, s, w in snapshot["cells"]:
        if (district_id is not None and district_id != region) or (
            scene and scene != s
        ):
            continue
        value = w * curves[s][hour] if dynamic_supported else w
        totals[s] += w
        districts[region] += value
        if detail == "heat":
            heat[x, y] += value
    result = dict(
        model_type=meta["model_type"],
        dynamic_supported=dynamic_supported,
        fallback=meta["fallback"],
        unit="相对潜在公共充电需求指数",
        day=day,
        hour=hour,
        version=meta["version"],
        districts=[dict(district_id=k, index=v) for k, v in districts.items()],
        intensity=sum(districts.values()),
        hourly=[sum(w * curves[s][h] for s, w in totals.items()) for h in range(24)]
        if dynamic_supported
        else None,
    )
    if detail == "heat":
        result.update(
            crs="EPSG:32650",
            grid_m=size,
            heat=[
                [(x + 0.5) * size, (y + 0.5) * size, v] for (x, y), v in heat.items()
            ],
        )
    elif detail == "points":
        result.update(
            crs="EPSG:4326",
            points=[
                dict(
                    p,
                    index=p["weight"] * curves[p["scene"]][hour]
                    if dynamic_supported
                    else p["weight"],
                )
                for p in snapshot["points"]
                if (not scene or scene == p["scene"])
                and (district_id is None or district_id == p["district_id"])
            ],
        )
    return success(result)


@router.get("/dynamic/base")
def base_inventory():
    from app.dynamic.analysis import base

    return success(base())


@router.get("/dynamic/atlas")
def demand_atlas():
    from app.dynamic.analysis import atlas

    return success(atlas())
