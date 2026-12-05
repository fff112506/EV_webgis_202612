from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class BoundingBox(BaseModel):
    """
    地图矩形框选范围。

    坐标暂时使用前端传来的 WGS84 经纬度。
    """

    xmin: float = Field(
        ...,
        ge=-180,
        le=180,
        description="矩形框最小经度",
        examples=[114.20],
    )
    ymin: float = Field(
        ...,
        ge=-90,
        le=90,
        description="矩形框最小纬度",
        examples=[30.50],
    )
    xmax: float = Field(
        ...,
        ge=-180,
        le=180,
        description="矩形框最大经度",
        examples=[114.35],
    )
    ymax: float = Field(
        ...,
        ge=-90,
        le=90,
        description="矩形框最大纬度",
        examples=[30.65],
    )

    @model_validator(mode="after")
    def validate_bounds(self) -> "BoundingBox":
        """
        检查矩形框范围是否有效。
        """
        if self.xmin >= self.xmax:
            raise ValueError("xmin 必须小于 xmax")

        if self.ymin >= self.ymax:
            raise ValueError("ymin 必须小于 ymax")

        return self


class CoverageSelection(BaseModel):
    """
    服务覆盖分析对象选择。

    station：
        指定一个或多个充电站。

    district：
        选择一个行政区内的全部充电站。

    bbox：
        选择地图矩形范围内的全部充电站。
    """

    type: Literal["station", "district", "bbox"] = Field(
        ...,
        description="分析范围选择方式",
    )

    station_ids: Optional[List[int]] = Field(
        default=None,
        description="充电站 ID 列表，支持单站或多站",
        examples=[[101, 205, 318]],
    )

    district: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=50,
        description="行政区名称",
        examples=["洪山区"],
    )

    bbox: Optional[BoundingBox] = Field(
        default=None,
        description="地图矩形框选范围",
    )

    @model_validator(mode="after")
    def validate_selection(self) -> "CoverageSelection":
        """
        根据选择类型检查对应参数。

        只允许与当前选择方式相关的参数存在。
        """

        if self.type == "station":
            if not self.station_ids:
                raise ValueError(
                    "当 selection.type 为 station 时，station_ids 至少包含一个充电站 ID"
                )

            if len(set(self.station_ids)) != len(self.station_ids):
                raise ValueError("station_ids 中不能包含重复 ID")

            if any(station_id <= 0 for station_id in self.station_ids):
                raise ValueError("station_ids 必须全部大于 0")

            if self.district is not None or self.bbox is not None:
                raise ValueError("station 选择方式不能同时传 district 或 bbox")

        elif self.type == "district":
            if not self.district or not self.district.strip():
                raise ValueError("当 selection.type 为 district 时，必须提供 district")

            if self.station_ids is not None or self.bbox is not None:
                raise ValueError("district 选择方式不能同时传 station_ids 或 bbox")

            self.district = self.district.strip()

        elif self.type == "bbox":
            if self.bbox is None:
                raise ValueError("当 selection.type 为 bbox 时，必须提供 bbox")

            if self.station_ids is not None or self.district is not None:
                raise ValueError("bbox 选择方式不能同时传 station_ids 或 district")

        return self


class CoverageAnalysisParameters(BaseModel):
    """
    服务覆盖分析参数。
    """

    type: Literal[
        "spatial_distance",
        "network_distance",
        "network_time",
    ] = Field(
        ...,
        description=("分析方式：空间距离、路网距离或路网时间"),
    )

    value: float = Field(
        ...,
        gt=0,
        description="分析阈值，必须大于 0",
        examples=[10],
    )

    unit: Literal[
        "meter",
        "kilometer",
        "minute",
    ] = Field(
        ...,
        description="分析参数单位",
    )

    @model_validator(mode="after")
    def validate_analysis_unit(
        self,
    ) -> "CoverageAnalysisParameters":
        """
        检查分析方式和单位是否匹配。
        """

        if self.type == "spatial_distance":
            if self.unit not in ("meter", "kilometer"):
                raise ValueError("空间距离分析的单位只能是 meter 或 kilometer")

        elif self.type == "network_distance":
            if self.unit not in ("meter", "kilometer"):
                raise ValueError("路网距离分析的单位只能是 meter 或 kilometer")

        elif self.type == "network_time":
            if self.unit != "minute":
                raise ValueError("路网时间分析的单位只能是 minute")

        return self


class CoverageAnalysisRequest(BaseModel):
    """
    服务覆盖分析统一请求模型。
    """

    selection: CoverageSelection = Field(
        ...,
        description="分析对象选择条件",
    )

    analysis: CoverageAnalysisParameters = Field(
        ...,
        description="分析方式和阈值",
    )
