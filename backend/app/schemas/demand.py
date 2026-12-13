from typing import Optional

from pydantic import BaseModel, Field


class DemandHotspotRequest(BaseModel):
    method: str = Field(
        default="point_heatmap",
        description="需求点热力渲染模式",
        examples=["point_heatmap"],
    )
    search_radius: Optional[float] = Field(
        default=None,
        gt=0,
        description="热力影响半径，单位米",
        examples=[1000],
    )