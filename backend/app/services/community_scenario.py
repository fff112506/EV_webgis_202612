import numpy as np
import pandas as pd

from app.schemas.community_scenario import CommunityScenarioParameters


def calculate_home_balance(
    communities: pd.DataFrame,
    p: CommunityScenarioParameters
) -> pd.DataFrame:

    df = communities.copy()

    households = pd.to_numeric(
        df["estimated_households"], errors="coerce"
    )
    parking = pd.to_numeric(
        df["estimated_parking"], errors="coerce"
    )

    valid = (
        np.isfinite(households)
        & np.isfinite(parking)
        & households.ge(0)
        & parking.ge(0)
        & df["model_eligible"].eq(True)
    )

    # 无效基础数据不参与测算
    households = households.where(valid)
    parking = parking.where(valid)

    # 1. 新能源汽车规模
    df["estimated_nev"] = households * p.nev_per_household
    df["estimated_bev"] = df["estimated_nev"] * p.bev_ratio
    df["estimated_phev"] = df["estimated_nev"] * p.phev_ratio

    # 2. 日均充电需求
    df["bev_demand"] = (
        df["estimated_bev"]
        * p.bev_daily_distance
        * p.bev_energy_consumption
        / (100 * p.charging_efficiency)
    )

    df["phev_demand"] = (
        df["estimated_phev"]
        * p.phev_daily_distance
        * p.phev_energy_consumption
        * p.phev_electric_ratio
        / (100 * p.charging_efficiency)
    )

    df["total_demand"] = df["bev_demand"] + df["phev_demand"]

    df["home_demand"] = (
        df["total_demand"] * p.home_charging_preference
    )

    df["voluntary_external_demand"] = (
        df["total_demand"] - df["home_demand"]
    )

    # 3. 私人充电桩估算
    df["fixed_parking"] = parking * p.fixed_parking_ratio

    df["installable_parking"] = (
        df["fixed_parking"] * p.installable_parking_ratio
    )

    df["potential_chargers"] = np.minimum(
        df["installable_parking"],
        df["estimated_nev"]
    )

    df["private_chargers"] = (
        df["potential_chargers"] * p.charger_installation_rate
    )

    df["charger_coverage"] = (
        df["private_chargers"]
        / df["estimated_nev"].replace(0, np.nan)
    )

    # 4. 私人充电设施供给容量
    df["theoretical_supply"] = (
        df["private_chargers"]
        * p.private_charger_power
        * p.daily_charging_hours
    )

    df["effective_capacity"] = (
        df["theoretical_supply"] * p.charger_utilization
    )

    df["accessible_home_demand"] = (
        df["home_demand"]
        * df["charger_coverage"].fillna(0)
    )

    # 5. 居住地供需匹配
    df["home_supply"] = np.minimum(
        np.minimum(
            df["home_demand"],
            df["accessible_home_demand"]
        ),
        df["effective_capacity"]
    )

    df["home_gap"] = (
        df["home_demand"] - df["home_supply"]
    ).clip(lower=0)

    df["home_satisfaction"] = (
        df["home_supply"]
        / df["home_demand"].replace(0, np.nan)
    )

    # 6. 外部充电需求
    df["forced_external_demand"] = df["home_gap"]

    df["external_demand"] = (
        df["voluntary_external_demand"]
        + df["forced_external_demand"]
    )

    df["external_dependency"] = (
        df["external_demand"]
        / df["total_demand"].replace(0, np.nan)
    )

    # 7. 供需状态分类
    rate = df["home_satisfaction"].round(10)

    df["balance_status"] = np.select(
        [
            ~valid,
            rate.isna(),
            rate.ge(0.8),
            rate.ge(0.6),
            rate.ge(0.4)
        ],
        [
            "unavailable",
            "no_demand",
            "sufficient",
            "moderate",
            "insufficient"
        ],
        default="severe"
    )

    df["balance_available"] = valid

    return df

