from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.schemas.station_input import StationInput


def ensure_input_schema(db: Session) -> None:
    statements = (
        "CREATE SCHEMA IF NOT EXISTS ev_input",
        """
        CREATE TABLE IF NOT EXISTS ev_input.stations (
            id BIGSERIAL PRIMARY KEY,
            station_code VARCHAR(64) NOT NULL UNIQUE,
            name VARCHAR(160) NOT NULL,
            district VARCHAR(40) NOT NULL,
            address VARCHAR(240) NOT NULL,
            longitude DOUBLE PRECISION NOT NULL,
            latitude DOUBLE PRECISION NOT NULL,
            geom geometry(Point, 4326) NOT NULL,
            operator_name VARCHAR(120),
            station_type VARCHAR(40) NOT NULL DEFAULT '公共充电站',
            status VARCHAR(24) NOT NULL DEFAULT '运营',
            parking_spaces INTEGER NOT NULL DEFAULT 0 CHECK (parking_spaces >= 0),
            total_power_kw NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (total_power_kw >= 0),
            opening_hours VARCHAR(80),
            contact_phone VARCHAR(40),
            notes VARCHAR(1000),
            is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ev_input.charger_inventory (
            id BIGSERIAL PRIMARY KEY,
            station_id BIGINT NOT NULL REFERENCES ev_input.stations(id) ON DELETE CASCADE,
            charger_type VARCHAR(12) NOT NULL CHECK (charger_type IN ('AC', 'DC')),
            quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
            UNIQUE (station_id, charger_type)
        )
        """,
        "CREATE INDEX IF NOT EXISTS ix_ev_input_stations_geom ON ev_input.stations USING GIST (geom)",
        "CREATE INDEX IF NOT EXISTS ix_ev_input_stations_district ON ev_input.stations (district)",
    )
    for statement in statements:
        db.execute(text(statement))
    db.commit()


def list_stations(db: Session) -> list[dict[str, Any]]:
    ensure_input_schema(db)
    rows = (
        db.execute(text(_station_select() + " ORDER BY s.updated_at DESC, s.id DESC"))
        .mappings()
        .all()
    )
    return [_serialize_station(row) for row in rows]


def create_station(db: Session, payload: StationInput) -> dict[str, Any]:
    ensure_input_schema(db)
    values = _station_values(payload)
    try:
        station_id = db.execute(
            text(
                """
                INSERT INTO ev_input.stations (
                    station_code, name, district, address, longitude, latitude, geom,
                    operator_name, station_type, status, parking_spaces, total_power_kw,
                    opening_hours, contact_phone, notes
                ) VALUES (
                    :station_code, :name, :district, :address, :longitude, :latitude,
                    ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326),
                    :operator_name, :station_type, :status, :parking_spaces, :total_power_kw,
                    :opening_hours, :contact_phone, :notes
                ) RETURNING id
                """
            ),
            values,
        ).scalar_one()
        _replace_inventory(db, station_id, payload)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("站点编码已存在") from exc
    return get_station(db, station_id)


def update_station(
    db: Session, station_id: int, payload: StationInput
) -> dict[str, Any]:
    ensure_input_schema(db)
    values = _station_values(payload) | {"station_id": station_id}
    try:
        updated_id = db.execute(
            text(
                """
                UPDATE ev_input.stations SET
                    station_code = :station_code,
                    name = :name,
                    district = :district,
                    address = :address,
                    longitude = :longitude,
                    latitude = :latitude,
                    geom = ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326),
                    operator_name = :operator_name,
                    station_type = :station_type,
                    status = :status,
                    parking_spaces = :parking_spaces,
                    total_power_kw = :total_power_kw,
                    opening_hours = :opening_hours,
                    contact_phone = :contact_phone,
                    notes = :notes,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = :station_id AND is_deleted = FALSE
                RETURNING id
                """
            ),
            values,
        ).scalar_one_or_none()
        if updated_id is None:
            raise KeyError("记录不存在")
        _replace_inventory(db, station_id, payload)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("站点编码已存在") from exc
    return get_station(db, station_id)


