from pydantic import BaseModel, Field, model_validator


class CommunityScenarioParameters(BaseModel):
    # 新能源汽车规模
    nev_per_household: float = Field(0.10407742882525284, ge=0)
    bev_ratio: float = Field(0.65, ge=0, le=1)
    phev_ratio: float = Field(0.35, ge=0, le=1)

    # 充电需求
    bev_daily_distance: float = Field(40, ge=0)
    phev_daily_distance: float = Field(40, ge=0)
    bev_energy_consumption: float = Field(15, ge=0)
    phev_energy_consumption: float = Field(17, ge=0)
    phev_electric_ratio: float = Field(0.6, ge=0, le=1)
    charging_efficiency: float = Field(0.9, gt=0, le=1)
    home_charging_preference: float = Field(0.8, ge=0, le=1)

    # 私人充电设施
    fixed_parking_ratio: float = Field(0.6, ge=0, le=1)
    installable_parking_ratio: float = Field(0.5, ge=0, le=1)
    charger_installation_rate: float = Field(0.6, ge=0, le=1)
    private_charger_power: float = Field(7, ge=0)
    daily_charging_hours: float = Field(4, ge=0, le=24)
    charger_utilization: float = Field(0.8, ge=0, le=1)

    # 工作地充电设施
    work_charger_power: float = Field(7, ge=0)
    work_weekday_hours: float = Field(6, ge=0, le=24)
    work_weekend_hours: float = Field(2, ge=0, le=24)
    work_charger_utilization: float = Field(0.8, ge=0, le=1)
    work_weekday_demand_share: float = Field(0.5, ge=0, le=1)
    work_weekend_demand_share: float = Field(0.1, ge=0, le=1)
    work_capacity_access_ratio: float = Field(0.5, ge=0, le=1)

    @model_validator(mode="after")
    def validate_vehicle_ratios(self):
        if abs(self.bev_ratio + self.phev_ratio - 1) > 1e-8:
            raise ValueError("纯电动与插混汽车占比之和必须为1")
        return self