def calculate_work_balance(home, workplace, p, day_type):
    if day_type not in ("weekday", "weekend"):
        raise ValueError("无效日期类型")

    df = home.copy()

    weekday = day_type == "weekday"

    share = (
        p.work_weekday_demand_share if weekday
        else p.work_weekend_demand_share
    )

    hours = (
        p.work_weekday_hours if weekday
        else p.work_weekend_hours
    )

    df["day_type"] = day_type
    df["work_intended_demand"] = df["external_demand"] * share

    # 行政区工作地有效容量
    capacity = (
        workplace.groupby("district_id")["charger_count"]
        .sum(min_count=1)
        * p.work_charger_power
        * hours
        * p.work_charger_utilization
        * p.work_capacity_access_ratio
    )

    # 全区居民工作地意向需求
    intended = df.groupby("district_id")[
        "work_intended_demand"
    ].sum(min_count=1)

    capacity = capacity.reindex(intended.index).fillna(0)

    matching = (
        capacity / intended.replace(0, np.nan)
    ).clip(0, 1).fillna(0)

    df["work_matching_ratio"] = (
        df["district_id"].map(matching).fillna(0)
    )

    df["work_served"] = (
        df["work_intended_demand"]
        * df["work_matching_ratio"]
    )

    df["public_demand"] = (
        df["external_demand"] - df["work_served"]
    ).clip(lower=0)

    df["public_dependency"] = (
        df["public_demand"]
        / df["total_demand"].replace(0, np.nan)
    )

    return df

def calculate_public_pressure(daily, weights):
    demand = daily[
        ["community_id", "public_demand"]
    ].copy()

    links = weights.merge(
        demand,
        on="community_id",
        how="inner",
        validate="many_to_one"
    )

    links["allocated_public_demand"] = (
        links["public_demand"] * links["weight"]
    )

    pressure = (
        links.groupby("location_id", as_index=False)
        ["allocated_public_demand"]
        .sum(min_count=1)
    )

    allocated = (
        links.groupby("community_id")
        ["allocated_public_demand"]
        .sum(min_count=1)
    )

    result = daily.copy()

    result["allocated_public_demand"] = (
        result["community_id"].map(allocated)
    )

    result.loc[
        result["public_demand"].notna()
        & result["allocated_public_demand"].isna(),
        "allocated_public_demand"
    ] = 0

    result["unallocated_public_demand"] = (
        result["public_demand"]
        - result["allocated_public_demand"]
    ).clip(lower=0)

    pressure["day_type"] = daily["day_type"].iloc[0]

    return result, pressure

def calculate_hourly_diagnosis(daily, hourly_weights):
    day_type = daily["day_type"].iloc[0]

    weights = hourly_weights.loc[
        hourly_weights["day_type"].eq(day_type)
    ].copy()

    if len(weights) != 24 or set(weights["hour"]) != set(range(24)):
        raise ValueError("时间权重必须覆盖完整24小时")

    for col in ["home_weight", "work_weight", "public_weight"]:
        values = weights[col].to_numpy(dtype=float)

        if (
            not np.isfinite(values).all()
            or (values < 0).any()
            or not np.isclose(values.sum(), 1)
        ):
            raise ValueError(f"无效时间权重: {col}")

    hourly = daily.merge(
        weights,
        on="day_type",
        how="inner"
    )

    hourly["hourly_home_served"] = (
        hourly["home_supply"] * hourly["home_weight"]
    )

    hourly["hourly_work_served"] = (
        hourly["work_served"] * hourly["work_weight"]
    )

    hourly["hourly_public_demand"] = (
        hourly["public_demand"] * hourly["public_weight"]
    )

    hourly["hourly_total_demand"] = (
        hourly["hourly_home_served"]
        + hourly["hourly_work_served"]
        + hourly["hourly_public_demand"]
    )

    hourly["hourly_home_demand"] = (
        hourly["home_demand"] * hourly["home_weight"]
    )

    hourly["hourly_home_gap"] = (
        hourly["hourly_home_demand"]
        - hourly["hourly_home_served"]
    ).clip(lower=0)

    hourly["hourly_work_demand"] = (
        hourly["work_intended_demand"] * hourly["work_weight"]
    )

    hourly["hourly_work_gap"] = (
        hourly["hourly_work_demand"]
        - hourly["hourly_work_served"]
    ).clip(lower=0)

    return hourly

def calculate_comprehensive_diagnosis(daily):
    df = daily.copy()

    h = df["home_satisfaction"].round(10)
    p = df["public_dependency"].round(10)

    valid = (
        df["balance_available"]
        & h.between(0, 1)
        & p.between(0, 1)
    )

    df["comprehensive_diagnosis_type"] = np.select(
        [
            ~valid,
            (h >= 0.8) & (p <= 0.3),
            h >= 0.6,
            (h < 0.6) & (p < 0.5),
            (h >= 0.4) & (p >= 0.5),
            (h < 0.4) & (p >= 0.5),
        ],
        [
            "unavailable",
            "balanced",
            "external_compensation",
            "home_supply_shortage",
            "high_public_dependency",
            "compound_risk",
        ],
        default="unavailable"
    )

    return df