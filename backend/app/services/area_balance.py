"""Summarize saved city jobs against the published Wuhan area boundaries."""

import hashlib
import json

from sqlalchemy import text

from app.services.regional_balance import accumulate, empty_stats, finalize
from app.services.supply_demand_service import RESULT_DIR


def area_version(db, requested=None):
    row = db.execute(text("""
        SELECT version, city_area_m2, covered_area_m2 FROM public.sd_area_versions
        WHERE (:version IS NULL OR version = :version)
        ORDER BY published_at DESC, version LIMIT 1
    """), {"version": requested}).mappings().first()
    if row is None:
        raise FileNotFoundError("片区边界版本尚未导入")
    return dict(row)


def area_boundaries(db, area_id=None, version=None, district_id=0):
    meta = area_version(db, version)
    features = []
    for row in db.execute(text("""
        WITH district AS MATERIALIZED (
            SELECT ST_Transform(ST_MakeValid(geom),32650) AS geom FROM public.wh_district WHERE id=:district
        ), scoped AS (
            SELECT area_id,name,CASE WHEN :district=0 THEN a.geom ELSE
                   ST_CollectionExtract(ST_Intersection(a.geom,d.geom),3) END AS geom
            FROM public.sd_areas a LEFT JOIN district d ON ST_Intersects(a.geom,d.geom)
            WHERE version=:version AND (:id IS NULL OR area_id=:id)
              AND (:district=0 OR d.geom IS NOT NULL)
        )
        SELECT area_id,name,ST_AsGeoJSON(ST_Transform(
            ST_SimplifyPreserveTopology(geom,CASE WHEN :detail THEN 0 ELSE 12 END),4326),7) AS geometry
        FROM scoped WHERE ST_Area(geom)>1
        ORDER BY area_id
    """), {"version": meta["version"], "id": area_id, "detail": area_id is not None,
           "district": district_id}).mappings():
        features.append({"type": "Feature", "id": row["area_id"], "geometry": json.loads(row["geometry"]),
                         "properties": {"id": row["area_id"], "name": row["name"]}})
    if area_id is not None and not features:
        raise FileNotFoundError("未找到该片区")
    return {**meta, "type": "FeatureCollection", "features": features}


def _hold_lock(db, key):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": key})


def _grid_version(db, grid_size, cells, boundary):
    digest = hashlib.sha256(f"land4326/32650/{grid_size}/v1\n".encode())
    for grid_id, feature in sorted(cells.items()):
        digest.update(json.dumps([grid_id, feature["geometry"]], separators=(",", ":")).encode())
    version = digest.hexdigest()
    key = {"grid": version, "areas": boundary}
    _hold_lock(db, f"sd-grids:{version}")

    if db.execute(text("""
        INSERT INTO public.sd_grid_versions(version,grid_size) VALUES (:grid,:size)
        ON CONFLICT DO NOTHING RETURNING version
    """), {"grid": version, "size": grid_size}).scalar_one_or_none():
        features = [{"id": grid_id, "geometry": feature["geometry"]}
                    for grid_id, feature in cells.items()]
        for offset in range(0, len(features), 2000):
            db.execute(text("""
                INSERT INTO public.sd_grids(version,grid_id,geom)
                SELECT :grid, f->>'id', ST_Multi(ST_CollectionExtract(ST_MakeValid(
                       ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(f->'geometry'),4326),32650)),3))
                FROM jsonb_array_elements(CAST(:features AS jsonb)) AS t(f)
            """), {"grid": version, "features": json.dumps(features[offset:offset + 2000])})

    if db.execute(text("""
        INSERT INTO public.sd_area_grid_versions(area_version,grid_version)
        VALUES (:areas,:grid) ON CONFLICT DO NOTHING RETURNING grid_version
    """), key).scalar_one_or_none():
        db.execute(text("""
            WITH intersections AS (
                SELECT a.area_id, g.grid_id, ST_Area(g.geom) AS grid_area,
                       ST_Area(ST_Intersection(a.geom,g.geom)) AS intersection_m2
                FROM public.sd_areas a JOIN public.sd_grids g ON a.geom && g.geom
                WHERE a.version=:areas AND g.version=:grid AND ST_Intersects(a.geom,g.geom)
            ), positive AS (
                SELECT *, sum(intersection_m2) OVER (PARTITION BY grid_id) AS joined_area
                FROM intersections WHERE intersection_m2 > 0 AND grid_area > 0
            )
            INSERT INTO public.sd_area_grids(area_version,grid_version,area_id,grid_id,intersection_m2,weight)
            SELECT :areas,:grid,area_id,grid_id,intersection_m2,
                   intersection_m2 / greatest(grid_area,joined_area)
            FROM positive
        """), key)
    return version


def _station_counts(db, result, version, district_id=0):
    stations = {
        feature["properties"]["id"]: feature["geometry"]["coordinates"]
        for feature in result.get("stations", {}).get("features", [])
        if (feature.get("geometry") or {}).get("type") == "Point"
    }
    return dict(db.execute(text("""
        WITH district AS MATERIALIZED (
            SELECT ST_Transform(ST_MakeValid(geom),32650) geom FROM public.wh_district WHERE id=:district
        ), points AS (
            SELECT ST_Transform(ST_SetSRID(ST_MakePoint((p->>0)::float8,(p->>1)::float8),4326),32650) geom
            FROM jsonb_array_elements(CAST(:points AS jsonb)) AS t(p)
        )
        SELECT assigned.area_id,count(*) FROM points p CROSS JOIN LATERAL (
            SELECT a.area_id FROM public.sd_areas a WHERE a.version=:version AND ST_Covers(a.geom,p.geom)
            ORDER BY a.area_id LIMIT 1
        ) assigned WHERE :district=0 OR EXISTS (SELECT 1 FROM district d WHERE ST_Covers(d.geom,p.geom))
        GROUP BY assigned.area_id
    """), {"version": version, "district": district_id,
           "points": json.dumps(list(stations.values()))}).tuples().all())


