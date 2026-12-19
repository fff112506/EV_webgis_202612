from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class SitingModelType(str, Enum):
    P_MEDIAN = "p_median"
    MCLP = "mclp"
    K_CENTER = "k_center"
    KMEANS = "kmeans"
    SIMULATED_ANNEALING = "simulated_annealing"
    DYNAMIC_GAME = "dynamic_game"
    NSGA2 = "nsga2"
    MULTI_OBJECTIVE = "multi_objective"


class DistanceType(str, Enum):
    EUCLIDEAN = "euclidean"
    NETWORK_DISTANCE = "network_distance"
    NETWORK_TIME = "network_time"


class CandidateSource(str, Enum):
    DEMAND_POINTS = "demand_points"
    CANDIDATE_SET = "candidate_set"
    CANDIDATE_TABLE = "candidate_table"
    CANDIDATE_GRID = "candidate_grid"
    CANDIDATE_POI = "candidate_poi"
    MANUALLY_SELECTED = "manually_selected"
    FILTERED_CANDIDATE_AREA = "filtered_candidate_area"


class BaseApiResponse(BaseModel):
    success: bool
    message: str = ""


class PointGeometry(BaseModel):
    type: str = "Point"
    coordinates: List[float]


class LineGeometry(BaseModel):
    type: str = "LineString"
    coordinates: List[List[float]]


class Bounds(BaseModel):
    left: float
    bottom: float
    right: float
    top: float


class MapResult(BaseModel):
    center: List[float]
    bounds: Bounds
    layers: Dict[str, bool]


class SitingOptimizeRequest(BaseModel):
    model_type: SitingModelType = Field(default=SitingModelType.P_MEDIAN)
    site_count: int = Field(..., gt=0, description="建设站点数量")
    service_radius: Optional[float] = Field(
        default=None, ge=0, description="服务半径，单位米"
    )
    budget: Optional[float] = Field(default=None, gt=0, description="投资预算")
    demand_weight_field: str = Field(default="demand_score")
    distance_type: DistanceType = Field(default=DistanceType.EUCLIDEAN)
    max_service_time: Optional[float] = Field(
        default=None, ge=0, description="最大服务时间，单位分钟"
    )
    candidate_source: CandidateSource = Field(default=CandidateSource.DEMAND_POINTS)
    candidate_set_id: Optional[int] = Field(
        default=None, gt=0, description="候选点集 ID"
    )
    scheme_name: str = Field(..., min_length=1, max_length=100)
    calculation_mode: Optional[str] = Field(default=None)
    planning_preference: Optional[str] = Field(default=None)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    demand_district: Optional[str] = Field(default=None, max_length=100)
    candidate_district: Optional[str] = Field(default=None, max_length=100)
    max_candidates: Optional[int] = Field(default=300, gt=0, le=5000)
    max_demands: Optional[int] = Field(default=1000, gt=0, le=20000)
    save_scheme: bool = Field(default=True)

    @field_validator("demand_weight_field")
    @classmethod
    def validate_weight_field(cls, value: str) -> str:
        allowed_fields = {"demand_score", "demand_weight"}
        if value not in allowed_fields:
            raise ValueError("demand_weight_field 仅支持 demand_score 或 demand_weight")
        return value

    @model_validator(mode="after")
    def validate_model_params(self) -> "SitingOptimizeRequest":
        if self.model_type == SitingModelType.MCLP:
            if (
                self.distance_type
                in {DistanceType.EUCLIDEAN, DistanceType.NETWORK_DISTANCE}
                and self.service_radius is None
            ):
                raise ValueError(
                    "MCLP 在 euclidean 或 network_distance 模式下必须传入 service_radius"
                )
            if (
                self.distance_type == DistanceType.NETWORK_TIME
                and self.max_service_time is None
            ):
                raise ValueError("MCLP 在 network_time 模式下必须传入 max_service_time")
        if (
            self.distance_type == DistanceType.NETWORK_TIME
            and self.max_service_time is None
        ):
            raise ValueError(
                "distance_type 为 network_time 时必须传入 max_service_time"
            )
        if (
            self.candidate_source == CandidateSource.CANDIDATE_SET
            and self.candidate_set_id is None
        ):
            raise ValueError(
                "candidate_source 为 candidate_set 时必须传入 candidate_set_id"
            )
        if self.model_type == SitingModelType.MULTI_OBJECTIVE:
            required = {
                "coverage_weight",
                "cost_weight",
                "distance_weight",
                "fairness_weight",
            }
            missing = [name for name in required if name not in self.parameters]
            if missing:
                raise ValueError(f"multi_objective 缺少参数: {', '.join(missing)}")
        return self


