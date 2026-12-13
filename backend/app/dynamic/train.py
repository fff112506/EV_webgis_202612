"""Run from backend with python -m app.dynamic.train."""

import argparse
import json
import math
import os
import shutil
import tempfile
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread

from fastapi import HTTPException

from . import cache, data, model, remote
from .snapshot import PATH, VERSION, encode


@contextmanager
def stage(times, number, name):
    label = f"[{number}/7] {name}"
    print(label, "开始", flush=True)
    start = time.perf_counter()
    result = []
    done = Event()

    def heartbeat():
        while not done.wait(15):
            print(label, f"执行中，已用 {time.perf_counter() - start:.0f}s", flush=True)

    worker = Thread(target=heartbeat, daemon=True)
    worker.start()
    try:
        yield result
    except BaseException as exc:
        print(
            label,
            type(exc).__name__,
            f"未完成 {time.perf_counter() - start:.2f}s",
            flush=True,
        )
        raise
    finally:
        done.set()
        worker.join()
    times[name] = round(time.perf_counter() - start, 4)
    print(label, "完成", *result, f"{times[name]:.2f}s", flush=True)


def read_inputs(times, args):
    root = PATH.parent / "cache"
    with stage(times, 1, "校验缓存并读取基础数据") as log:
        m, current = cache.select(root, args)

        def get(table):
            value = cache.acquire(root, m, table, args)
            if not current and not args.csv_dir and table != remote.ORDER:
                save(root / "partial.json", m)
            return value

        raw = get(remote.POI)
        sites = get(remote.SITE)
        log.append(f"POI {len(raw)}，public.charging_station {len(sites)}")
    with stage(times, 2, "读取历史订单聚合") as log:
        try:
            orders = get(remote.ORDER)
        except remote.ReadError:
            if PATH.exists() or (root / "current.json").exists():
                raise
            log.append("首次构建订单不可用，仅生成 M0，不发布不完整缓存")
            orders = None
        if orders is not None:
            log.append(f"聚合行 {len(orders)}，订单 {orders.n.sum()}")
    return raw, sites, orders, m, current


