from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CoverageSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["station", "district"]
    station_ids: list[int] | None = None
    district: str | None = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_selection(self) -> "CoverageSelection":
        if self.type == "station":
            if not self.station_ids or len(self.station_ids) != 1:
                raise ValueError("单站分析必须且只能选择一个充电站")
            if self.station_ids[0] <= 0 or self.district is not None:
                raise ValueError("充电站 ID 必须大于 0，且不能同时传入行政区")
        else:
            if not self.district or not self.district.strip():
                raise ValueError("请选择行政区")
            if self.station_ids is not None:
                raise ValueError("行政区分析不能同时传入充电站 ID")
            self.district = self.district.strip()
        return self


class CoverageAnalysisParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["spatial_distance", "network_distance", "network_time"]
    value: float = Field(gt=0, allow_inf_nan=False)
    unit: Literal["meter", "kilometer", "minute"]

    @model_validator(mode="after")
    def validate_analysis_unit(self) -> "CoverageAnalysisParameters":
        if self.type == "network_time":
            if self.unit != "minute" or self.value > 120:
                raise ValueError("路网时间必须使用 minute，且不超过 120 分钟")
        elif self.unit not in ("meter", "kilometer"):
            raise ValueError("距离分析单位只能是 meter 或 kilometer")
        elif self.value * (1000 if self.unit == "kilometer" else 1) > 100000:
            raise ValueError("分析距离不能超过 100 千米")
        return self


class CoverageAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selection: CoverageSelection
    analysis: CoverageAnalysisParameters
