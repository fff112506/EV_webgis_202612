import numpy as np
import pandas as pd
from sqlalchemy import text

from app.core.database import SessionLocal
from app.schemas.community_scenario import CommunityScenarioParameters
from app.services.community_scenario import (
    calculate_home_balance,
    calculate_work_balance,
    calculate_public_pressure,
    calculate_hourly_diagnosis,
)


def read(db, sql):
    return pd.read_sql(text(sql), db.connection())


def compare(old, new, keys, fields):
    data = old.merge(
        new,
        on=keys,
        suffixes=("_old", "_new"),
        validate="one_to_one",
        how="outer",
        indicator=True
    )

    print("主键不一致:", data["_merge"].ne("both").sum())

    for field in fields:
        a = data[f"{field}_old"].astype(float)
        b = data[f"{field}_new"].astype(float)

        matched = np.isclose(
            a, b,
            atol=1e-6,
            rtol=1e-6,
            equal_nan=True
        )

        print(
            f"{field}: "
            f"一致率={matched.mean():.2%}, "
            f"最大误差={(a-b).abs().max():.8f}"
        )


with SessionLocal() as db:
    db.execute(text("SET TRANSACTION READ ONLY"))

    communities = read(db, """
        SELECT community_id, district_id,
               estimated_households,
               estimated_parking,
               model_eligible
        FROM community_analysis.community_charging_balance
    """)

    workplace = read(db, """
        SELECT district_id,
               workplace_chargers AS charger_count
        FROM community_analysis.v_district_workplace_supply
    """)

    weights = read(db, """
    SELECT community_id,
           location_id,
           allocation_weight AS weight
    FROM community_analysis.community_public_weights
""")

    hourly_weights = read(db, """
        SELECT day_type,
               charging_hour AS hour,
               home_weight, work_weight, public_weight
        FROM community_analysis.charging_scene_hourly_weights
    """)

    old_daily = read(db, """
        SELECT community_id, day_type,
               work_served, public_demand,
               public_dependency
        FROM community_analysis.community_multiscene_demand
    """)

    old_pressure = read(db, """
        SELECT location_id, day_type,
               allocated_public_demand
        FROM community_analysis.public_location_pressure
    """)

    locations = read(db, """
        SELECT location_id
        FROM community_analysis.public_charging_locations
    """)

    old_hourly = read(db, """
        SELECT community_id, day_type,
               charging_hour AS hour,
               hourly_home_served,
               hourly_work_served,
               hourly_public_demand,
               hourly_total_demand
        FROM community_analysis.community_hourly_diagnosis
    """)

    db.rollback()


print("公共权重字段:", weights.columns.tolist())

# 兼容公共权重字段名称
if "weight" not in weights.columns:
    candidates = [
        c for c in weights.columns
        if "weight" in c.lower()
    ]
    print("候选权重字段:", candidates)
    raise ValueError("需要确认归一化权重字段")

weights = weights[
    ["community_id", "location_id", "weight"]
].copy()

weights["weight"] = weights["weight"].astype(float)

if (
    not np.isfinite(weights["weight"]).all()
    or weights["weight"].lt(0).any()
):
    raise ValueError("公共分配权重存在无效值")

weight_sums = weights.groupby("community_id")["weight"].sum()

print("公共权重归一化最大误差:",
      (weight_sums - 1).abs().max())

if not np.allclose(weight_sums, 1, atol=1e-6, rtol=0):
    raise ValueError("公共分配权重未归一化")

p = CommunityScenarioParameters()
home = calculate_home_balance(communities, p)

for day_type in ["weekday", "weekend"]:

    print(f"\n========== {day_type} ==========")

    daily = calculate_work_balance(
        home, workplace, p, day_type
    )

    daily, pressure = calculate_public_pressure(
        daily, weights
    )

    # 保留全部公共充电位置
    pressure = locations.merge(
        pressure.drop(columns="day_type"),
        on="location_id",
        how="left"
    )

    pressure["allocated_public_demand"] = (
        pressure["allocated_public_demand"].fillna(0)
    )

    pressure["day_type"] = day_type

    hourly = calculate_hourly_diagnosis(
        daily, hourly_weights
    )

    print("小区数量:", len(daily))
    print("公共设施位置:", len(pressure))
    print("逐小时记录:", len(hourly))

    print("\n--- 多场景需求对照 ---")

    compare(
        old_daily[old_daily.day_type.eq(day_type)],
        daily,
        ["community_id", "day_type"],
        ["work_served", "public_demand",
         "public_dependency"]
    )

    print("\n--- 公共压力对照 ---")

    compare(
        old_pressure[old_pressure.day_type.eq(day_type)],
        pressure,
        ["location_id", "day_type"],
        ["allocated_public_demand"]
    )

    print("\n--- 分时结果对照 ---")

    compare(
        old_hourly[old_hourly.day_type.eq(day_type)],
        hourly,
        ["community_id", "day_type", "hour"],
        [
            "hourly_home_served",
            "hourly_work_served",
            "hourly_public_demand",
            "hourly_total_demand"
        ]
    )

    error = (
        daily["total_demand"]
        - daily["home_supply"]
        - daily["work_served"]
        - daily["public_demand"]
    ).abs().max()

    print("\n需求守恒最大误差:", error)

    print("公共需求总量:", daily.public_demand.sum())
    print("已分配需求:", pressure.allocated_public_demand.sum())
    print("未分配需求:", daily.unallocated_public_demand.sum())

    hourly_total = hourly.groupby("community_id")[
        "hourly_total_demand"
    ].sum(min_count=1)

    daily_total = daily.set_index("community_id")[
        "total_demand"
    ]

    print("分时守恒最大误差:",
          (hourly_total - daily_total).abs().max())