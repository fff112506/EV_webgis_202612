"""Run from backend with python -m app.dynamic.train --cutoff YYYY-MM-DD."""

import argparse
import json
import os
import tempfile
import time
from collections import defaultdict
from dataclasses import asdict

import numpy as np
import pandas as pd
from app.core.database import SessionLocal
from fastapi import HTTPException
from sklearn.model_selection import GroupKFold
from sqlalchemy.exc import SQLAlchemyError

from .data import (
    DAYS,
    GRID,
    SCENES,
    profiles,
    read,
    screen,
    spatial_features,
    spatial_groups,
    station_tree,
)
from .model import Study, diagnostics
from .snapshot import PATH, VERSION, encode


def temporal(stations, rows, cutoff, site_ids, matrices):
    before, a = profiles(rows[rows.day < cutoff])
    after, b = profiles(rows[rows.day >= cutoff])
    ids = sorted(before)
    test = np.array([k for k, i in enumerate(ids) if i in after], dtype=int)
    result = dict(cutoff=str(cutoff.date()), before=a, after=b)
    if not len(test):
        return dict(result, skip="no_common_eligible_sites")
    # Static per-site POI features have no cohort-dependent normalization.
    # Passing the earlier thresholds implies passing the full-period thresholds.
    index = {i: k for k, i in enumerate(site_ids)}
    take = [index[i] for i in ids]
    features = {key: value[take] for key, value in matrices.items()}
    groups = spatial_groups(station_tree(stations, ids))
    study = Study(before, ids, features, groups)
    return dict(
        result,
        **study.validate(
            np.arange(len(ids)), test, np.array([after[ids[k]][0] for k in test])
        ),
    )


def build(raw, stations, orders, cutoff):
    rows, audit = screen(orders, stations)
    samples, a = profiles(rows)
    if not samples:
        raise ValueError("没有满足门槛且覆盖两类日期的站点")
    ids = sorted(samples)
    points, features, groups, coverage = spatial_features(raw, stations, ids)
    holdout = temporal(stations, rows, cutoff, ids, features)
    for radius, info in coverage.items():
        info["diagnostics"] = diagnostics(features[radius, 0.5])
    study = Study(samples, ids, features, groups)
    idx = np.arange(len(ids))
    folds = []
    if len(set(groups)) >= 2:
        for train, test in GroupKFold(
            min(5, len(set(groups))), shuffle=True, random_state=31
        ).split(idx, groups=groups):
            folds.append(study.validate(train, test, study.p[test]))
    districts = {s["id"]: s["district_id"] for s in stations}
    regions = {}
    for d in {districts[i] for i in ids} - {None}:
        test = idx[[districts[i] == d for i in ids]]
        train = idx[~np.isin(groups, groups[test])]
        if len(train):
            regions[str(d)] = study.validate(train, test, study.p[test])
    config, fit, trials = study.select(idx)
    private, private_stats = profiles(rows[rows.tag == "private"])
    common = sorted(set(private) & set(samples))
    private_stats["paired_sites"] = len(common)
    if common:
        private_stats["paired_mae"] = float(
            np.mean([abs(private[i][0] - samples[i][0]) for i in common])
        )
    cells = defaultdict(float)
    for p in points:
        x, y = p.pop("x"), p.pop("y")
        cells[int(x // GRID), int(y // GRID), p["district_id"], p["scene"]] += p[
            "weight"
        ]
    report = dict(
        screening=audit,
        thresholds=a,
        private=private_stats,
        temporal=holdout,
        spatial=folds,
        district=regions,
        inner_trials=trials,
        station_ids=ids,
        groups=groups,
        coverage=coverage,
        profiles=study.p,
        station_orders=study.n,
        observation_days=study.days,
        selected_composition=features[config.radius, config.sigma],
        daily_rates=study.rates,
    )
    meta = dict(
        version=VERSION,
        created=time.time(),
        days=DAYS,
        scenes=SCENES,
        config=asdict(config),
        grid_m=GRID,
        screening=audit,
        thresholds=a,
        groups=len(set(groups)),
        uncovered_by_radius={str(r): info["empty"] for r, info in coverage.items()},
        station_groups_used=len(set(groups[study.n >= config.minimum])),
        period=[str(rows.day.min().date()), str(rows.day.max().date())],
        raw=len(raw),
        effective=len(points),
        **fit,
    )
    original = [
        {
            k: p[k]
            for k in (
                "id",
                "poi_type",
                "keyword",
                "district_id",
                "longitude",
                "latitude",
            )
        }
        for p in raw
    ]
    return dict(
        meta=meta,
        points=points,
        raw=original,
        cells=[[*key, v] for key, v in cells.items()],
    ), report


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(
            encode(data)
            if path.name == "model.json"
            else json.dumps(
                data, ensure_ascii=False, allow_nan=False, default=lambda v: v.tolist()
            ).encode()
        )
    os.replace(f.name, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cutoff", required=True, type=pd.Timestamp)
    args = parser.parse_args()
    try:
        with SessionLocal() as db:
            inputs = read(db)
        model, report = build(*inputs, args.cutoff)
    except SQLAlchemyError:
        raise SystemExit(
            "数据库连接或只读查询失败，请检查配置、权限和字段。未更新模型。"
        ) from None
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except HTTPException as exc:
        raise SystemExit(exc.detail) from None
    save(PATH.with_name("experiment.json"), dict(report, meta=model["meta"]))
    save(PATH, model)
    print(PATH, model["meta"]["config"], model["meta"]["fallback"])


if __name__ == "__main__":
    main()
