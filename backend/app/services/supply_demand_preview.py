"""Smaller geometry for the city map. Saved analysis values remain unchanged."""

import gzip
import json
from pathlib import Path

from shapely import to_geojson
from shapely.geometry import shape


def save_city_preview(result_dir: Path, result):
    task_id = result["task_id"]
    mapped = {**result}
    for layer in ("geojson", "water_geojson"):
        features = []
        for feature in result[layer]["features"]:
            geometry = shape(feature["geometry"]).simplify(.00035, preserve_topology=True)
            features.append({**feature, "geometry": json.loads(to_geojson(geometry, indent=None))})
        mapped[layer] = {**result[layer], "features": features}
    mapped["preview"] = True
    payload = json.dumps({"data": mapped}, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode()
    target = result_dir / f"{task_id}.map.json.gz"
    pending = target.with_suffix(".tmp")
    pending.write_bytes(gzip.compress(payload, compresslevel=4, mtime=0))
    pending.replace(target)

    latest = result_dir / "latest-city.txt"
    pending_latest = latest.with_suffix(".tmp")
    pending_latest.write_text(task_id, encoding="ascii")
    pending_latest.replace(latest)
