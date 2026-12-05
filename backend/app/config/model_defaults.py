from copy import deepcopy
from typing import Any, Dict, List, Optional

DEFAULT_DEMAND_WEIGHT_FIELD = "demand_score"
DEFAULT_MAX_DEMANDS = 1000
DEFAULT_MAX_CANDIDATES = 300

BUSINESS_FIELD_CATALOG: Dict[str, Dict[str, Any]] = {
    "site_count": {
        "field": "site_count",
        "label": "建设站点数量",
        "control": "number",
        "required": True,
        "group": "basic",
        "min": 1,
        "step": 1,
    },
    "distance_type": {
        "field": "distance_type",
        "label": "距离类型",
        "control": "select",
        "required": False,
        "group": "advanced",
        "options": [
            {"label": "欧氏距离", "value": "euclidean"},
            {"label": "网络距离", "value": "network_distance"},
            {"label": "网络时间", "value": "network_time"},
        ],
    },
    "service_radius": {
        "field": "service_radius",
        "label": "服务半径（米）",
        "control": "number",
        "required": False,
        "group": "advanced",
        "min": 0,
        "step": 100,
        "show_when": {
            "distance_type": ["euclidean", "network_distance"],
        },
    },
    "max_service_time": {
        "field": "max_service_time",
        "label": "最大服务时间（分钟）",
        "control": "number",
        "required": False,
        "group": "advanced",
        "min": 0,
        "step": 1,
        "show_when": {
            "distance_type": ["network_time"],
        },
    },
    "calculation_mode": {
        "field": "calculation_mode",
        "label": "计算模式",
        "control": "select",
        "required": False,
        "group": "basic",
        "options": [
            {"label": "快速", "value": "fast"},
            {"label": "标准", "value": "standard"},
            {"label": "精细", "value": "precise"},
        ],
    },
    "planning_preference": {
        "field": "planning_preference",
        "label": "规划偏好",
        "control": "select",
        "required": False,
        "group": "basic",
        "options": [
            {"label": "覆盖优先", "value": "coverage_first"},
            {"label": "均衡规划", "value": "balanced"},
            {"label": "分散布局", "value": "dispersed"},
            {"label": "距离优先", "value": "distance_first"},
            {"label": "综合均衡", "value": "comprehensive_balanced"},
        ],
    },
    "dynamic_max_dist_km": {
        "field": "dynamic_max_dist_km",
        "label": "最大服务距离（公里）",
        "control": "number",
        "required": False,
        "group": "advanced",
        "min": 0,
        "step": 0.1,
        "readonly": True,
    },
    "dynamic_min_spacing_meter": {
        "field": "dynamic_min_spacing_meter",
        "label": "最小站点间距（米）",
        "control": "number",
        "required": False,
        "group": "advanced",
        "min": 0,
        "step": 100,
        "readonly": True,
    },
}

MODEL_DEFAULTS: Dict[str, Dict[str, Dict[str, Any]]] = {
    "simulated_annealing": {
        "fast": {
            "sa_max_iter": 300,
            "sa_initial_temp": 300.0,
            "sa_cooling_rate": 0.95,
        },
        "standard": {
            "sa_max_iter": 1000,
            "sa_initial_temp": 500.0,
            "sa_cooling_rate": 0.98,
        },
        "precise": {
            "sa_max_iter": 3000,
            "sa_initial_temp": 800.0,
            "sa_cooling_rate": 0.995,
        },
    },
    "dynamic_game": {
        "coverage_first": {
            "dynamic_w_coverage": 85.0,
            "dynamic_min_spacing_meter": 500.0,
            "dynamic_grid_limit": 2000.0,
            "dynamic_avg_charge_time_min": 45.0,
            "dynamic_max_dist_km": 4.0,
        },
        "balanced": {
            "dynamic_w_coverage": 70.0,
            "dynamic_min_spacing_meter": 800.0,
            "dynamic_grid_limit": 2000.0,
            "dynamic_avg_charge_time_min": 45.0,
            "dynamic_max_dist_km": 3.0,
        },
        "dispersed": {
            "dynamic_w_coverage": 55.0,
            "dynamic_min_spacing_meter": 1200.0,
            "dynamic_grid_limit": 2000.0,
            "dynamic_avg_charge_time_min": 45.0,
            "dynamic_max_dist_km": 3.0,
        },
    },
    "nsga2": {
        "fast": {
            "nsga2_population_size": 20,
            "nsga2_generations": 20,
        },
        "standard": {
            "nsga2_population_size": 40,
            "nsga2_generations": 50,
        },
        "precise": {
            "nsga2_population_size": 80,
            "nsga2_generations": 100,
        },
    },
}

