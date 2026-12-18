import time
import hashlib
from threading import RLock
from collections import OrderedDict

import pandas as pd
from sqlalchemy import text

from app.core.database import SessionLocal
from app.schemas.community_scenario import CommunityScenarioParameters
from app.services.community_scenario import (
    calculate_home_balance,
    calculate_work_balance,
    calculate_public_pressure,
    calculate_hourly_diagnosis,
    calculate_comprehensive_diagnosis,
)


LOCK = RLock()
BASE_TTL = 900
MAX_RESULTS = 4

BASE = None
BASE_TIME = 0
RESULTS = OrderedDict()


def load_base():
    global BASE, BASE_TIME

    with LOCK:
        if BASE is not None and time.monotonic() - BASE_TIME < BASE_TTL:
            return BASE

        queries = {
            "communities": """
                SELECT community_id, district_id,
                       estimated_households,
                       estimated_parking,
                       model_eligible
                FROM community_analysis.community_charging_balance
            """,
            "workplace": """
                SELECT district_id,
                       workplace_chargers AS charger_count
                FROM community_analysis.v_district_workplace_supply
            """,
            "weights": """
                SELECT community_id, location_id,
                       allocation_weight AS weight
                FROM community_analysis.community_public_weights
            """,
            "hourly_weights": """
                SELECT day_type, charging_hour AS hour,
                       home_weight, work_weight, public_weight
                FROM community_analysis.charging_scene_hourly_weights
            """,
            "locations": """
                SELECT location_id
                FROM community_analysis.public_charging_locations
            """,
            "parameters": """
                SELECT *
                FROM community_analysis.model_parameters
            """
        }

        with SessionLocal() as db:
            db.execute(text(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
            ))

            data = {
                key: pd.read_sql(text(sql), db.connection())
                for key, sql in queries.items()
            }

            db.rollback()

        BASE = data
        BASE_TIME = time.monotonic()

        RESULTS.clear()

        return BASE


def run_scenario(p: CommunityScenarioParameters):
    with LOCK:
        base = load_base()

        scenario_id = hashlib.sha256(
            p.model_dump_json().encode()
        ).hexdigest()[:24]

        if scenario_id in RESULTS:
            RESULTS.move_to_end(scenario_id)
            return scenario_id, True

        start = time.perf_counter()

        home = calculate_home_balance(
            base["communities"], p
        )

        daily_results = {}
        pressure_results = {}

        for day in ("weekday", "weekend"):
            daily = calculate_work_balance(
                home, base["workplace"], p, day
            )

            daily, pressure = calculate_public_pressure(
                daily, base["weights"]
            )

            daily = calculate_comprehensive_diagnosis(daily)

            pressure = base["locations"].merge(
                pressure,
                on="location_id",
                how="left"
            )

            pressure["allocated_public_demand"] = (
                pressure["allocated_public_demand"].fillna(0)
            )
            pressure["day_type"] = day

            daily_results[day] = daily
            pressure_results[day] = pressure

        RESULTS[scenario_id] = {
            "parameters": p.model_dump(),
            "daily": daily_results,
            "pressure": pressure_results,
            "hourly_weights": base["hourly_weights"],
            "elapsed": time.perf_counter() - start
        }

        while len(RESULTS) > MAX_RESULTS:
            RESULTS.popitem(last=False)

        return scenario_id, False
        

def get_result(scenario_id):
    with LOCK:
        if scenario_id not in RESULTS:
            raise KeyError("情景结果不存在或已过期")

        RESULTS.move_to_end(scenario_id)
        return RESULTS[scenario_id]


def filter_daily(result, day_type, district_id=None,
                 community_id=None):

    df = result["daily"][day_type]

    if district_id is not None:
        df = df[df["district_id"].astype(str) == str(district_id)]

    if community_id is not None:
        df = df[df["community_id"].astype(str) == str(community_id)]

    return df.copy()


def summarize(df):
    fields = [
        "estimated_nev",
        "total_demand",
        "home_demand",
        "private_chargers",
        "effective_capacity",
        "home_supply",
        "home_gap",
        "external_demand",
        "work_intended_demand",
        "work_served",
        "public_demand",
        "allocated_public_demand",
        "unallocated_public_demand"
    ]

    summary = {
        "community_count": len(df),
        "valid_count": int(df["balance_available"].sum())
    }

    for field in fields:
        value = df[field].sum(min_count=1)
        summary[field] = None if pd.isna(value) else float(value)

    def ratio(a, b):
        x, y = summary[a], summary[b]
        return x / y if x is not None and y is not None and y > 0 else None

    summary["home_satisfaction"] = ratio(
        "home_supply", "home_demand"
    )

    summary["public_dependency"] = ratio(
        "public_demand", "total_demand"
    )

    summary["public_allocation_rate"] = ratio(
        "allocated_public_demand", "public_demand"
    )

    return summary


def hourly_summary(result, df, day_type):
    fields = [
        "home_demand",
        "home_supply",
        "work_intended_demand",
        "work_served",
        "public_demand"
    ]

    # 先汇总每日结果，再进行分时计算
    daily = pd.DataFrame([{
        **df[fields].sum(min_count=1).to_dict(),
        "day_type": day_type
    }])

    return calculate_hourly_diagnosis(
        daily, result["hourly_weights"]
    )