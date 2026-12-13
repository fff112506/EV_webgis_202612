from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.spatiotemporal import ALL, get_spatiotemporal_dashboard

router = APIRouter(prefix='/api/v1/spatiotemporal', tags=['\u65f6\u7a7a\u6f14\u5316\u63a8\u6f14'])


@router.get('/dashboard')
def dashboard(year: str = Query(default=ALL, pattern=r'^(\u5168\u90e8|2023|2024|2025)$'),
              calendar: str = Query(default=ALL, pattern=r'^(\u5168\u90e8|\u5de5\u4f5c\u65e5|\u5468\u672b|\u8282\u5047\u65e5)$'),
              power: str = Query(default=ALL, pattern=r'^(\u5168\u90e8|\u5feb\u5145|\u6162\u5145|\u8d85\u5145|\u672a\u77e5)$'),
              db: Session = Depends(get_db)) -> dict:
    try:
        data = get_spatiotemporal_dashboard(db, year, calendar, power)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail='\u8ba2\u5355\u7edf\u8ba1\u6570\u636e\u5e93\u67e5\u8be2\u5931\u8d25') from exc
    return {'code': 0, 'message': 'success', 'data': data}