def import_stations(db: Session, payloads: list[StationInput]) -> dict[str, int]:
    ensure_input_schema(db)
    created = 0
    updated = 0
    upsert_sql = text(
        """
        INSERT INTO ev_input.stations (
            station_code, name, district, address, longitude, latitude, geom,
            operator_name, station_type, status, parking_spaces, total_power_kw,
            opening_hours, contact_phone, notes
        ) VALUES (
            :station_code, :name, :district, :address, :longitude, :latitude,
            ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326),
            :operator_name, :station_type, :status, :parking_spaces, :total_power_kw,
            :opening_hours, :contact_phone, :notes
        )
        ON CONFLICT (station_code) DO UPDATE SET
            name = EXCLUDED.name,
            district = EXCLUDED.district,
            address = EXCLUDED.address,
            longitude = EXCLUDED.longitude,
            latitude = EXCLUDED.latitude,
            geom = EXCLUDED.geom,
            operator_name = EXCLUDED.operator_name,
            station_type = EXCLUDED.station_type,
            status = EXCLUDED.status,
            parking_spaces = EXCLUDED.parking_spaces,
            total_power_kw = EXCLUDED.total_power_kw,
            opening_hours = EXCLUDED.opening_hours,
            contact_phone = EXCLUDED.contact_phone,
            notes = EXCLUDED.notes,
            is_deleted = FALSE,
            updated_at = CURRENT_TIMESTAMP
        RETURNING id
        """
    )
    try:
        for payload in payloads:
            station_code = payload.station_code.strip()
            exists = db.execute(
                text(
                    "SELECT id FROM ev_input.stations WHERE station_code = :station_code"
                ),
                {"station_code": station_code},
            ).scalar_one_or_none()
            station_id = db.execute(upsert_sql, _station_values(payload)).scalar_one()
            _replace_inventory(db, station_id, payload)
            if exists is None:
                created += 1
            else:
                updated += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"total": len(payloads), "created": created, "updated": updated}


def delete_station(db: Session, station_id: int) -> None:
    ensure_input_schema(db)
    deleted_id = db.execute(
        text(
            """
            UPDATE ev_input.stations
            SET is_deleted = TRUE, updated_at = CURRENT_TIMESTAMP
            WHERE id = :station_id AND is_deleted = FALSE
            RETURNING id
            """
        ),
        {"station_id": station_id},
    ).scalar_one_or_none()
    if deleted_id is None:
        db.rollback()
        raise KeyError("记录不存在")
    db.commit()


def get_station(db: Session, station_id: int) -> dict[str, Any]:
    row = (
        db.execute(
            text(_station_select("s.id = :station_id")),
            {"station_id": station_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise KeyError("记录不存在")
    return _serialize_station(row)


def _station_select(extra_where: str | None = None) -> str:
    where = "s.is_deleted = FALSE"
    if extra_where:
        where += f" AND {extra_where}"
    return f"""
        SELECT
            s.id, s.station_code, s.name, s.district, s.address,
            s.longitude, s.latitude, s.operator_name, s.station_type,
            s.status, s.parking_spaces, s.total_power_kw,
            s.opening_hours, s.contact_phone, s.notes,
            s.created_at, s.updated_at,
            COALESCE(MAX(c.quantity) FILTER (WHERE c.charger_type = 'AC'), 0) AS ac_charger_count,
            COALESCE(MAX(c.quantity) FILTER (WHERE c.charger_type = 'DC'), 0) AS dc_charger_count
        FROM ev_input.stations s
        LEFT JOIN ev_input.charger_inventory c ON c.station_id = s.id
        WHERE {where}
        GROUP BY s.id
    """


def _station_values(payload: StationInput) -> dict[str, Any]:
    values = payload.model_dump(exclude={"ac_charger_count", "dc_charger_count"})
    for key, value in values.items():
        if isinstance(value, str):
            values[key] = value.strip() or None
    values["station_code"] = payload.station_code.strip()
    values["name"] = payload.name.strip()
    values["district"] = payload.district.strip()
    values["address"] = payload.address.strip()
    return values


def _replace_inventory(db: Session, station_id: int, payload: StationInput) -> None:
    db.execute(
        text("DELETE FROM ev_input.charger_inventory WHERE station_id = :station_id"),
        {"station_id": station_id},
    )
    db.execute(
        text(
            """
            INSERT INTO ev_input.charger_inventory (station_id, charger_type, quantity)
            VALUES (:station_id, 'AC', :ac_count), (:station_id, 'DC', :dc_count)
            """
        ),
        {
            "station_id": station_id,
            "ac_count": payload.ac_charger_count,
            "dc_count": payload.dc_charger_count,
        },
    )


def _serialize_station(row: Any) -> dict[str, Any]:
    result = dict(row)
    result["id"] = int(result["id"])
    result["ac_charger_count"] = int(result["ac_charger_count"])
    result["dc_charger_count"] = int(result["dc_charger_count"])
    result["total_power_kw"] = float(result["total_power_kw"])
    return result
