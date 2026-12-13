"""Local trusted JSON snapshots, never unpickle model data."""

import json
import time
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException

VERSION = "3.1.1"
PATH = Path(__file__).resolve().parents[2] / ".dynamic-demand" / "model.json"
TTL = 30 * 86400


def encode(data):
    payload = json.dumps(
        data, ensure_ascii=False, allow_nan=False, default=lambda v: v.tolist()
    ).encode()
    return json.dumps(
        {"sha256": sha256(payload).hexdigest(), "model": data},
        ensure_ascii=False,
        allow_nan=False,
        default=lambda v: v.tolist(),
    ).encode()


@lru_cache(maxsize=1)
def load(path, stamp):
    wrapper = json.loads(path.read_bytes())
    data = wrapper["model"]
    body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    if wrapper["sha256"] != sha256(body).hexdigest():
        raise ValueError
    meta = data["meta"]
    if meta["version"] == "3.1.0":
        # Previous snapshots always had real time curves, including global fallback.
        meta.update(
            model_type="M1" if meta["fallback"] else "M2",
            dynamic_supported=True,
            sources=[
                "public.charging_demand",
                "public.charging_station",
                "public.charging_order",
            ],
        )
    elif meta["version"] != VERSION:
        raise ValueError
    return data


def current():
    try:
        data = load(PATH, PATH.stat().st_mtime_ns)
        if time.time() - data["meta"]["created"] > TTL:
            raise HTTPException(503, "动态需求模型过期，请重新训练")
        return data
    except FileNotFoundError:
        raise HTTPException(503, "动态需求模型缺失，请先离线训练") from None
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "动态需求缓存无效，请重新训练") from None
