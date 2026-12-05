from __future__ import annotations

import glob
import json
import math
import os
from collections import defaultdict
from pathlib import Path

import pandas as pd

ROOT = os.environ.get("EV_DATA_ROOT", str(Path(__file__).resolve().parents[1]))
ORDER_GLOB = os.path.join(ROOT, "202301-202507", "202301-202507", "*.csv")
OUTPUT = str(
    Path(__file__).resolve().parents[1]
    / "frontend"
    / "public"
    / "data"
    / "operations.json"
)


def clean_id(value: object) -> str:
    if pd.isna(value):
        return "name:unknown"
    try:
        number = float(value)
        if number.is_integer():
            return str(int(number))
    except (TypeError, ValueError):
        pass
    return str(value)


def rounded(value: float, digits: int = 2) -> float:
    return round(float(value), digits) if math.isfinite(float(value)) else 0.0


def percentile_scale(series: pd.Series, high_is_good: bool = True) -> dict[str, float]:
    low = float(series.quantile(0.05))
    high = float(series.quantile(0.95))
    span = max(high - low, 1e-9)
    result = {}
    for key, value in series.items():
        ratio = max(0.0, min(1.0, (float(value) - low) / span))
        result[str(key)] = ratio if high_is_good else 1.0 - ratio
    return result


