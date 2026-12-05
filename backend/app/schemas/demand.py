from typing import Optional

from pydantic import BaseModel, Field


class DemandHotspotRequest(BaseModel):
    method: str = Field(
        default="kernel_density",
        description="热点分析方法，当前默认 kernel_density",
        examples=["kernel_density"],
    )
    search_radius: Optional[float] = Field(
        default=None,
        gt=0,
        description="SuperMap 核密度搜索半径，单位米",
        examples=[1000],
    )
    grid_resolution: Optional[float] = Field(
        default=None,
        gt=0,
        description="SuperMap 栅格分辨率，单位米",
        examples=[500],
    )
