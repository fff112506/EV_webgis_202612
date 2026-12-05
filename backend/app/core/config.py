from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """项目环境配置"""

    # ==========================
    # FastAPI
    # ==========================
    app_name: str = "Wuhan EV Charging Platform Backend"
    app_env: str = "development"

    # ==========================
    # SuperMap
    # ==========================
    supermap_base_url: str
    supermap_map_service: str
    supermap_data_service: str
    supermap_spatial_service: str
    supermap_transportation_service: str = "transportationAnalyst-EV_Platform/rest"

    # Buffer 分析需要
    supermap_spatial_datasource: str
    supermap_charging_station_dataset: str
    supermap_transportation_network_dataset: str = "cWH_road_network@PostGIS_EV"

    request_timeout_seconds: float = 10.0

    # ==========================
    # PostgreSQL
    # ==========================
    postgres_host: str
    postgres_port: int = 5432
    postgres_database: str
    postgres_user: str
    postgres_password: str

    # ==========================
    # Pydantic 配置
    # ==========================
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ==========================
    # SuperMap Map URL
    # ==========================
    @property
    def supermap_map_url(self) -> str:
        return (
            f"{self.supermap_base_url.rstrip('/')}/"
            f"{self.supermap_map_service.lstrip('/')}"
        )

    # ==========================
    # SuperMap Data URL
    # ==========================
    @property
    def supermap_data_url(self) -> str:
        return (
            f"{self.supermap_base_url.rstrip('/')}/"
            f"{self.supermap_data_service.lstrip('/')}"
        )

    # ==========================
    # SuperMap Spatial URL
    # ==========================
    @property
    def supermap_spatial_url(self) -> str:
        return (
            f"{self.supermap_base_url.rstrip('/')}/"
            f"{self.supermap_spatial_service.lstrip('/')}"
        )

    @property
    def supermap_transportation_url(self) -> str:
        return (
            f"{self.supermap_base_url.rstrip('/')}/"
            f"{self.supermap_transportation_service.lstrip('/')}"
        )

    # ==========================
    # SuperMap Dataset
    # cWH_POI_EV_1@PostGIS_EV
    # ==========================
    @property
    def supermap_charging_station_dataset_name(self) -> str:
        return (
            f"{self.supermap_charging_station_dataset}"
            f"@{self.supermap_spatial_datasource}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