class SitingOptimizeBusinessRequest(BaseModel):
    scheme_name: str = Field(..., min_length=1, max_length=100)
    candidate_set_id: int = Field(..., gt=0, description="候选点集 ID")
    administrative_region: Optional[str] = Field(default=None, max_length=100)
    generation_method: Optional[str] = Field(default=None, max_length=50)
    model_type: SitingModelType = Field(default=SitingModelType.P_MEDIAN)
    site_count: int = Field(..., gt=0, description="建设站点数量")
    distance_type: DistanceType = Field(default=DistanceType.EUCLIDEAN)
    service_radius: Optional[float] = Field(
        default=None, ge=0, description="服务半径，单位米"
    )
    max_service_time: Optional[float] = Field(
        default=None, ge=0, description="最大服务时间，单位分钟"
    )
    budget: Optional[float] = Field(default=None, gt=0, description="投资预算")
    planning_preference: Optional[str] = Field(default=None, max_length=50)
    calculation_mode: Optional[str] = Field(default=None, max_length=50)
    max_candidates: Optional[int] = Field(default=300, gt=0, le=5000)
    max_demands: Optional[int] = Field(default=1000, gt=0, le=20000)
    save_scheme: bool = Field(default=True)

    @model_validator(mode="after")
    def validate_business_params(self) -> "SitingOptimizeBusinessRequest":
        if self.model_type == SitingModelType.MULTI_OBJECTIVE:
            raise ValueError("multi_objective 当前阶段暂不开放")
        if self.model_type == SitingModelType.MCLP:
            if (
                self.distance_type
                in {DistanceType.EUCLIDEAN, DistanceType.NETWORK_DISTANCE}
                and self.service_radius is None
            ):
                raise ValueError("MCLP 需要设置服务半径 service_radius")
            if (
                self.distance_type == DistanceType.NETWORK_TIME
                and self.max_service_time is None
            ):
                raise ValueError("MCLP 在 network_time 模式下需要设置 max_service_time")
        if (
            self.distance_type == DistanceType.NETWORK_TIME
            and self.max_service_time is None
        ):
            raise ValueError("network_time 模式下需要设置 max_service_time")
        return self

    def to_internal_request(self) -> SitingOptimizeRequest:
        demand_district = (
            None
            if self.administrative_region in {None, "", "武汉市"}
            else self.administrative_region
        )
        return SitingOptimizeRequest(
            model_type=self.model_type,
            site_count=self.site_count,
            service_radius=self.service_radius,
            budget=self.budget,
            demand_weight_field="demand_score",
            distance_type=self.distance_type,
            max_service_time=self.max_service_time,
            candidate_source=CandidateSource.CANDIDATE_SET,
            candidate_set_id=self.candidate_set_id,
            scheme_name=self.scheme_name,
            calculation_mode=self.calculation_mode,
            planning_preference=self.planning_preference,
            parameters={},
            demand_district=demand_district,
            candidate_district=demand_district,
            max_candidates=self.max_candidates,
            max_demands=self.max_demands,
            save_scheme=self.save_scheme,
        )


class SchemeSummary(BaseModel):
    scheme_id: Optional[int] = None
    scheme_name: str
    model_type: str
    model_status: str
    site_count: int
    runtime_seconds: float
    objective_value: float
    created_at: datetime


class SelectedSite(BaseModel):
    site_id: int
    name: Optional[str] = None
    longitude: float
    latitude: float
    x: Optional[float] = None
    y: Optional[float] = None
    demand_score: Optional[float] = None
    assigned_demand: float = 0
    service_count: int = 0
    estimated_cost: float = 0
    is_new_site: bool = True
    district: Optional[str] = None
    recommendation_level: Optional[str] = None
    geometry: PointGeometry


class ExistingStation(BaseModel):
    station_id: int
    name: Optional[str] = None
    district: Optional[str] = None
    longitude: float
    latitude: float
    service_count: Optional[int] = None
    geometry: PointGeometry


class DemandPoint(BaseModel):
    demand_id: int
    name: Optional[str] = None
    district: Optional[str] = None
    longitude: float
    latitude: float
    demand_weight: float
    demand_score: Optional[float] = None
    geometry: PointGeometry


class CandidatePoint(BaseModel):
    site_id: int
    name: Optional[str] = None
    district: Optional[str] = None
    longitude: float
    latitude: float
    x: Optional[float] = None
    y: Optional[float] = None
    demand_score: Optional[float] = None
    candidate_source: str
    geometry: PointGeometry


class AssignmentLine(BaseModel):
    demand_id: int
    site_id: int
    distance: float
    travel_time: Optional[float] = None
    demand_weight: float
    geometry: LineGeometry


class SitingMetrics(BaseModel):
    total_demand: float
    covered_demand: float
    coverage_rate: float
    average_distance: float
    maximum_distance: float
    average_travel_time: Optional[float] = None
    maximum_travel_time: Optional[float] = None
    total_cost: float
    cost_per_site: float
    cost_per_covered_demand: float
    fairness_index: Optional[float] = None
    uncovered_demand_count: int = 0
    total_demand_points: int = 0
    covered_demand_points: int = 0
    sampled_demand_points: int = 0


class SitingResultData(BaseModel):
    scheme: SchemeSummary
    demand_points: List[DemandPoint]
    existing_stations: List[ExistingStation] = Field(default_factory=list)
    selected_sites: List[SelectedSite]
    assignment_lines: List[AssignmentLine]
    metrics: SitingMetrics
    map_result: MapResult


class SitingOptimizeResponse(BaseApiResponse):
    data: SitingResultData