MODEL_METADATA: List[Dict[str, Any]] = [
    {
        "model_type": "p_median",
        "name": "P-median",
        "display_name": "整体服务距离优化",
        "category": "基础模型",
        "description": "最小化需求点到充电站的加权距离。",
        "enabled": True,
        "supported_business_fields": [
            "site_count",
            "distance_type",
            "max_service_time",
        ],
        "default_calculation_mode": None,
        "default_planning_preference": None,
    },
    {
        "model_type": "mclp",
        "name": "MCLP",
        "display_name": "最大需求覆盖",
        "category": "基础模型",
        "description": "在给定站点数量下尽量覆盖更多需求。",
        "enabled": True,
        "supported_business_fields": [
            "site_count",
            "distance_type",
            "service_radius",
            "max_service_time",
        ],
        "default_calculation_mode": None,
        "default_planning_preference": None,
    },
    {
        "model_type": "k_center",
        "name": "K-center",
        "display_name": "改善最远服务区域",
        "category": "基础模型",
        "description": "降低最远需求点的服务距离。",
        "enabled": True,
        "supported_business_fields": [
            "site_count",
            "distance_type",
            "max_service_time",
        ],
        "default_calculation_mode": None,
        "default_planning_preference": None,
    },
    {
        "model_type": "kmeans",
        "name": "K-means",
        "display_name": "需求空间聚类布局",
        "category": "基础模型",
        "description": "根据需求分布形成服务中心，再映射到最近候选点。",
        "enabled": True,
        "supported_business_fields": ["site_count"],
        "default_calculation_mode": None,
        "default_planning_preference": None,
    },
    {
        "model_type": "simulated_annealing",
        "name": "Simulated Annealing",
        "display_name": "智能搜索优质方案",
        "category": "智能优化模型",
        "description": "通过启发式搜索持续改进选址组合。",
        "enabled": True,
        "supported_business_fields": ["site_count", "calculation_mode"],
        "default_calculation_mode": "standard",
        "default_planning_preference": None,
    },
    {
        "model_type": "dynamic_game",
        "name": "Dynamic Game",
        "display_name": "覆盖与布局协同",
        "category": "智能优化模型",
        "description": "综合考虑覆盖效果与站点空间分布。",
        "enabled": True,
        "supported_business_fields": [
            "site_count",
            "planning_preference",
            "dynamic_max_dist_km",
            "dynamic_min_spacing_meter",
        ],
        "default_calculation_mode": None,
        "default_planning_preference": "balanced",
    },
    {
        "model_type": "nsga2",
        "name": "NSGA-II",
        "display_name": "多目标方案优化",
        "category": "智能优化模型",
        "description": "在多个规划目标之间寻找平衡方案。",
        "enabled": True,
        "supported_business_fields": ["site_count", "calculation_mode"],
        "default_calculation_mode": "standard",
        "default_planning_preference": None,
    },
    {
        "model_type": "multi_objective",
        "name": "Multi Objective",
        "display_name": "综合多目标模型",
        "category": "未开放模型",
        "description": "开发中，当前阶段不对前端开放。",
        "enabled": False,
        "supported_business_fields": [],
        "default_calculation_mode": None,
        "default_planning_preference": None,
    },
]


def _build_fields(field_names: List[str]) -> List[Dict[str, Any]]:
    fields: List[Dict[str, Any]] = []
    for field_name in field_names:
        config = BUSINESS_FIELD_CATALOG.get(field_name)
        if config:
            fields.append(deepcopy(config))
    return fields


def _filter_planning_options(
    model_type: str, field_config: Dict[str, Any]
) -> Dict[str, Any]:
    filtered = deepcopy(field_config)
    if field_config["field"] != "planning_preference":
        return filtered

    if model_type == "dynamic_game":
        allowed = {"coverage_first", "balanced", "dispersed"}
    elif model_type == "nsga2":
        allowed = {"coverage_first", "distance_first", "comprehensive_balanced"}
    else:
        allowed = set()

    filtered["options"] = [
        option for option in filtered["options"] if option["value"] in allowed
    ]
    return filtered


def get_model_metadata() -> List[Dict[str, Any]]:
    models: List[Dict[str, Any]] = []
    for item in MODEL_METADATA:
        model_item = deepcopy(item)
        model_item["business_fields"] = [
            _filter_planning_options(model_item["model_type"], field_config)
            for field_config in _build_fields(model_item["supported_business_fields"])
        ]
        models.append(model_item)
    return models


def get_model_catalog() -> Dict[str, Any]:
    models = get_model_metadata()
    grouped_models = {
        "basic": [
            item
            for item in models
            if item["category"] == "基础模型" and item["enabled"]
        ],
        "intelligent": [
            item
            for item in models
            if item["category"] == "智能优化模型" and item["enabled"]
        ],
        "disabled": [item for item in models if not item["enabled"]],
    }
    return {
        "models": models,
        "model_groups": grouped_models,
        "field_catalog": deepcopy(BUSINESS_FIELD_CATALOG),
        "default_values": {
            "demand_weight_field": DEFAULT_DEMAND_WEIGHT_FIELD,
            "max_demands": DEFAULT_MAX_DEMANDS,
            "max_candidates": DEFAULT_MAX_CANDIDATES,
        },
        "recommended_model": "p_median",
    }


def resolve_model_parameters(
    model_type: str,
    calculation_mode: Optional[str],
    planning_preference: Optional[str],
    explicit_parameters: Dict[str, Any],
) -> Dict[str, Any]:
    resolved: Dict[str, Any] = {}

    if model_type in {"simulated_annealing", "nsga2"}:
        mode = calculation_mode or "standard"
        resolved.update(MODEL_DEFAULTS[model_type][mode])
    elif model_type == "dynamic_game":
        preference = planning_preference or "balanced"
        resolved.update(MODEL_DEFAULTS[model_type][preference])

    resolved.update(explicit_parameters)
    return resolved