def main() -> None:
    files = sorted(glob.glob(ORDER_GLOB))
    columns = [
        "station_id",
        "station_name",
        "charge_degrees",
        "order_amount",
        "charge_time",
        "charge_beg_time",
        "charge_end_time",
        "equipment_power_type",
        "charge_start_day",
    ]
    frames = [
        pd.read_csv(path, encoding="utf-8-sig", usecols=columns) for path in files
    ]
    df = pd.concat(frames, ignore_index=True)
    df["beg"] = pd.to_datetime(df["charge_beg_time"], errors="coerce")
    df["end"] = pd.to_datetime(df["charge_end_time"], errors="coerce")
    df = df[df["beg"].notna()].copy()
    df["station_key"] = df["station_id"].map(clean_id)
    df.loc[df["station_key"] == "name:unknown", "station_key"] = "name:" + df.loc[
        df["station_key"] == "name:unknown", "station_name"
    ].fillna("未知站点")
    df["month"] = df["beg"].dt.to_period("M").astype(str)
    df["hour"] = df["beg"].dt.hour
    df["charge_time_hours"] = (
        pd.to_numeric(df["charge_time"], errors="coerce").fillna(0) / 3600
    )
    df["charge_time_hours"] = df["charge_time_hours"].clip(lower=0, upper=12)
    df["charge_degrees"] = pd.to_numeric(df["charge_degrees"], errors="coerce").fillna(
        0
    )
    df["order_amount"] = pd.to_numeric(df["order_amount"], errors="coerce").fillna(0)

    start = df["beg"].min().normalize()
    end = df["beg"].max().normalize()
    observed_days = int((end - start).days + 1)
    months = sorted(df["month"].unique().tolist())

    records: list[dict] = []
    monthly_lookup: dict[str, dict[str, dict]] = defaultdict(dict)
    hourly_lookup: dict[str, list[int]] = defaultdict(lambda: [0] * 24)
    gap_lookup: dict[str, list[dict]] = {}

    for station_key, group in df.groupby("station_key", sort=False):
        group = group.sort_values("beg")
        station_name = (
            str(group["station_name"].dropna().iloc[0])
            if group["station_name"].notna().any()
            else "未知站点"
        )
        orders = len(group)
        total_energy = float(group["charge_degrees"].sum())
        total_revenue = float(group["order_amount"].sum())
        station_start = group["beg"].min().normalize()
        station_end = group["beg"].max().normalize()
        station_days = int((station_end - station_start).days + 1)
        daily_orders = orders / observed_days
        daily_revenue = total_revenue / observed_days
        # A bounded proxy for station busy rate: the share of observed station-hours
        # that contain at least one order. Charger capacity is not present in the
        # source table, so this is more stable than summing overlapping durations.
        active_hours = group["beg"].dt.floor("h").nunique()
        utilization = active_hours / max(station_days * 24, 1) * 100

        # Cap anomalous order durations at 12 hours so a bad timestamp cannot hide a long outage.
        capped_end = group["end"].where(
            group["end"].notna(),
            group["beg"] + pd.to_timedelta(group["charge_time_hours"], unit="h"),
        )
        capped_end = capped_end.clip(upper=group["beg"] + pd.to_timedelta(12, unit="h"))
        gaps = []
        previous_end = None
        for current_start, current_end in zip(group["beg"], capped_end):
            if previous_end is not None:
                gap_hours = max(
                    0.0, (current_start - previous_end).total_seconds() / 3600
                )
                if gap_hours >= 12:
                    gaps.append(
                        {
                            "start": previous_end.strftime("%Y-%m-%d %H:%M"),
                            "end": current_start.strftime("%Y-%m-%d %H:%M"),
                            "hours": rounded(gap_hours, 1),
                        }
                    )
            previous_end = (
                max(previous_end, current_end)
                if previous_end is not None
                else current_end
            )
        gap_lookup[str(station_key)] = sorted(
            gaps, key=lambda item: item["hours"], reverse=True
        )[:5]

        for month, month_group in group.groupby("month"):
            monthly_lookup[str(station_key)][str(month)] = {
                "orders": int(len(month_group)),
                "energy": rounded(month_group["charge_degrees"].sum(), 1),
                "revenue": rounded(month_group["order_amount"].sum(), 1),
            }
        for hour, count in group["hour"].value_counts().items():
            hourly_lookup[str(station_key)][int(hour)] = int(count)

        records.append(
            {
                "id": str(station_key),
                "name": station_name,
                "orders": orders,
                "dailyOrders": rounded(daily_orders, 2),
                "avgEnergy": rounded(group["charge_degrees"].mean(), 2),
                "avgRevenue": rounded(group["order_amount"].mean(), 2),
                "dailyRevenue": rounded(daily_revenue, 2),
                "utilization": rounded(utilization, 1),
                "activeDays": station_days,
                "totalEnergy": rounded(total_energy, 1),
                "totalRevenue": rounded(total_revenue, 1),
                "powerMix": {
                    str(key): int(value)
                    for key, value in group["equipment_power_type"]
                    .fillna("未知")
                    .value_counts()
                    .items()
                },
                "monthly": monthly_lookup[str(station_key)],
                "hourly": hourly_lookup[str(station_key)],
                "gaps": gap_lookup[str(station_key)],
            }
        )

    station_df = pd.DataFrame(records).set_index("id")
    daily_scale = percentile_scale(station_df["dailyOrders"])
    energy_scale = percentile_scale(station_df["avgEnergy"])
    revenue_scale = percentile_scale(station_df["dailyRevenue"])
    utilization_scale = percentile_scale(station_df["utilization"])
    gap_hours = station_df["gaps"].map(
        lambda values: max([item["hours"] for item in values], default=0)
    )
    gap_scale = percentile_scale(gap_hours, high_is_good=False)

    for station_id, row in station_df.iterrows():
        health = (
            daily_scale[station_id] * 0.30
            + energy_scale[station_id] * 0.18
            + revenue_scale[station_id] * 0.22
            + utilization_scale[station_id] * 0.18
            + gap_scale[station_id] * 0.12
        )
        station_df.at[station_id, "health"] = rounded(health * 100, 1)
        station_df.at[station_id, "gapHours"] = rounded(
            max([item["hours"] for item in row["gaps"]], default=0), 1
        )

    station_records = station_df.reset_index().to_dict(orient="records")
    station_records.sort(key=lambda item: item["health"], reverse=True)

    monthly = []
    for month in months:
        month_df = df[df["month"] == month]
        monthly.append(
            {
                "month": month,
                "orders": int(len(month_df)),
                "energy": rounded(month_df["charge_degrees"].sum(), 1),
                "revenue": rounded(month_df["order_amount"].sum(), 1),
                "stations": int(month_df["station_key"].nunique()),
            }
        )

    result = {
        "meta": {
            "start": start.strftime("%Y-%m-%d"),
            "end": end.strftime("%Y-%m-%d"),
            "observedDays": observed_days,
            "months": months,
            "orders": int(len(df)),
            "energy": rounded(df["charge_degrees"].sum(), 1),
            "revenue": rounded(df["order_amount"].sum(), 1),
            "stations": int(df["station_key"].nunique()),
            "dailyOrders": rounded(len(df) / observed_days, 1),
            "dailyEnergy": rounded(df["charge_degrees"].sum() / observed_days, 1),
            "dailyRevenue": rounded(df["order_amount"].sum() / observed_days, 1),
        },
        "monthly": monthly,
        "stations": station_records,
    }
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, separators=(",", ":"))
    print(
        json.dumps(
            {
                "output": OUTPUT,
                "stations": len(station_records),
                "orders": len(df),
                "months": len(months),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