def _aggregate(db, result, version, district_id=0):
    parameters = result["parameters"]
    task_district = parameters["district_id"]
    if task_district and district_id and task_district != district_id:
        raise ValueError("当前任务不属于所选行政区")
    scope = district_id or task_district
    cells = {f["properties"]["id"]: f for f in result["geojson"]["features"]
             if f["properties"].get("area_m2", 0) > 0 and f["properties"]["status"] != "water"}
    grid_size = parameters["grid_size"]
    grid_version = _grid_version(db, grid_size, cells, version)
    areas = {area_id: {"id": area_id, "name": name, "stats": empty_stats(),
                       "coverage_blind_gap": 0.0, "capacity_gap": 0.0,
                       "pending_network_demand": 0.0, "missing_network_area_m2": 0.0}
             for area_id, name in db.execute(text("""
                 WITH district AS MATERIALIZED (
                     SELECT ST_Transform(ST_MakeValid(geom),32650) geom FROM public.wh_district WHERE id=:district
                 )
                 SELECT area_id,name FROM public.sd_areas a WHERE version=:version AND
                     (:district=0 OR EXISTS (SELECT 1 FROM district d WHERE ST_Intersects(a.geom,d.geom)
                                              AND ST_Area(ST_Intersection(a.geom,d.geom))>1))
             """), {"version": version, "district": scope})}

    for area_id, grid_id, weight in db.execute(text("""
        WITH district AS MATERIALIZED (
            SELECT ST_Transform(ST_MakeValid(geom),32650) geom FROM public.wh_district WHERE id=:clip
        ), clipped_areas AS MATERIALIZED (
            SELECT a.area_id,ST_Intersection(a.geom,d.geom) geom
            FROM public.sd_areas a JOIN district d ON ST_Intersects(a.geom,d.geom)
            WHERE a.version=:areas
        )
        SELECT w.area_id,w.grid_id,CASE WHEN :clip=0 THEN w.weight ELSE
            LEAST(w.weight,ST_Area(ST_Intersection(a.geom,g.geom))/NULLIF(ST_Area(g.geom),0)) END AS weight
        FROM public.sd_area_grids w
        LEFT JOIN clipped_areas a ON a.area_id=w.area_id
        LEFT JOIN public.sd_grids g ON :clip<>0 AND g.version=w.grid_version AND g.grid_id=w.grid_id
        WHERE w.area_version=:areas AND w.grid_version=:grid
          AND (:clip=0 OR (a.geom IS NOT NULL AND a.geom && g.geom)) ORDER BY w.area_id,w.grid_id
    """), {"areas": version, "grid": grid_version, "clip": scope if not task_district else 0}):
        if area_id not in areas or not weight:
            continue
        area = areas[area_id]
        props = cells[grid_id]["properties"]
        accumulate(area["stats"], props, weight)
        service = props.get("service_status", props["status"])
        if service == "missing_network":
            area["pending_network_demand"] += (props.get("demand") or 0) * weight
            area["missing_network_area_m2"] += props["area_m2"] * weight
        elif service == "no_supply":
            area["coverage_blind_gap"] += (props.get("unmet_demand") or 0) * weight
        elif service == "insufficient":
            area["capacity_gap"] += (props.get("unmet_demand") or 0) * weight

    stations = _station_counts(db, result, version, scope)
    rows = [{**finalize(area.pop("stats")), **area, "station_count": stations.get(area["id"], 0)}
            for area in areas.values()]
    return {"grid_version": grid_version, "grid_size": grid_size, "district_id": scope,
            "task_district_id": task_district,
            "areas": sorted(rows, key=lambda a: (-a["unmet_demand"], a["id"]))}


def area_result(db, task_id, version=None, area_id=None, district_id=0):
    source = RESULT_DIR / f"{task_id}.json"
    state = source.stat()
    source_version = f"v2:{state.st_mtime_ns}:{state.st_size}"
    version = area_version(db, version)["version"]
    key = {"task": task_id, "version": version, "source": source_version, "scope": district_id}
    lookup = text("""
        SELECT payload FROM public.sd_area_results
        WHERE task_id=:task AND area_version=:version AND source_version=:source AND district_scope=:scope
    """)
    payload = db.execute(lookup, key).scalar_one_or_none()
    if payload is None:
        _hold_lock(db, f"sd-area-result:{task_id}:{version}:{district_id}")
        payload = db.execute(lookup, key).scalar_one_or_none()
        if payload is None:
            result = json.loads(source.read_text(encoding="utf-8"))
            payload = {"task_id": task_id, "area_version": version, **_aggregate(db, result, version, district_id)}
            db.execute(text("""
                INSERT INTO public.sd_area_results(task_id,area_version,district_scope,source_version,payload)
                VALUES (:task,:version,:scope,:source,CAST(:payload AS jsonb))
                ON CONFLICT (task_id,area_version,district_scope) DO UPDATE
                  SET source_version=excluded.source_version,payload=excluded.payload
            """), {**key, "payload": json.dumps(payload, ensure_ascii=False, allow_nan=False)})
        db.commit()
    if area_id is not None:
        row = next((a for a in payload["areas"] if a["id"] == area_id), None)
        if row is None:
            raise FileNotFoundError("未找到该片区")
        return {**{k: v for k, v in payload.items() if k != "areas"}, "area": row}
    return payload
