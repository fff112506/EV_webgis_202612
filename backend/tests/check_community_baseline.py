import numpy as np
import pandas as pd
from sqlalchemy import text

from app.core.database import SessionLocal
from app.schemas.community_scenario import CommunityScenarioParameters
from app.services.community_scenario import calculate_home_balance


metrics = [
    "estimated_nev",
    "total_demand",
    "home_demand",
    "private_chargers",
    "effective_capacity",
    "home_supply",
    "home_gap",
    "external_demand",
    "home_satisfaction"
]

columns = [
    "community_id",
    "estimated_households",
    "estimated_parking",
    "model_eligible",
    "balance_available",
    "balance_status"
] + metrics

with SessionLocal() as db:
    db.execute(text("SET TRANSACTION READ ONLY"))

    baseline = pd.read_sql(
        text(
            f"SELECT {', '.join(columns)} "
            "FROM community_analysis.community_charging_balance"
        ),
        db.connection()
    )

    db.rollback()

result = calculate_home_balance(
    baseline, CommunityScenarioParameters()
)

print("小区总数:", len(baseline))
print("原模型有效数量:", baseline.balance_available.sum())
print("新模型有效数量:", result.balance_available.sum())

valid = (
    baseline.balance_available.eq(True)
    & result.balance_available.eq(True)
)

print("有效性不一致数量:",
      (baseline.balance_available != result.balance_available).sum())

print("\n========== 数值对照 ==========")

for field in metrics:
    old = baseline.loc[valid, field].astype(float)
    new = result.loc[valid, field].astype(float)

    diff = (old - new).abs()

    matched = np.isclose(
        old, new,
        rtol=1e-6,
        atol=1e-6,
        equal_nan=True
    )

    print(
        f"{field}: "
        f"一致率={matched.mean():.2%}, "
        f"最大误差={diff.max():.8f}, "
        f"平均误差={diff.mean():.8f}"
    )

print("\n========== 分类对照 ==========")

print(pd.crosstab(
    baseline["balance_status"],
    result["balance_status"],
    rownames=["原模型"],
    colnames=["新模型"]
))

print("\n========== 需求守恒 ==========")

error = (
    result.loc[valid, "total_demand"]
    - result.loc[valid, "home_supply"]
    - result.loc[valid, "external_demand"]
).abs()

print("最大守恒误差:", error.max())

mask = (
    baseline["balance_status"]
    != result["balance_status"]
)

print("\n分类差异样本:")
print(result.loc[mask, [
    "community_id",
    "home_satisfaction"
]].head(10).to_string(
    index=False,
    float_format=lambda x: f"{x:.18f}"
))