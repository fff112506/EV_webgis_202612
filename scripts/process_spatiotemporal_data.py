#!/usr/bin/env python
"""Build cleaned and aggregated data for the spatiotemporal evolution page."""

from __future__ import annotations

import argparse
import calendar as month_calendar
import hashlib
import json
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ALL = "\u5168\u90e8"
WORKDAY = "\u5de5\u4f5c\u65e5"
WEEKEND = "\u5468\u672b"
HOLIDAY = "\u8282\u5047\u65e5"
NORMAL_WORKDAY = "\u666e\u901a\u5de5\u4f5c\u65e5"
MAKEUP_WORKDAY = "\u8c03\u4f11\u5de5\u4f5c\u65e5"
NORMAL_WEEKEND = "\u666e\u901a\u5468\u672b"
LEGAL_HOLIDAY = "\u6cd5\u5b9a\u8282\u5047\u65e5"
UNKNOWN = "\u672a\u77e5"

FAST = "\u5feb\u5145"
SLOW = "\u6162\u5145"
SUPER = "\u8d85\u5145"
VALID_POWER_TYPES = {FAST, SLOW, SUPER}

ADMINISTRATIVE_DISTRICTS = {
    "cfc536ce2f254aba9607692e123cb97d": "\u8521\u7538\u533a",
    "e7ef47d64bc54a3aa101cdc789149dca": "\u6b66\u660c\u533a",
    "b497fa4c86684f179240bbd66d0fc065": "\u6c5f\u6c49\u533a",
    "7454bc0bb60d496bb3d130d91fb8d048": "\u6c5f\u5cb8\u533a",
    "ff76a79abf144690a4f92f82a21290a1": "\u9752\u5c71\u533a",
    "1eb6539e221745ddb22c03d3eabd402f": "\u9102\u5dde\u845b\u5e97",
}

WEEKDAY_NAMES = [
    "\u5468\u4e00",
    "\u5468\u4e8c",
    "\u5468\u4e09",
    "\u5468\u56db",
    "\u5468\u4e94",
    "\u5468\u516d",
    "\u5468\u65e5",
]

HOLIDAYS = {
    # 2023
    "2023-01-01": "\u5143\u65e6",
    "2023-01-02": "\u5143\u65e6",
    **{f"2023-01-{day:02d}": "\u6625\u8282" for day in range(21, 28)},
    "2023-04-05": "\u6e05\u660e\u8282",
    **{f"2023-04-{day:02d}": "\u52b3\u52a8\u8282" for day in range(29, 31)},
    **{f"2023-05-{day:02d}": "\u52b3\u52a8\u8282" for day in range(1, 4)},
    **{f"2023-06-{day:02d}": "\u7aef\u5348\u8282" for day in range(22, 25)},
    "2023-09-29": "\u4e2d\u79cb\u8282",
    "2023-09-30": "\u56fd\u5e86\u8282",
    **{f"2023-10-{day:02d}": "\u56fd\u5e86\u8282" for day in range(1, 7)},
    # 2024
    "2024-01-01": "\u5143\u65e6",
    **{f"2024-02-{day:02d}": "\u6625\u8282" for day in range(10, 18)},
    **{f"2024-04-{day:02d}": "\u6e05\u660e\u8282" for day in range(4, 7)},
    **{f"2024-05-{day:02d}": "\u52b3\u52a8\u8282" for day in range(1, 6)},
    **{f"2024-06-{day:02d}": "\u7aef\u5348\u8282" for day in range(8, 11)},
    **{f"2024-09-{day:02d}": "\u4e2d\u79cb\u8282" for day in range(15, 18)},
    **{f"2024-10-{day:02d}": "\u56fd\u5e86\u8282" for day in range(1, 8)},
    # 2025 (the source data currently ends in July)
    "2025-01-01": "\u5143\u65e6",
    **{f"2025-01-{day:02d}": "\u6625\u8282" for day in range(28, 32)},
    **{f"2025-02-{day:02d}": "\u6625\u8282" for day in range(1, 5)},
    **{f"2025-04-{day:02d}": "\u6e05\u660e\u8282" for day in range(4, 7)},
    **{f"2025-05-{day:02d}": "\u52b3\u52a8\u8282" for day in range(1, 6)},
    "2025-05-31": "\u7aef\u5348\u8282",
    "2025-06-01": "\u7aef\u5348\u8282",
    "2025-06-02": "\u7aef\u5348\u8282",
}

MAKEUP_WORKDAYS = {
    "2023-01-28",
    "2023-01-29",
    "2023-04-23",
    "2023-05-06",
    "2023-06-25",
    "2023-10-07",
    "2023-10-08",
    "2024-02-04",
    "2024-02-18",
    "2024-04-07",
    "2024-04-28",
    "2024-05-11",
    "2024-09-14",
    "2024-09-29",
    "2024-10-12",
    "2025-01-26",
    "2025-02-08",
    "2025-04-27",
}


def parse_args() -> argparse.Namespace:
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--orders-dir",
        type=Path,
        default=repo / "202301-202507" / "202301-202507",
    )
    parser.add_argument(
        "--stations",
        type=Path,
        default=repo / "t_charge_station_wgs84(3).csv",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=repo / "processed_spatiotemporal_data",
    )
    parser.add_argument(
        "--frontend-output",
        type=Path,
        default=repo / "frontend" / "public" / "data" / "spatiotemporal",
    )
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def normalize_station_id(series: pd.Series) -> pd.Series:
    return (
        series.fillna("").astype(str).str.strip().str.replace(r"\.0+$", "", regex=True)
    )


