from pydantic import BaseModel, Field


class StationInput(BaseModel):
    station_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    district: str = Field(min_length=1, max_length=40)
    address: str = Field(min_length=1, max_length=240)
    longitude: float = Field(ge=113.0, le=116.0)
    latitude: float = Field(ge=29.0, le=32.0)
    operator_name: str | None = Field(default=None, max_length=120)
    station_type: str = Field(default="公共充电站", max_length=40)
    status: str = Field(default="运营", max_length=24)
    parking_spaces: int = Field(default=0, ge=0, le=100000)
    ac_charger_count: int = Field(default=0, ge=0, le=100000)
    dc_charger_count: int = Field(default=0, ge=0, le=100000)
    total_power_kw: float = Field(default=0, ge=0, le=10000000)
    opening_hours: str | None = Field(default=None, max_length=80)
    contact_phone: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)
