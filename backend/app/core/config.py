from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """项目环境配置"""

    # ==========================
    # FastAPI
    # ==========================
    app_name: str = "Wuhan EV Charging Platform Backend"
    app_env: str = "development"

    # ==========================
    # GeoServer 与道路网络
    community_geoserver_wms_url: str = "http://100.87.199.45:8080/geoserver/wuhan_ev/wms"
    coverage_road_buffer_m: float = Field(default=50, gt=0, le=1000)
    coverage_snap_tolerance_m: float = Field(default=300, gt=0, le=5000)
    coverage_connector_speed_kmh: float = Field(default=5, gt=0)
    coverage_network_cache_seconds: float = Field(default=300, ge=0)

    # 仅容忍同址坐标采集偏差，非服务半径或规划间距。
    legacy_station_tolerance_m: float = Field(default=10, ge=0)
    legacy_parking_priority_m: float = Field(default=100, ge=0)
    legacy_poi_cache_seconds: float = Field(default=300, ge=0)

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
