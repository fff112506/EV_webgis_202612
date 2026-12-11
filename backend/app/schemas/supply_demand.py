from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ActivityShares(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    residential: float = Field(default=0.4, ge=0, le=1)
    work: float = Field(default=0.3, ge=0, le=1)
    leisure: float = Field(default=0.2, ge=0, le=1)
    services: float = Field(default=0.1, ge=0, le=1)

    @model_validator(mode="after")
    def total_is_one(self):
        if abs(sum(self.model_dump().values()) - 1) > 1e-8:
            raise ValueError("居住、工作、消费休闲、其他到访的需求份额之和必须为1")
        return self


class SupplyDemandRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")

    district_id: int = Field(ge=0, description="0 表示武汉全域")
    demand_model: Literal["activity", "resident_legacy"] = "activity"
    activity_scenario: Literal["weekday", "weekend", "weekly_average"] = (
        "weekly_average"
    )
    activity_shares: ActivityShares | None = None
    activity_radius_m: float = Field(default=5000, ge=500, le=20000)
    activity_distance_beta: float = Field(default=2, ge=0.5, le=4)
    grid_size: Literal[100, 250, 500, 1000] = 500
    drive_time_minutes: float = Field(default=10, ge=1, le=20)
    capacity_scenario: Literal["reduced", "conservative", "baseline", "optimistic"] = "baseline"
    custom_capacity_per_station_day: float | None = Field(default=None, gt=0, le=100000)
    internal_charging_share: float = Field(default=0, ge=0, le=1)
    population_method: Literal["raster", "building"] = "raster"
    population_source_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    persons_per_footprint_m2: float = Field(default=0.08, gt=0, le=1)
    ev_per_person: float = Field(default=0.05, gt=0, le=1)
    charges_per_vehicle_day: float = Field(default=0.2, gt=0, le=5)
    high_demand_threshold_per_km2: float = Field(
        default=20.0,
        gt=0,
        le=100000,
        description="高需求分界，次/平方公里/天；按完整规则网格面积标准化，默认值为待校准的研究设定",
    )

    @model_validator(mode="after")
    def city_grid_size(self):
        if self.district_id == 0 and self.grid_size != 1000:
            raise ValueError("武汉全域分析使用1000米网格")
        return self
