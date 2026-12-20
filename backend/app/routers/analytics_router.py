from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StaffUser
from app.security import get_current_staff
from app.services.analytics import get_daily_closing_report, get_dashboard_analytics

router = APIRouter(prefix="/api/analytics", tags=["Analytics & Daily Closing"])


@router.get("/dashboard")
def dashboard_analytics(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    _staff: StaffUser = Depends(get_current_staff),
):
    return get_dashboard_analytics(db, start_date=start_date, end_date=end_date)


@router.get("/daily-closing")
def daily_closing(
    target_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    _staff: StaffUser = Depends(get_current_staff),
):
    return get_daily_closing_report(db, target_date or datetime.now(ZoneInfo("Asia/Kolkata")).date())