def name_station_key(name: str) -> str:
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]
    return f"NAME_{digest}"


def build_calendar(start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    dates = pd.date_range(start.normalize(), end.normalize(), freq="D")
    frame = pd.DataFrame({"date": dates})
    iso = frame["date"].dt.strftime("%Y-%m-%d")
    frame["year"] = frame["date"].dt.year
    frame["quarter"] = frame["date"].dt.quarter
    frame["month"] = frame["date"].dt.strftime("%Y-%m")
    frame["weekday_number"] = frame["date"].dt.weekday + 1
    frame["weekday_name"] = frame["date"].dt.weekday.map(dict(enumerate(WEEKDAY_NAMES)))
    frame["holiday_name"] = iso.map(HOLIDAYS).fillna("")
    frame["is_holiday"] = iso.isin(HOLIDAYS)
    frame["is_makeup_workday"] = iso.isin(MAKEUP_WORKDAYS)
    is_weekend = frame["date"].dt.weekday >= 5
    frame["is_workday"] = frame["is_makeup_workday"] | (
        ~is_weekend & ~frame["is_holiday"]
    )
    frame["day_type"] = np.select(
        [
            frame["is_holiday"],
            frame["is_makeup_workday"],
            is_weekend,
        ],
        [LEGAL_HOLIDAY, MAKEUP_WORKDAY, NORMAL_WEEKEND],
        default=NORMAL_WORKDAY,
    )
    frame["calendar_group"] = np.select(
        [frame["is_holiday"], frame["is_workday"]],
        [HOLIDAY, WORKDAY],
        default=WEEKEND,
    )
    return frame


def load_station_source(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    frame["station_id"] = normalize_station_id(frame["id"])
    frame["station_name"] = frame["station_name"].str.strip()
    frame["station_key"] = "ID_" + frame["station_id"]
    frame["wgs84_lat"] = pd.to_numeric(frame["wgs84_lat"], errors="coerce")
    frame["wgs84_lng"] = pd.to_numeric(frame["wgs84_lng"], errors="coerce")
    frame["park_nums"] = pd.to_numeric(frame["park_nums"], errors="coerce")
    frame["has_coord"] = frame["wgs84_lat"].notna() & frame["wgs84_lng"].notna()
    frame["district"] = (
        frame["station_region_id"].map(ADMINISTRATIVE_DISTRICTS).fillna(UNKNOWN)
    )
    frame["source"] = "station_coordinate_source"
    frame["capacity_basis"] = "park_nums_current_snapshot"
    return frame[
        [
            "station_key",
            "station_id",
            "station_name",
            "wgs84_lat",
            "wgs84_lng",
            "station_address",
            "district",
            "park_nums",
            "status",
            "station_status",
            "is_deleted",
            "has_coord",
            "source",
            "capacity_basis",
        ]
    ].rename(columns={"status": "current_status"})


def add_quality_flag(
    status: np.ndarray, mask: pd.Series | np.ndarray, flag: str
) -> None:
    mask_array = np.asarray(mask, dtype=bool)
    current = status[mask_array]
    status[mask_array] = np.where(current == "ok", flag, current + "|" + flag)


def clean_month(
    raw: pd.DataFrame,
    station_by_id: pd.DataFrame,
    station_by_name: pd.DataFrame,
    calendar_by_date: pd.DataFrame,
) -> pd.DataFrame:
    frame = raw.copy()
    frame["station_id_clean"] = normalize_station_id(frame["station_id"])
    frame["station_name"] = frame["station_name"].str.strip()

    id_key = frame["station_id_clean"].map(station_by_id["station_key"])
    name_key = frame["station_name"].map(station_by_name["station_key"])
    missing_key = frame["station_name"].map(name_station_key)
    frame["station_key"] = id_key.fillna(name_key).fillna(missing_key)

    frame["charge_beg_time"] = pd.to_datetime(
        frame["charge_beg_time"], format="mixed", errors="coerce"
    )
    raw_end = pd.to_datetime(frame["charge_end_time"], format="mixed", errors="coerce")
    reported_seconds = pd.to_numeric(frame["charge_time"], errors="coerce")
    reported_end = frame["charge_beg_time"] + pd.to_timedelta(
        reported_seconds, unit="s"
    )

    invalid_raw_end = raw_end.isna() | (raw_end <= frame["charge_beg_time"])
    can_impute_end = (
        invalid_raw_end & reported_seconds.gt(0) & frame["charge_beg_time"].notna()
    )
    clean_end = raw_end.copy()
    clean_end.loc[can_impute_end] = reported_end.loc[can_impute_end]
    observed_seconds = (clean_end - frame["charge_beg_time"]).dt.total_seconds()

    duration_seconds = observed_seconds.where(observed_seconds.gt(0), reported_seconds)
    duration_source = np.where(
        observed_seconds.gt(0),
        "start_end",
        np.where(reported_seconds.gt(0), "reported", "invalid"),
    )
    frame["charge_end_time_clean"] = clean_end
    frame["duration_seconds"] = duration_seconds
    frame["duration_minutes"] = duration_seconds / 60.0
    frame["duration_source"] = duration_source
    frame["end_time_imputed"] = can_impute_end
    frame["duration_outlier"] = duration_seconds.gt(24 * 3600)
    frame["occupancy_eligible"] = (
        frame["charge_beg_time"].notna()
        & frame["charge_end_time_clean"].notna()
        & duration_seconds.gt(0)
        & duration_seconds.le(24 * 3600)
    )

    frame["equipment_power_type_raw"] = frame["equipment_power_type"].str.strip()
    frame["power_type_clean"] = frame["equipment_power_type_raw"].where(
        frame["equipment_power_type_raw"].isin(VALID_POWER_TYPES), UNKNOWN
    )

    numeric_columns = [
        "charge_degrees",
        "order_amount",
        "elec_amount",
        "serv_amount",
    ]
    for column in numeric_columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    frame["start_date"] = frame["charge_beg_time"].dt.normalize()
    frame["start_hour"] = frame["charge_beg_time"].dt.hour.astype("Int64")
    for column in [
        "year",
        "quarter",
        "month",
        "weekday_number",
        "weekday_name",
        "holiday_name",
        "is_holiday",
        "is_makeup_workday",
        "is_workday",
        "day_type",
        "calendar_group",
    ]:
        frame[column] = frame["start_date"].map(calendar_by_date[column])

    duration_bins = [-np.inf, 0, 30, 60, 120, 1440, np.inf]
    duration_labels = [
        "invalid",
        "<30min",
        "30-60min",
        "60-120min",
        "120-1440min",
        ">1440min_anomaly",
    ]
    frame["duration_bucket"] = pd.cut(
        frame["duration_minutes"],
        bins=duration_bins,
        labels=duration_labels,
        right=False,
    ).astype(str)
    frame.loc[
        frame["duration_minutes"].isna() | frame["duration_minutes"].le(0),
        "duration_bucket",
    ] = "invalid"

    station_meta = station_by_id.set_index("station_key")
    for column in [
        "wgs84_lat",
        "wgs84_lng",
        "station_address",
        "park_nums",
        "current_status",
        "station_status",
    ]:
        frame[column] = frame["station_key"].map(station_meta[column])
    frame["has_coord"] = frame["wgs84_lat"].notna() & frame["wgs84_lng"].notna()

    quality = np.full(len(frame), "ok", dtype=object)
    add_quality_flag(quality, frame["station_id_clean"].eq(""), "missing_station_id")
    add_quality_flag(quality, ~frame["has_coord"], "missing_station_coord")
    add_quality_flag(quality, frame["end_time_imputed"], "end_time_imputed")
    add_quality_flag(quality, ~duration_seconds.gt(0), "invalid_duration")
    add_quality_flag(quality, frame["duration_outlier"], "duration_over_24h")
    add_quality_flag(
        quality, frame["power_type_clean"].eq(UNKNOWN), "unknown_power_type"
    )
    frame["data_quality_status"] = quality
    return frame


def build_station_hour(
    frame: pd.DataFrame, calendar_by_date: pd.DataFrame
) -> pd.DataFrame:
    start_source = frame[frame["charge_beg_time"].notna()].copy()
    start_source["hour_start"] = start_source["charge_beg_time"].dt.floor("h")
    starts = start_source.groupby(
        ["station_key", "hour_start", "power_type_clean"], observed=True, as_index=False
    ).agg(
        started_orders=("order_no", "size"),
        started_energy_kwh=("charge_degrees", "sum"),
    )

    valid = frame.loc[
        frame["occupancy_eligible"],
        [
            "station_key",
            "power_type_clean",
            "charge_beg_time",
            "charge_end_time_clean",
        ],
    ].reset_index(drop=True)

    if valid.empty:
        occupied = pd.DataFrame(
            columns=[
                "station_key",
                "hour_start",
                "power_type_clean",
                "occupied_minutes",
            ]
        )
    else:
        first_hour = valid["charge_beg_time"].dt.floor("h")
        last_hour = (
            valid["charge_end_time_clean"] - pd.Timedelta(nanoseconds=1)
        ).dt.floor("h")
        hour_count = ((last_hour - first_hour) / pd.Timedelta(hours=1)).astype(int) + 1
        counts = hour_count.to_numpy()
        repeated_index = np.repeat(np.arange(len(valid)), counts)
        starts_at = np.repeat(np.cumsum(counts) - counts, counts)
        offsets = np.arange(counts.sum()) - starts_at

        bucket_start = np.repeat(first_hour.to_numpy(dtype="datetime64[ns]"), counts)
        bucket_start = bucket_start + offsets.astype("timedelta64[h]")
        bucket_end = bucket_start + np.timedelta64(1, "h")
        session_start = np.repeat(
            valid["charge_beg_time"].to_numpy(dtype="datetime64[ns]"), counts
        )
        session_end = np.repeat(
            valid["charge_end_time_clean"].to_numpy(dtype="datetime64[ns]"), counts
        )
        overlap_start = np.maximum(session_start, bucket_start)
        overlap_end = np.minimum(session_end, bucket_end)
        occupied_minutes = (overlap_end - overlap_start) / np.timedelta64(1, "m")

        segments = pd.DataFrame(
            {
                "station_key": valid["station_key"].to_numpy()[repeated_index],
                "hour_start": bucket_start,
                "power_type_clean": valid["power_type_clean"].to_numpy()[
                    repeated_index
                ],
                "occupied_minutes": occupied_minutes,
            }
        )
        occupied = segments.groupby(
            ["station_key", "hour_start", "power_type_clean"],
            observed=True,
            as_index=False,
        )["occupied_minutes"].sum()

    hourly = starts.merge(
        occupied,
        on=["station_key", "hour_start", "power_type_clean"],
        how="outer",
    )
    for column in ["started_orders", "started_energy_kwh", "occupied_minutes"]:
        hourly[column] = hourly[column].fillna(0)
    hourly["date"] = hourly["hour_start"].dt.normalize()
    hourly["hour"] = hourly["hour_start"].dt.hour
    for column in [
        "year",
        "month",
        "weekday_number",
        "weekday_name",
        "day_type",
        "calendar_group",
    ]:
        hourly[column] = hourly["date"].map(calendar_by_date[column])
    hourly["avg_active_sessions"] = hourly["occupied_minutes"] / 60.0
    return hourly


def build_hourly_grid(
    daily_hour_base: pd.DataFrame,
    calendar_frame: pd.DataFrame,
) -> pd.DataFrame:
    power_values = [FAST, SLOW, SUPER, UNKNOWN]
    totals = (
        daily_hour_base.groupby(["date", "hour"], as_index=False)[
            ["started_orders", "started_energy_kwh", "occupied_minutes"]
        ]
        .sum()
        .assign(power_scope=ALL)
    )
    detailed = daily_hour_base.rename(columns={"power_type_clean": "power_scope"})
    values = pd.concat([detailed, totals], ignore_index=True)

    grid = pd.MultiIndex.from_product(
        [calendar_frame["date"], range(24), power_values + [ALL]],
        names=["date", "hour", "power_scope"],
    ).to_frame(index=False)
    grid = grid.merge(values, on=["date", "hour", "power_scope"], how="left")
    for column in ["started_orders", "started_energy_kwh", "occupied_minutes"]:
        grid[column] = grid[column].fillna(0)
    grid = grid.merge(
        calendar_frame[
            [
                "date",
                "year",
                "month",
                "weekday_number",
                "weekday_name",
                "day_type",
                "calendar_group",
            ]
        ],
        on="date",
        how="left",
    )
    grid["avg_active_sessions"] = grid["occupied_minutes"] / 60.0
    return grid


def build_hour_profiles(grid: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    profiles = []
    heatmaps = []
    for collapse_year in (False, True):
        for collapse_day in (False, True):
            scoped = grid.copy()
            scoped["year_scope"] = ALL if collapse_year else scoped["year"].astype(str)
            scoped["calendar_scope"] = ALL if collapse_day else scoped["calendar_group"]
            profile = scoped.groupby(
                ["year_scope", "calendar_scope", "power_scope", "hour"],
                as_index=False,
            ).agg(
                days_observed=("date", "nunique"),
                total_started_orders=("started_orders", "sum"),
                avg_started_orders_per_day=("started_orders", "mean"),
                avg_started_energy_kwh_per_day=("started_energy_kwh", "mean"),
                avg_occupied_minutes_per_day=("occupied_minutes", "mean"),
                avg_active_sessions=("avg_active_sessions", "mean"),
                max_active_sessions=("avg_active_sessions", "max"),
            )
            profiles.append(profile)

            heatmap = scoped.groupby(
                [
                    "year_scope",
                    "calendar_scope",
                    "power_scope",
                    "weekday_number",
                    "weekday_name",
                    "hour",
                ],
                as_index=False,
            ).agg(
                days_observed=("date", "nunique"),
                avg_started_orders=("started_orders", "mean"),
                avg_started_energy_kwh=("started_energy_kwh", "mean"),
                avg_occupied_minutes=("occupied_minutes", "mean"),
                avg_active_sessions=("avg_active_sessions", "mean"),
            )
            heatmaps.append(heatmap)
    return pd.concat(profiles, ignore_index=True), pd.concat(
        heatmaps, ignore_index=True
    )


def build_kpis(grid: pd.DataFrame, hour_profile: pd.DataFrame) -> pd.DataFrame:
    daily = grid.groupby(
        ["date", "year", "calendar_group", "power_scope"], as_index=False
    )[["started_orders", "started_energy_kwh", "occupied_minutes"]].sum()
    outputs = []
    for collapse_year in (False, True):
        for collapse_day in (False, True):
            scoped = daily.copy()
            scoped["year_scope"] = ALL if collapse_year else scoped["year"].astype(str)
            scoped["calendar_scope"] = ALL if collapse_day else scoped["calendar_group"]
            summary = scoped.groupby(
                ["year_scope", "calendar_scope", "power_scope"], as_index=False
            ).agg(
                days_observed=("date", "nunique"),
                total_orders=("started_orders", "sum"),
                total_energy_kwh=("started_energy_kwh", "sum"),
                avg_daily_orders=("started_orders", "mean"),
                avg_daily_energy_kwh=("started_energy_kwh", "mean"),
                avg_daily_occupied_hours=(
                    "occupied_minutes",
                    lambda x: x.mean() / 60.0,
                ),
            )
            outputs.append(summary)
    kpis = pd.concat(outputs, ignore_index=True)
    peak = (
        hour_profile.sort_values(
            [
                "year_scope",
                "calendar_scope",
                "power_scope",
                "avg_active_sessions",
                "hour",
            ],
            ascending=[True, True, True, False, True],
        )
        .drop_duplicates(["year_scope", "calendar_scope", "power_scope"])[
            [
                "year_scope",
                "calendar_scope",
                "power_scope",
                "hour",
                "avg_active_sessions",
            ]
        ]
        .rename(
            columns={
                "hour": "peak_hour",
                "avg_active_sessions": "peak_avg_active_sessions",
            }
        )
    )
    return kpis.merge(
        peak, on=["year_scope", "calendar_scope", "power_scope"], how="left"
    )


def cube_rollup(
    base: pd.DataFrame,
    value_columns: list[str],
    extra_group_columns: list[str],
) -> pd.DataFrame:
    outputs = []
    for collapse_year in (False, True):
        for collapse_day in (False, True):
            for collapse_power in (False, True):
                scoped = base.copy()
                scoped["year_scope"] = (
                    ALL if collapse_year else scoped["year"].astype(str)
                )
                scoped["calendar_scope"] = (
                    ALL if collapse_day else scoped["calendar_group"]
                )
                scoped["power_scope"] = (
                    ALL if collapse_power else scoped["power_type_clean"]
                )
                grouped = scoped.groupby(
                    ["year_scope", "calendar_scope", "power_scope"]
                    + extra_group_columns,
                    as_index=False,
                )[value_columns].sum()
                outputs.append(grouped)
    return pd.concat(outputs, ignore_index=True)


def write_readme(output: Path, metrics: dict[str, object]) -> None:
    text = f"""# \u65f6\u7a7a\u6f14\u5316\u9875\u9762\u5904\u7406\u6570\u636e

\u751f\u6210\u65f6\u95f4: {metrics["generated_at"]}  
\u8ba2\u5355\u603b\u6570: {metrics["total_orders"]:,}  
\u5750\u6807\u5339\u914d\u8ba2\u5355: {metrics["orders_with_coord"]:,}  
\u5f85\u8865\u5750\u6807\u8ba2\u5355: {metrics["orders_without_coord"]:,}

## \u76ee\u5f55

- `clean_orders/`: \u6309\u6708\u6e05\u6d17\u540e\u7684\u8ba2\u5355\u660e\u7ec6\uff0c`csv.gz`\u3002\u5df2\u79fb\u9664\u5ba2\u6237\u6807\u8bc6\u5b57\u6bb5\u3002
- `station_hourly/`: \u6309\u6708\u7684\u7ad9\u70b9-\u5c0f\u65f6-\u5145\u7535\u7c7b\u578b\u4e8b\u5b9e\u8868\uff0c`csv.gz`\u3002
- `dimensions/`: \u7ad9\u70b9\u548c\u65e5\u5386\u7ef4\u5ea6\u8868\u3002
- `aggregates/`: PDF \u4e2d KPI\u300124 \u5c0f\u65f6\u66f2\u7ebf\u30017x24 \u70ed\u529b\u56fe\u3001\u6708\u5ea6\u8d8b\u52bf\u548c\u65f6\u957f\u5206\u5e03\u53ef\u76f4\u63a5\u4f7f\u7528\u7684 CSV\u3002
- `quality/`: \u5f02\u5e38\u8ba2\u5355\u3001\u672a\u5339\u914d\u7ad9\u70b9\u548c\u8d28\u91cf\u6c47\u603b\u3002
- `processing_manifest.json`: \u8f93\u5165\u6587\u4ef6\u3001\u884c\u6570\u548c\u5904\u7406\u53e3\u5f84\u3002

## \u6838\u5fc3\u53e3\u5f84

- \u8de8\u5c0f\u65f6\u8ba2\u5355\u6309\u4e0e\u6bcf\u4e2a\u6574\u70b9\u5c0f\u65f6\u7684\u5b9e\u9645\u91cd\u53e0\u5206\u949f\u62c6\u5206\u3002
- `avg_active_sessions = occupied_minutes / 60`\u3002
- `parking_utilization_estimate` \u4ec5\u4f7f\u7528\u5f53\u524d `park_nums` \u4f30\u7b97\uff0c\u4e0d\u7b49\u540c\u4e8e\u5df2\u6838\u5b9e\u7684\u5145\u7535\u67aa\u5229\u7528\u7387\u3002
- \u8d85\u8fc7 24 \u5c0f\u65f6\u7684\u8ba2\u5355\u4fdd\u7559\u5728\u6e05\u6d17\u660e\u7ec6\u548c\u5f02\u5e38\u62a5\u544a\u4e2d\uff0c\u4e0d\u8fdb\u5165\u5e38\u89c4\u5c0f\u65f6\u5360\u7528\u805a\u5408\u3002
- \u8c03\u4f11\u4e0a\u73ed\u65e5\u5f52\u5165\u5de5\u4f5c\u65e5\uff0c\u6cd5\u5b9a\u5047\u65e5\u4f18\u5148\u4e8e\u5468\u672b\u5224\u5b9a\u3002
- 2025-07 \u662f\u4e0d\u5b8c\u6574\u6708\uff0c\u8d8b\u52bf\u5bf9\u6bd4\u5e94\u4f18\u5148\u4f7f\u7528\u65e5\u5747\u6216\u6bcf\u7ad9\u6bcf\u65e5\u6307\u6807\u3002
"""
    (output / "README.md").write_text(text, encoding="utf-8")


def main() -> None:
    args = parse_args()
    order_files = sorted(args.orders_dir.glob("*.csv"))
    if not order_files:
        raise FileNotFoundError(f"No CSV files found in {args.orders_dir}")
    if not args.stations.exists():
        raise FileNotFoundError(args.stations)
    if args.output.exists() and not args.overwrite:
        raise FileExistsError(f"Output already exists: {args.output}; use --overwrite")

    staging = args.output.with_name(args.output.name + ".tmp")
    if staging.exists():
        shutil.rmtree(staging)
    for directory in [
        staging / "clean_orders",
        staging / "station_hourly",
        staging / "dimensions",
        staging / "aggregates",
        staging / "quality",
    ]:
        directory.mkdir(parents=True, exist_ok=True)

    station_source = load_station_source(args.stations)
    station_by_id = station_source.set_index("station_id", drop=False)
    station_by_name = station_source.set_index("station_name", drop=False)

    first_start = None
    last_start = None
    for path in (order_files[0], order_files[-1]):
        sample = pd.read_csv(
            path,
            encoding="utf-8-sig",
            dtype=str,
            keep_default_na=False,
            usecols=["charge_beg_time"],
        )
        parsed = pd.to_datetime(
            sample["charge_beg_time"], format="mixed", errors="coerce"
        )
        first_start = (
            parsed.min() if first_start is None else min(first_start, parsed.min())
        )
        last_start = (
            parsed.max() if last_start is None else max(last_start, parsed.max())
        )
    calendar_frame = build_calendar(first_start, last_start)
    calendar_by_date = calendar_frame.set_index("date")
    calendar_frame.to_csv(
        staging / "dimensions" / "dim_calendar.csv", index=False, encoding="utf-8-sig"
    )

    total_orders = 0
    seen_orders: set[str] = set()
    duplicate_orders = 0
    quality_counts: Counter[str] = Counter()
    unmatched_parts = []
    anomaly_parts = []
    station_month_parts = []
    monthly_parts = []
    monthly_detail_parts = []
    duration_parts = []
    daily_hour_parts = []
    output_files = []

    gzip_options = {"method": "gzip", "compresslevel": 5}

    for index, path in enumerate(order_files, start=1):
        print(f"[{index:02d}/{len(order_files)}] Processing {path.name}", flush=True)
        raw = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        frame = clean_month(raw, station_by_id, station_by_name, calendar_by_date)
        total_orders += len(frame)

        orders = frame["order_no"].astype(str)
        duplicate_orders += int(orders.duplicated().sum())
        current_orders = set(orders)
        duplicate_orders += len(current_orders & seen_orders)
        seen_orders.update(current_orders)

        for status, count in frame["data_quality_status"].value_counts().items():
            quality_counts[str(status)] += int(count)

        output_columns = [
            "order_no",
            "station_key",
            "station_id_clean",
            "station_name",
            "wgs84_lat",
            "wgs84_lng",
            "station_address",
            "park_nums",
            "has_coord",
            "current_status",
            "station_status",
            "charge_degrees",
            "order_amount",
            "elec_amount",
            "serv_amount",
            "equipment_power_type_raw",
            "power_type_clean",
            "charge_beg_time",
            "charge_end_time_clean",
            "duration_seconds",
            "duration_minutes",
            "duration_source",
            "duration_bucket",
            "end_time_imputed",
            "duration_outlier",
            "occupancy_eligible",
            "start_date",
            "year",
            "quarter",
            "month",
            "start_hour",
            "weekday_number",
            "weekday_name",
            "day_type",
            "calendar_group",
            "holiday_name",
            "car_type",
            "car_purpose",
            "failed_reason",
            "data_quality_status",
        ]
        clean_path = staging / "clean_orders" / f"{path.stem}_clean.csv.gz"
        frame[output_columns].to_csv(
            clean_path,
            index=False,
            encoding="utf-8-sig",
            compression=gzip_options,
            float_format="%.6f",
        )
        output_files.append(clean_path)

        anomalous = frame[frame["data_quality_status"].ne("ok")][
            [
                "order_no",
                "station_key",
                "station_id_clean",
                "station_name",
                "charge_beg_time",
                "charge_end_time_clean",
                "duration_minutes",
                "equipment_power_type_raw",
                "power_type_clean",
                "has_coord",
                "data_quality_status",
            ]
        ]
        anomaly_parts.append(anomalous)

        unmatched = (
            frame[~frame["has_coord"]]
            .groupby(["station_key", "station_name"], as_index=False)
            .agg(
                order_count=("order_no", "size"),
                first_order_time=("charge_beg_time", "min"),
                last_order_time=("charge_beg_time", "max"),
                energy_kwh=("charge_degrees", "sum"),
            )
        )
        unmatched_parts.append(unmatched)

        valid_duration = frame[frame["duration_bucket"].ne("invalid")]
        duration_parts.append(
            valid_duration.groupby(
                ["year", "calendar_group", "power_type_clean", "duration_bucket"],
                observed=True,
                as_index=False,
            ).agg(
                order_count=("order_no", "size"),
                energy_kwh=("charge_degrees", "sum"),
                duration_minutes=("duration_minutes", "sum"),
            )
        )

        station_month = frame.groupby(["month", "station_key"], as_index=False).agg(
            station_name=("station_name", "first"),
            orders=("order_no", "size"),
            energy_kwh=("charge_degrees", "sum"),
            avg_duration_minutes=("duration_minutes", "mean"),
            first_order_time=("charge_beg_time", "min"),
            last_order_time=("charge_beg_time", "max"),
            has_coord=("has_coord", "max"),
        )
        station_month_parts.append(station_month)

        month_start = frame["charge_beg_time"].min()
        month_end = frame["charge_beg_time"].max()
        calendar_days = month_calendar.monthrange(month_start.year, month_start.month)[
            1
        ]
        data_days = frame["start_date"].nunique()
        month_label = month_start.strftime("%Y-%m")
        partial_month = (
            month_end.day < calendar_days
            or month_end.hour < 23
            or month_end.minute < 50
        )
        monthly_parts.append(
            {
                "month": month_label,
                "orders": len(frame),
                "energy_kwh": frame["charge_degrees"].sum(),
                "active_station_count": frame["station_key"].nunique(),
                "calendar_days": calendar_days,
                "data_days": data_days,
                "first_order_time": month_start,
                "last_order_time": month_end,
                "is_partial_month": partial_month,
                "avg_duration_minutes": frame["duration_minutes"].mean(),
            }
        )
        monthly_detail_parts.append(
            frame.groupby(
                ["year", "calendar_group", "power_type_clean", "month"],
                observed=True,
                as_index=False,
            ).agg(
                order_count=("order_no", "size"),
                energy_kwh=("charge_degrees", "sum"),
                duration_minutes=("duration_minutes", "sum"),
            )
        )

        hourly = build_station_hour(frame, calendar_by_date)
        station_meta_by_key = station_source.set_index("station_key")
        for column in ["wgs84_lat", "wgs84_lng", "park_nums", "has_coord"]:
            hourly[column] = hourly["station_key"].map(station_meta_by_key[column])
        hourly["has_coord"] = hourly["has_coord"].fillna(False).astype(bool)
        hourly["parking_utilization_estimate"] = np.where(
            hourly["park_nums"].gt(0),
            hourly["avg_active_sessions"] / hourly["park_nums"],
            np.nan,
        )
        hourly["capacity_basis"] = "park_nums_current_snapshot"
        hourly_columns = [
            "station_key",
            "hour_start",
            "date",
            "year",
            "month",
            "weekday_number",
            "weekday_name",
            "day_type",
            "calendar_group",
            "power_type_clean",
            "started_orders",
            "started_energy_kwh",
            "occupied_minutes",
            "avg_active_sessions",
            "park_nums",
            "parking_utilization_estimate",
            "capacity_basis",
            "has_coord",
            "wgs84_lat",
            "wgs84_lng",
        ]
        hourly_path = staging / "station_hourly" / f"{path.stem}_station_hour.csv.gz"
        hourly[hourly_columns].to_csv(
            hourly_path,
            index=False,
            encoding="utf-8-sig",
            compression=gzip_options,
            float_format="%.6f",
        )
        output_files.append(hourly_path)

        daily_hour_parts.append(
            hourly.groupby(["date", "hour", "power_type_clean"], as_index=False)[
                ["started_orders", "started_energy_kwh", "occupied_minutes"]
            ].sum()
        )

    station_month = pd.concat(station_month_parts, ignore_index=True)
    station_spatial = station_source.set_index("station_key")
    for column in ["district", "wgs84_lat", "wgs84_lng"]:
        station_month[column] = station_month["station_key"].map(
            station_spatial[column]
        )
    station_month["district"] = station_month["district"].fillna(UNKNOWN)
    station_month.to_csv(
        staging / "aggregates" / "agg_station_month.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )

    month_count = len(order_files)
    cohort_keys = set(
        station_month.groupby("station_key")["month"]
        .nunique()
        .loc[lambda x: x == month_count]
        .index
    )
    cohort = (
        station_month[station_month["station_key"].isin(cohort_keys)]
        .groupby("month", as_index=False)
        .agg(
            fixed_cohort_orders=("orders", "sum"),
            fixed_cohort_energy_kwh=("energy_kwh", "sum"),
            fixed_cohort_station_count=("station_key", "nunique"),
        )
    )
    monthly = pd.DataFrame(monthly_parts).merge(cohort, on="month", how="left")
    monthly["orders_per_data_day"] = monthly["orders"] / monthly["data_days"]
    monthly["energy_kwh_per_data_day"] = monthly["energy_kwh"] / monthly["data_days"]
    monthly["orders_per_active_station_day"] = monthly["orders"] / (
        monthly["active_station_count"] * monthly["data_days"]
    )
    monthly["fixed_cohort_orders_per_station_day"] = monthly["fixed_cohort_orders"] / (
        monthly["fixed_cohort_station_count"] * monthly["data_days"]
    )
    monthly.to_csv(
        staging / "aggregates" / "agg_monthly_trend.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )

    monthly_profile_base = (
        pd.concat(monthly_detail_parts, ignore_index=True)
        .groupby(
            ["year", "calendar_group", "power_type_clean", "month"],
            observed=True,
            as_index=False,
        )[["order_count", "energy_kwh", "duration_minutes"]]
        .sum()
    )
    monthly_profile = cube_rollup(
        monthly_profile_base,
        ["order_count", "energy_kwh", "duration_minutes"],
        ["month"],
    ).rename(columns={"order_count": "orders"})
    monthly_profile["avg_duration_minutes"] = (
        monthly_profile["duration_minutes"] / monthly_profile["orders"]
    )
    monthly_profile.to_csv(
        staging / "aggregates" / "agg_monthly_profile.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )

    duration_base = (
        pd.concat(duration_parts, ignore_index=True)
        .groupby(
            ["year", "calendar_group", "power_type_clean", "duration_bucket"],
            observed=True,
            as_index=False,
        )[["order_count", "energy_kwh", "duration_minutes"]]
        .sum()
    )
    duration = cube_rollup(
        duration_base,
        ["order_count", "energy_kwh", "duration_minutes"],
        ["duration_bucket"],
    )
    duration["order_share"] = duration["order_count"] / duration.groupby(
        ["year_scope", "calendar_scope", "power_scope"]
    )["order_count"].transform("sum")
    duration["avg_duration_minutes"] = (
        duration["duration_minutes"] / duration["order_count"]
    )
    duration.to_csv(
        staging / "aggregates" / "agg_duration_distribution.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )

    daily_hour_base = (
        pd.concat(daily_hour_parts, ignore_index=True)
        .groupby(["date", "hour", "power_type_clean"], as_index=False)[
            ["started_orders", "started_energy_kwh", "occupied_minutes"]
        ]
        .sum()
    )
    grid = build_hourly_grid(daily_hour_base, calendar_frame)
    hour_profile, heatmap = build_hour_profiles(grid)
    kpis = build_kpis(grid, hour_profile)
    hour_profile.to_csv(
        staging / "aggregates" / "agg_24h_profile.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )
    heatmap.to_csv(
        staging / "aggregates" / "agg_weekday_hour_heatmap.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )
    kpis.to_csv(
        staging / "aggregates" / "agg_kpi.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )

    anomalies = pd.concat(anomaly_parts, ignore_index=True)
    anomalies.to_csv(
        staging / "quality" / "anomaly_orders.csv.gz",
        index=False,
        encoding="utf-8-sig",
        compression=gzip_options,
        float_format="%.6f",
    )
    unmatched = (
        pd.concat(unmatched_parts, ignore_index=True)
        .groupby(["station_key", "station_name"], as_index=False)
        .agg(
            order_count=("order_count", "sum"),
            first_order_time=("first_order_time", "min"),
            last_order_time=("last_order_time", "max"),
            energy_kwh=("energy_kwh", "sum"),
        )
        .sort_values("order_count", ascending=False)
    )
    unmatched.to_csv(
        staging / "quality" / "unmatched_stations.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )

    order_station_summary = station_month.groupby(
        ["station_key", "station_name"], as_index=False
    ).agg(
        order_count=("orders", "sum"),
        energy_kwh=("energy_kwh", "sum"),
        first_order_time=("first_order_time", "min"),
        last_order_time=("last_order_time", "max"),
        has_coord=("has_coord", "max"),
    )
    known_keys = set(station_source["station_key"])
    missing_station_rows = order_station_summary[
        ~order_station_summary["station_key"].isin(known_keys)
    ].copy()
    missing_station_rows["station_id"] = ""
    missing_station_rows["wgs84_lat"] = np.nan
    missing_station_rows["wgs84_lng"] = np.nan
    missing_station_rows["station_address"] = ""
    missing_station_rows["district"] = UNKNOWN
    missing_station_rows["park_nums"] = np.nan
    missing_station_rows["current_status"] = ""
    missing_station_rows["station_status"] = ""
    missing_station_rows["is_deleted"] = ""
    missing_station_rows["source"] = "order_only_unmatched"
    missing_station_rows["capacity_basis"] = ""
    missing_station_rows = missing_station_rows[station_source.columns]
    dim_station = pd.concat([station_source, missing_station_rows], ignore_index=True)
    dim_station = dim_station.merge(
        order_station_summary[
            [
                "station_key",
                "order_count",
                "energy_kwh",
                "first_order_time",
                "last_order_time",
            ]
        ],
        on="station_key",
        how="left",
    )
    dim_station["order_count"] = dim_station["order_count"].fillna(0).astype(int)
    dim_station.to_csv(
        staging / "dimensions" / "dim_station.csv",
        index=False,
        encoding="utf-8-sig",
        float_format="%.6f",
    )

    status_metrics = {
        "total_order_files": len(order_files),
        "total_orders": total_orders,
        "unique_order_ids": len(seen_orders),
        "duplicate_order_rows": duplicate_orders,
        "orders_with_coord": int(total_orders - unmatched["order_count"].sum()),
        "orders_without_coord": int(unmatched["order_count"].sum()),
        "coordinate_source_stations": len(station_source),
        "output_dimension_stations": len(dim_station),
        "fixed_cohort_stations": len(cohort_keys),
        "anomaly_rows": len(anomalies),
        "occupancy_excluded_rows": int(
            sum(
                count
                for status, count in quality_counts.items()
                if "invalid_duration" in status or "duration_over_24h" in status
            )
        ),
    }
    quality_rows = [
        {"metric": key, "value": value} for key, value in status_metrics.items()
    ]
    quality_rows.extend(
        {"metric": f"quality_status::{key}", "value": value}
        for key, value in sorted(quality_counts.items())
    )
    pd.DataFrame(quality_rows).to_csv(
        staging / "quality" / "quality_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )

    generated_at = datetime.now(timezone.utc).isoformat()
    manifest = {
        "generated_at": generated_at,
        "orders_directory": str(args.orders_dir.resolve()),
        "station_source": str(args.stations.resolve()),
        "order_files": [path.name for path in order_files],
        "data_range": {
            "first_order_time": str(first_start),
            "last_order_time": str(last_start),
        },
        "metrics": status_metrics,
        "rules": {
            "station_join": "normalized station_id -> station id; exact name fallback; stable name key otherwise",
            "coordinate_fields": ["wgs84_lat", "wgs84_lng"],
            "district": "station_region_id mapped to administrative district",
            "duration": "start/end interval; reported seconds used when end is missing or invalid",
            "occupancy": "actual overlap minutes by clock hour; sessions over 24h excluded",
            "utilization_estimate": "occupied minutes / (current park_nums * 60); not confirmed charger utilization",
            "privacy": "cust_id omitted from all processed outputs",
        },
    }
    (staging / "processing_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_readme(
        staging,
        {
            "generated_at": generated_at,
            "total_orders": total_orders,
            "orders_with_coord": status_metrics["orders_with_coord"],
            "orders_without_coord": status_metrics["orders_without_coord"],
        },
    )

    if args.output.exists():
        shutil.rmtree(args.output)
    staging.replace(args.output)
    args.frontend_output.mkdir(parents=True, exist_ok=True)
    frontend_exports = {
        args.output / "aggregates" / "agg_24h_profile.csv",
        args.output / "aggregates" / "agg_duration_distribution.csv",
        args.output / "aggregates" / "agg_kpi.csv",
        args.output / "aggregates" / "agg_monthly_profile.csv",
        args.output / "aggregates" / "agg_station_month.csv",
        args.output / "aggregates" / "agg_weekday_hour_heatmap.csv",
        args.output / "dimensions" / "dim_station.csv",
    }
    for source in frontend_exports:
        shutil.copy2(source, args.frontend_output / source.name)
    print(f"Completed: {args.output}", flush=True)


if __name__ == "__main__":
    main()
