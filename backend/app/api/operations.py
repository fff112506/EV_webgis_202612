from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.operations_service import get_operations_dashboard, get_station_continuity

router = APIRouter(prefix="/api/v1/operations", tags=["订单空间分析"])


@router.get("/dashboard")
def operations_dashboard(db: Session = Depends(get_db)) -> dict:
    try:
        return get_operations_dashboard(db)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "运营订单数据库查询失败") from exc


@router.get("/stations/{station_id}/continuity")
def station_continuity(station_id: int, db: Session = Depends(get_db)) -> dict:
    try:
        return get_station_continuity(db, station_id)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "站点订单连续性查询失败") from exc


@router.get("/daily-orders")
def daily_station_orders(
    order_date: date | None = Query(default=None, description="统计日期，默认使用最新订单日期"),
    db: Session = Depends(get_db),
) -> dict:
    try:
        first_date, last_date = db.execute(text("""
            SELECT MIN(charge_beg_time)::date, MAX(charge_beg_time)::date
            FROM public.charging_order
        """)).one()
        selected_date = order_date or last_date
        rows = (
            db.execute(text("""
                WITH daily_orders AS (
                    SELECT station_id, COUNT(*) AS order_count
                    FROM public.charging_order
                    WHERE charge_beg_time >= CAST(:day AS date)
                      AND charge_beg_time < CAST(:day AS date) + INTERVAL '1 day'
                    GROUP BY station_id
                )
                SELECT
                    d.station_id,
                    d.order_count,
                    s.station_name,
                    s.wgs84_lng AS longitude,
                    s.wgs84_lat AS latitude
                FROM daily_orders d
                LEFT JOIN public.charging_station s ON s.id = d.station_id
                ORDER BY d.order_count DESC, d.station_id
            """), {"day": selected_date}).mappings().all()
            if first_date and selected_date and first_date <= selected_date <= last_date
            else []
        )
    except SQLAlchemyError as exc:
        raise HTTPException(503, "订单空间数据暂不可用，请稍后重试") from exc

    features = []
    total_orders = 0
    mapped_orders = 0
    for row in rows:
        count = int(row["order_count"])
        total_orders += count
        longitude, latitude = row["longitude"], row["latitude"]
        if longitude is None or latitude is None or not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
            continue
        mapped_orders += count
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
            "properties": {
                "station_id": row["station_id"],
                "station_name": row["station_name"],
                "order_date": selected_date.isoformat(),
                "order_count": count,
            },
        })

    return {
        "code": 0,
        "message": "success",
        "data": {"type": "FeatureCollection", "features": features},
        "summary": {
            "order_date": selected_date.isoformat() if selected_date else None,
            "first_date": first_date.isoformat() if first_date else None,
            "last_date": last_date.isoformat() if last_date else None,
            "total_orders": total_orders,
            "unlocated_orders": total_orders - mapped_orders,
        },
    }
