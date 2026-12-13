"""Bounded read-only PostgreSQL export. Workers exchange files, never credentials."""

import csv
import multiprocessing
import time
from datetime import timedelta

from app.core.database import DATABASE_URL
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

POI = "charging_demand"
SITE = "charging_station"
ORDER = "charging_order"
FIELDS = {
    POI: "id,district_id,poi_type,keyword,poi_name,district,longitude,latitude".split(
        ","
    ),
    SITE: "id,district_id,station_type,internal_station,longitude,latitude".split(","),
    ORDER: "station_id,day,hour,tag,n".split(","),
}
BASE = {
    POI: "SELECT id,district_id,poi_type,keyword,poi_name,district,lng_wgs84 AS longitude,lat_wgs84 AS latitude FROM public.charging_demand",
    SITE: "SELECT id,district_id,station_type,internal_station,wgs84_lng AS longitude,wgs84_lat AS latitude FROM public.charging_station",
}

# Aggregate on the server. Preserve counts for mutually exclusive rejection reasons.
ORDERS = """
WITH tagged AS (
 SELECT station_id, charge_beg_time::date AS day,
 extract(hour from charge_beg_time)::int AS hour,
 CASE WHEN station_id IS NULL THEN 'missing_id'
 WHEN charge_beg_time IS NULL THEN 'missing_time'
 WHEN trim(car_type::text) IN ('公交','公交车','公交汽车') OR
      trim(car_purpose::text) IN ('公交','公交车','公交运营') THEN 'bus'
 WHEN trim(car_purpose::text) IN ('私家车','私家') THEN 'private'
 ELSE 'other' END AS tag
 FROM public.charging_order {predicate}
)
SELECT station_id,day,hour,tag,count(*) AS n FROM tagged GROUP BY 1,2,3,4
"""


class ReadError(RuntimeError):
    pass


def base_rows(db, table, size):
    total = db.execute(text(f"SELECT count(*) FROM public.{table}")).scalar_one()
    last = None
    count = 0
    while count < total:
        start = time.monotonic()
        sql = (
            BASE[table]
            + (" WHERE id > :last" if last is not None else "")
            + " ORDER BY id"
        )
        if table == POI:
            sql += " LIMIT :size"
        batch = db.execute(text(sql), {"last": last, "size": size}).all()
        if not batch:
            raise ReadError("分页缺失")
        for row in batch:
            if row[0] is None or (last is not None and row[0] <= last):
                raise ReadError("ID 为空、重复或乱序")
            last = row[0]
            yield row
        count += len(batch)
        print(
            f"{table} 本批 {len(batch)}，累计 {count}/{total}，{time.monotonic() - start:.2f}s",
            flush=True,
        )
    if count != total:
        raise ReadError("分页总数不一致")


def windows(db, days):
    if not days:
        yield "", {}
        return
    lo, hi = db.execute(
        text(
            "SELECT min(charge_beg_time)::date,max(charge_beg_time)::date FROM public.charging_order"
        )
    ).one()
    while lo is not None and lo <= hi:
        end = lo + timedelta(days=days)
        yield (
            "WHERE charge_beg_time >= :lo AND charge_beg_time < :end",
            dict(lo=lo, end=end),
        )
        lo = end
    yield "WHERE charge_beg_time IS NULL", {}


def order_rows(db, days):
    total = 0
    for predicate, params in windows(db, days):
        start = time.monotonic()
        print("开始订单聚合", params or predicate or "全期", flush=True)
        query = text(ORDERS.format(predicate=predicate)).execution_options(
            stream_results=True, yield_per=10000
        )
        with db.execute(query, params) as result:
            for batch in result.partitions(10000):
                yield from batch
                total += len(batch)
                print(
                    f"订单聚合累计 {total} 行，当前区间 {time.monotonic() - start:.2f}s",
                    flush=True,
                )


def export(table, path, args):
    phase = "数据库连接"
    engine = create_engine(
        DATABASE_URL,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": 10,
            "options": f"-c statement_timeout={args.timeout * 1000}",
        },
    )
    try:
        with engine.connect() as db:
            db.execute(
                text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            )
            db.execute(text("SET LOCAL TIME ZONE 'Asia/Shanghai'"))
            phase = "SQL执行或数据传输"
            with path.open("w", encoding="utf8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(FIELDS[table])
                writer.writerows(
                    order_rows(db, args.order_days)
                    if table == ORDER
                    else base_rows(db, table, args.page_size)
                )
    except SQLAlchemyError as exc:
        code = getattr(getattr(exc, "orig", None), "pgcode", None)
        if code == "57014":
            phase = "SQL超时或取消"
        elif phase != "数据库连接":
            phase = "数据传输" if exc.connection_invalidated or not code else "SQL执行"
        raise ReadError(f"{phase}失败 ({type(exc).__name__})") from None
    finally:
        engine.dispose()


def worker(table, path, args, send):
    try:
        export(table, path, args)
        send.send(None)
    except ReadError as exc:
        send.send(str(exc))
    except Exception as exc:
        send.send("读取进程异常 " + type(exc).__name__)
    finally:
        send.close()


def download(table, path, args):
    ctx = multiprocessing.get_context("spawn")
    for attempt in range(2):
        receive, send = ctx.Pipe(duplex=False)
        proc = ctx.Process(target=worker, args=(table, path, args, send))
        proc.start()
        send.close()
        deadline = time.monotonic() + args.read_timeout
        try:
            while proc.is_alive() and time.monotonic() < deadline:
                proc.join(0.2)
            if proc.is_alive():
                error = "独立读取进程总超时"
            elif proc.exitcode:
                error = "读取进程异常退出"
            else:
                try:
                    error = receive.recv()
                    if error is None:
                        return
                except EOFError:
                    error = "读取进程未确认完成"
        finally:
            if proc.is_alive():
                proc.terminate()
                proc.join(2)
                if proc.is_alive():
                    proc.kill()
                    proc.join(2)
            receive.close()
        print(f"{table} 第 {attempt + 1} 次读取失败，{error}", flush=True)
    raise ReadError(f"{table} {error}")