def build(raw, sites, orders, excluded=(), times=None):
    if times is None:
        times = {}
    with stage(times, 3, "清洗并筛选有效样本站点") as log:
        samples, audit, thresholds = {}, {"total": None}, {}
        period = None
        if orders is not None:
            audit = dict(total=0, stations=0)
            if not orders.empty:
                rows, audit = data.screen(orders, sites, excluded)
                samples, thresholds = data.profiles(rows)
                if not rows.empty:
                    period = [str(rows.day.min().date()), str(rows.day.max().date())]
        count = sum(s[2] for s in samples.values())
        log.append(f"有效站 {len(samples)}，有效订单 {count}")
    with stage(times, 4, "构建 POI 空间场景特征") as log:
        points, x, groups = data.spatial_features(raw, sites, sorted(samples))
        cells = defaultdict(float)
        for p in points:
            a, b = p.pop("x"), p.pop("y")
            cells[
                int(a // data.GRID), int(b // data.GRID), p["district_id"], p["scene"]
            ] += p["weight"]
        log.append(f"有效点 {len(points)}，空间组 {len(set(groups))}")
    with stage(times, 5, "检查场景矩阵并拟合时间权重") as log:
        fit = model.fit(samples, x, groups)
        if orders is None:
            fit["fallback"] = "orders_query_failed"
        elif orders.empty:
            fit["fallback"] = "orders_empty"
        log.append(f"{fit['fit_status']}，秩 {fit['diagnostics']['rank']}")
    with stage(times, 6, "检查模型有效性与降级状态") as log:
        if fit["dynamic_supported"] and not model.valid_weights(
            fit["curves"], (4, 2, 24)
        ):
            raise ValueError("时间权重无效，拒绝发布")
        config = dict(
            radius=data.RADIUS,
            sigma=data.SIGMA / data.RADIUS,
            sigma_m=data.SIGMA,
            minimum=data.MINIMUM,
            min_days=data.MIN_DAYS,
            group_m=data.GROUP_DISTANCE,
            hour_step=1,
            ridge=model.RIDGE,
            max_iter=model.MAX_ITER,
            tolerance=model.TOL,
            excluded_stations=sorted(set(excluded)),
            trust=True,
            normalize=True,
        )
        sources = ["public.charging_demand", "public.charging_station"]
        if fit["dynamic_supported"]:
            sources.append("public.charging_order")
        meta = dict(
            version=VERSION,
            created=time.time(),
            days=data.DAYS,
            scenes=data.SCENES,
            config=config,
            grid_m=data.GRID,
            screening=audit,
            thresholds=thresholds,
            groups=len(set(groups)),
            station_groups_used=len(set(groups)),
            stations=len(samples),
            orders=count,
            period=period,
            uncovered_by_radius={str(data.RADIUS): int(sum(x.sum(1) == 0))},
            sources=sources,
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
        # Invalid coordinates must not poison serialization of the raw inventory.
        for point in original:
            for key in ("longitude", "latitude"):
                if point[key] is not None and not math.isfinite(point[key]):
                    point[key] = None
        log.append(f"{fit['model_type']}，降级原因 {fit['fallback'] or '无'}")
    return dict(
        meta=meta,
        points=points,
        raw=original,
        cells=[[*k, v] for k, v in cells.items()],
    )


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        encode(data)
        if path.name == "model.json"
        else json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False,
            default=lambda v: v.tolist(),
            indent=2,
        ).encode()
    )
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(f.name)
    try:
        with f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def publish(result, manifest, times, current, static_only):
    """Stage all outputs before publishing. Commit the API snapshot last."""
    root = PATH.parent / "cache"
    report = PATH.with_name("build.json")
    pointer = root / "current.json"
    update = not current and not static_only
    with tempfile.TemporaryDirectory(dir=PATH.parent) as folder:
        stage_dir = Path(folder)
        with stage(times, 7, "生成模型快照") as log:
            save(stage_dir / PATH.name, result)
            log.append(str(PATH))
        save(
            stage_dir / report.name,
            dict(
                meta=result["meta"], inputs=manifest, seconds=times, snapshot=str(PATH)
            ),
        )
        targets = [report]
        if update:
            save(stage_dir / pointer.name, manifest)
            targets.append(pointer)
        replaced = []
        try:
            for path in targets:
                previous = stage_dir / (path.name + ".old")
                if path.exists():
                    shutil.copyfile(path, previous)
                replaced.append((path, previous))
                os.replace(stage_dir / path.name, path)
            if static_only:
                os.link(stage_dir / PATH.name, PATH)
            else:
                os.replace(stage_dir / PATH.name, PATH)
        except BaseException:
            for path, previous in reversed(replaced):
                if previous.exists():
                    os.replace(previous, path)
                else:
                    path.unlink(missing_ok=True)
            raise
    if update:
        try:
            (root / "partial.json").unlink(missing_ok=True)
        except OSError:
            print("已发布，未能清理续传标记", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exclude-station", type=int, action="append", default=[])
    parser.add_argument("--timeout", type=int, default=180, help="每条 SQL 超时秒数")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--refresh", action="store_true")
    modes.add_argument("--offline", action="store_true")
    modes.add_argument("--csv-dir", type=Path)
    parser.add_argument("--page-size", type=int, default=1000)
    parser.add_argument("--order-days", type=int, default=0)
    parser.add_argument("--read-timeout", type=int, default=600)
    args = parser.parse_args()
    if not (
        1 <= args.page_size <= 10000
        and 0 <= args.order_days <= 3660
        and 1 <= args.read_timeout <= 86400
    ):
        parser.error("分页、日期区间或读取时限超出范围")
    if not 1 <= args.timeout <= 3600:
        parser.error("超时范围为 1 到 3600 秒")
    times = {}
    try:
        raw, sites, orders, manifest, current = read_inputs(times, args)
        result = build(raw, sites, orders, args.exclude_station, times)
        result["meta"]["input_batch"] = manifest["batch"]
        result["meta"]["input_source"] = manifest["source"]
        result["meta"]["station_records"] = len(sites)
        publish(result, manifest, times, current, orders is None)
    except KeyboardInterrupt:
        print("构建已中断", flush=True)
        raise SystemExit(130) from None
    except (cache.CacheError, remote.ReadError) as exc:
        raise SystemExit(str(exc)) from None
    except HTTPException as exc:
        raise SystemExit(f"模型不可用，{exc.detail}") from None
    except (ValueError, ArithmeticError, RuntimeError, TypeError) as exc:
        raise SystemExit(f"构建阶段异常 ({type(exc).__name__})") from None
    except OSError:
        raise SystemExit(
            "CSV、缓存或快照文件操作失败，请检查路径、权限和空间。"
        ) from None


if __name__ == "__main__":
    main()