class SitingCandidateQuery(BaseModel):
    candidate_source: CandidateSource = Field(default=CandidateSource.DEMAND_POINTS)
    demand_weight_field: str = Field(default="demand_score")
    demand_district: Optional[str] = Field(default=None, max_length=100)
    candidate_district: Optional[str] = Field(default=None, max_length=100)
    max_candidates: Optional[int] = Field(default=300, gt=0, le=5000)
    max_demands: Optional[int] = Field(default=1000, gt=0, le=20000)


class SitingCandidateData(BaseModel):
    candidate_source: str
    demand_count: int
    candidate_count: int
    candidates: List[CandidatePoint]


class SitingCandidateResponse(BaseApiResponse):
    data: SitingCandidateData


class CandidateGenerationMethod(str, Enum):
    GRID = "grid"
    POI = "poi"
    DEMAND_POINTS = "demand_points"


class CandidateGenerationRefreshRequest(BaseModel):
    generation_method: CandidateGenerationMethod
    administrative_region: Optional[str] = None


class CandidateSiteCreateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=255)
    longitude: float = Field(..., ge=-180, le=180)
    latitude: float = Field(..., ge=-90, le=90)
    administrative_region: Optional[str] = Field(default=None, max_length=100)


class CandidateSiteUpdateItem(BaseModel):
    candidate_id: int = Field(..., gt=0)
    name: Optional[str] = Field(default=None, max_length=255)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    is_valid: Optional[bool] = None
    is_enabled: Optional[bool] = None
    is_deleted: Optional[bool] = None


class CandidateSiteBatchUpdateRequest(BaseModel):
    updates: List[CandidateSiteUpdateItem] = Field(..., min_length=1, max_length=200)


class SitingSchemeListRequest(BaseModel):
    model_type: Optional[SitingModelType] = None
    scheme_name: Optional[str] = None
    created_at: Optional[str] = None


class SitingSchemeRenameRequest(BaseModel):
    scheme_name: str = Field(..., min_length=1, max_length=100)


class SitingSchemeCompareRequest(BaseModel):
    scheme_ids: List[int] = Field(..., min_length=1, max_length=20)


class LegacySchemeResultItem(BaseModel):
    algorithm: str = Field(..., min_length=1, max_length=100)
    category: Optional[str] = Field(default=None, max_length=100)
    base_weight: float = 0
    final_score: float = 0
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


class LegacySchemeImportRequest(BaseModel):
    report_id: int = Field(..., gt=0)
    report_name: str = Field(..., min_length=1, max_length=100)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    results: List[LegacySchemeResultItem] = Field(..., min_length=1)


class SitingSchemeListItem(BaseModel):
    scheme_id: int
    scheme_name: str
    model_type: str
    model_status: str
    site_count: int
    objective_value: float
    coverage_rate: float
    average_distance: float
    maximum_distance: float
    total_cost: float
    fairness_index: Optional[float] = None
    created_at: datetime


class SitingSchemeListData(BaseModel):
    schemes: List[SitingSchemeListItem]


class SitingSchemeListResponse(BaseApiResponse):
    data: SitingSchemeListData


class SitingSchemeDetailResponse(BaseApiResponse):
    data: SitingResultData


class SitingSchemeAnalysisRequest(BaseModel):
    analysis_type: Literal["buffer", "network_distance", "network_time"] = "buffer"
    distance_value: float = Field(default=1500, gt=0, allow_inf_nan=False)
    distance_unit: Literal["meter", "kilometer", "minute"] = "meter"

    @model_validator(mode="after")
    def validate_service_unit(self) -> "SitingSchemeAnalysisRequest":
        if self.analysis_type == "network_time":
            # Older clients sent the default "meter" even for time thresholds.
            if self.distance_unit == "kilometer":
                raise ValueError("路网时间请使用 minute")
            self.distance_unit = "minute"
        elif self.distance_unit == "minute":
            raise ValueError("距离分析请使用 meter 或 kilometer")
        return self


class SitingSchemeAnalysisData(BaseModel):
    scheme_id: int
    scheme_name: str
    analysis_type: str
    generated_at: datetime
    summary: Dict[str, Any]
    map_result: Dict[str, Any]


class SitingSchemeAnalysisResponse(BaseApiResponse):
    data: SitingSchemeAnalysisData


class SitingSchemeCompareItem(BaseModel):
    scheme_id: int
    scheme_name: str
    model_type: str
    metrics: Dict[str, Any]


class SitingSchemeCompareData(BaseModel):
    schemes: List[SitingSchemeCompareItem]
    metric_names: List[str]
    weights: Dict[str, float] = Field(default_factory=dict)
    score_method: str = "AHP"
    ahp: Dict[str, Any] = Field(default_factory=dict)
    comparison: List[Dict[str, Any]]
    best_scheme: Dict[str, Any] = Field(default_factory=dict)


class SitingSchemeCompareResponse(BaseApiResponse):
    data: SitingSchemeCompareData


class SitingDeleteResponse(BaseApiResponse):
    data: Dict[str, Any]


class ErrorResponse(BaseModel):
    success: bool = False
    message: str
    detail: Dict[str, Any] = Field(default_factory=dict)
