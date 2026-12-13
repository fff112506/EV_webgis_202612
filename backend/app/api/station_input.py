from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.station_input import StationInput
from app.services.station_input_service import (
    create_station,
    delete_station,
    import_stations,
    list_stations,
    update_station,
)

router = APIRouter(prefix="/api/v1/input", tags=["数据输入管理"])

DISTRICTS = (
    "江岸区",
    "江汉区",
    "硚口区",
    "汉阳区",
    "武昌区",
    "青山区",
    "洪山区",
    "东西湖区",
    "汉南区",
    "蔡甸区",
    "江夏区",
    "黄陂区",
    "新洲区",
)

COLUMN_ALIASES = {
    "station_code": (
        "站点编码",
        "充电站编码",
        "编码",
        "station_code",
        "station_id",
        "id",
    ),
    "name": ("站点名称", "充电站名称", "名称", "name", "station_name"),
    "district": ("所属行政区", "行政区", "所属区", "district", "region"),
    "address": ("详细地址", "站点地址", "地址", "address", "station_address"),
    "longitude": ("经度", "longitude", "lng", "wgs84_lng", "station_lng"),
    "latitude": ("纬度", "latitude", "lat", "wgs84_lat", "station_lat"),
    "operator_name": ("运营商", "运营商名称", "operator", "operator_name"),
    "station_type": ("站点类型", "充电站类型", "station_type", "type"),
    "status": ("运营状态", "站点状态", "status", "station_status"),
    "parking_spaces": ("停车位数量", "停车位", "park_nums", "parking_spaces"),
    "ac_charger_count": ("交流桩数量", "交流桩", "ac_count", "ac_charger_count"),
    "dc_charger_count": ("直流桩数量", "直流桩", "dc_count", "dc_charger_count"),
    "total_power_kw": ("总功率", "总功率kw", "total_power", "total_power_kw"),
    "opening_hours": ("营业时间", "运营时间", "opening_hours", "business_hours"),
    "contact_phone": ("联系电话", "站点电话", "contact_phone", "station_tel"),
    "notes": ("备注", "说明", "notes", "remark"),
}


@router.get("/stations")
def get_input_stations(db: Session = Depends(get_db)) -> dict:
    return {"code": 0, "message": "success", "data": list_stations(db)}


@router.post("/stations", status_code=status.HTTP_201_CREATED)
def post_input_station(payload: StationInput, db: Session = Depends(get_db)) -> dict:
    try:
        data = create_station(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"code": 0, "message": "保存成功", "data": data}


@router.post("/stations/import")
async def import_input_stations(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".xlsx", ".csv"}:
        raise HTTPException(status_code=400, detail="仅支持 .xlsx 和 .csv 文件")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件不能超过 10 MB")

    try:
        frame = _read_table(content, suffix)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"表格读取失败：{exc}") from exc

    mapping = _match_columns(frame.columns)
    missing = [
        field
        for field in ("station_code", "name", "address", "longitude", "latitude")
        if field not in mapping
    ]
    if missing:
        raise HTTPException(
            status_code=422, detail=f"缺少必要字段：{', '.join(missing)}"
        )

    records: list[StationInput] = []
    errors: list[str] = []
    for row_number, (_, row) in enumerate(frame.dropna(how="all").iterrows(), start=2):
        try:
            values = _row_values(row, mapping)
            records.append(StationInput(**values))
        except (TypeError, ValueError, ValidationError):
            errors.append(f"第 {row_number} 行数据不完整或数值不正确")

    if errors:
        raise HTTPException(status_code=422, detail="；".join(errors[:8]))
    if not records:
        raise HTTPException(status_code=422, detail="没有识别到可导入的数据行")

    result = import_stations(db, records)
    result["recognized_columns"] = {
        field: str(column) for field, column in mapping.items()
    }
    return {"code": 0, "message": "导入成功", "data": result}


@router.put("/stations/{station_id}")
def put_input_station(
    station_id: int,
    payload: StationInput,
    db: Session = Depends(get_db),
) -> dict:
    try:
        data = update_station(db, station_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
    return {"code": 0, "message": "更新成功", "data": data}


@router.delete("/stations/{station_id}")
def remove_input_station(station_id: int, db: Session = Depends(get_db)) -> dict:
    try:
        delete_station(db, station_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
    return {"code": 0, "message": "已停用并移出列表", "data": {"id": station_id}}


def _read_table(content: bytes, suffix: str) -> pd.DataFrame:
    if suffix == ".xlsx":
        return pd.read_excel(BytesIO(content), engine="openpyxl")
    try:
        text_content = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text_content = content.decode("gb18030")
    return pd.read_csv(StringIO(text_content))


def _normalize_header(value: Any) -> str:
    text_value = str(value).strip().lower()
    for character in " _-（）()【】[]/\\":
        text_value = text_value.replace(character, "")
    return text_value


def _match_columns(columns: Any) -> dict[str, Any]:
    normalized_columns = {_normalize_header(column): column for column in columns}
    mapping: dict[str, Any] = {}
    for field, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            column = normalized_columns.get(_normalize_header(alias))
            if column is not None:
                mapping[field] = column
                break
    return mapping


def _clean_cell(value: Any) -> Any:
    if pd.isna(value):
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _text_cell(value: Any, default: str | None = None) -> str | None:
    value = _clean_cell(value)
    if value is None:
        return default
    return str(value).strip() or default


def _number_cell(value: Any, default: float = 0) -> float:
    value = _clean_cell(value)
    if value in (None, ""):
        return default
    return float(value)


def _row_values(row: pd.Series, mapping: dict[str, Any]) -> dict[str, Any]:
    raw = {field: _clean_cell(row[column]) for field, column in mapping.items()}
    address = _text_cell(raw.get("address"), "") or ""
    district = _text_cell(raw.get("district"))
    if not district:
        district = next((item for item in DISTRICTS if item in address), None)
    if not district:
        raise ValueError("district is required")

    return {
        "station_code": _text_cell(raw.get("station_code"), ""),
        "name": _text_cell(raw.get("name"), ""),
        "district": district,
        "address": address,
        "longitude": _number_cell(raw.get("longitude")),
        "latitude": _number_cell(raw.get("latitude")),
        "operator_name": _text_cell(raw.get("operator_name")),
        "station_type": _text_cell(raw.get("station_type"), "公共充电站"),
        "status": _text_cell(raw.get("status"), "运营"),
        "parking_spaces": int(_number_cell(raw.get("parking_spaces"))),
        "ac_charger_count": int(_number_cell(raw.get("ac_charger_count"))),
        "dc_charger_count": int(_number_cell(raw.get("dc_charger_count"))),
        "total_power_kw": _number_cell(raw.get("total_power_kw")),
        "opening_hours": _text_cell(raw.get("opening_hours")),
        "contact_phone": _text_cell(raw.get("contact_phone")),
        "notes": _text_cell(raw.get("notes")),
    }
