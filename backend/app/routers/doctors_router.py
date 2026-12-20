import base64
import shutil
from datetime import date, time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import (
    Department,
    Doctor,
    DoctorLeave,
    DoctorSchedule,
    Hospital,
    ScheduleOverride,
    StaffUser,
)
from app.schemas import (
    DoctorCreate,
    DoctorLeaveCreate,
    DoctorScheduleItem,
    DoctorUpdate,
    ScheduleOverrideCreate,
)
from app.security import record_audit_log, require_roles
from app.services.rag import sync_doctors_to_rag
from app.services.scheduling import flag_affected_appointments, get_doctor_slots_for_date
from app.ws import ws_manager

ALLOWED_IMAGE_EXTS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
MAX_IMAGE_BYTES = 2 * 1024 * 1024

router = APIRouter(prefix="/api/doctors", tags=["Doctors & Schedules"])


def _fmt_time(t: Optional[time]) -> Optional[str]:
    return t.strftime("%H:%M") if t else None


def _serialize_doctor(doc: Doctor, dept_map: dict[int, str]) -> dict:
    return {
        "id": doc.id,
        "hospital_id": doc.hospital_id,
        "department_id": doc.department_id,
        "department_name": dept_map.get(doc.department_id, "General"),
        "name": doc.name,
        "photo_url": doc.photo_url,
        "qualification": doc.qualification,
        "specialization": doc.specialization,
        "experience_years": doc.experience_years,
        "consultation_fee": doc.consultation_fee,
        "follow_up_fee": doc.follow_up_fee,
        "appointment_duration_mins": doc.appointment_duration_mins,
        "max_patients_per_day": doc.max_patients_per_day,
        "bio": doc.bio,
        "is_active": doc.is_active,
        "schedules": [
            {
                "id": s.id,
                "day_of_week": s.day_of_week,
                "morning_start": _fmt_time(s.morning_start),
                "morning_end": _fmt_time(s.morning_end),
                "evening_start": _fmt_time(s.evening_start),
                "evening_end": _fmt_time(s.evening_end),
                "break_start": _fmt_time(s.break_start),
                "break_end": _fmt_time(s.break_end),
                "is_closed": s.is_closed,
            }
            for s in sorted(doc.schedules, key=lambda x: x.day_of_week)
        ],
    }


@router.get("")
def list_doctors(
    include_inactive: bool = True,
    department_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    q = db.query(Doctor)
    if not include_inactive:
        q = q.filter(Doctor.is_active.is_(True))
    if department_id is not None:
        q = q.filter(Doctor.department_id == department_id)
    docs = q.order_by(Doctor.name.asc()).all()
    dept_map = {d.id: d.name for d in db.query(Department).all()}
    return [_serialize_doctor(d, dept_map) for d in docs]


@router.post("")
def create_doctor(
    payload: DoctorCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not configured")

    data = payload.model_dump(exclude={"schedules"})
    doc = Doctor(hospital_id=hospital.id, **data)
    db.add(doc)
    db.flush()

    if payload.schedules:
        for item in payload.schedules:
            db.add(DoctorSchedule(doctor_id=doc.id, **item.model_dump()))
    else:
        for dow in range(7):
            db.add(
                DoctorSchedule(
                    doctor_id=doc.id,
                    day_of_week=dow,
                    morning_start=time(9, 0) if dow < 6 else None,
                    morning_end=time(13, 0) if dow < 6 else None,
                    is_closed=(dow == 6),
                )
            )

    record_audit_log(db, "doctor_created", "doctor", str(doc.id), staff.id, {"name": doc.name})
    db.commit()
    sync_doctors_to_rag(db, doc.hospital_id)
    ws_manager.broadcast_sync("doctor_updated", {"id": doc.id})
    db.refresh(doc)
    dept_map = {d.id: d.name for d in db.query(Department).all()}
    return _serialize_doctor(doc, dept_map)


@router.patch("/{doctor_id}")
def update_doctor(
    doctor_id: int,
    payload: DoctorUpdate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")

    was_active = doc.is_active
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(doc, k, v)

    flagged_count = 0
    if was_active and updates.get("is_active") is False:
        flagged_count = flag_affected_appointments(db, doc.id, "Doctor marked inactive")

    record_audit_log(db, "doctor_updated", "doctor", str(doc.id), staff.id, {"updates": updates, "flagged_appointments": flagged_count})
    db.commit()
    sync_doctors_to_rag(db, doc.hospital_id)
    ws_manager.broadcast_sync("doctor_updated", {"id": doc.id, "flagged_appointments": flagged_count})
    db.refresh(doc)
    dept_map = {d.id: d.name for d in db.query(Department).all()}
    res = _serialize_doctor(doc, dept_map)
    res["flagged_appointments"] = flagged_count
    return res


@router.post("/{doctor_id}/photo")
def upload_doctor_photo(
    doctor_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")
    ext = Path(file.filename or "photo.png").suffix.lower() or ".png"
    mime = ALLOWED_IMAGE_EXTS.get(ext)
    if not mime:
        raise HTTPException(status_code=400, detail="Unsupported image format. Use PNG, JPG, JPEG, WEBP, or GIF.")
    raw = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Image too large. Maximum allowed size is 2 MB.")
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    encoded = base64.b64encode(raw).decode("ascii")
    doc.photo_url = f"data:{mime};base64,{encoded}"
    record_audit_log(db, "doctor_photo_updated", "doctor", str(doc.id), staff.id)
    db.commit()
    ws_manager.broadcast_sync("doctor_updated", {"id": doc.id})
    return {"photo_url": doc.photo_url}


@router.put("/{doctor_id}/schedules")
def upsert_doctor_schedules(
    doctor_id: int,
    schedules: list[DoctorScheduleItem],
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")

    for item in schedules:
        if not item.is_closed:
            if item.morning_start and item.morning_end and item.morning_start >= item.morning_end:
                raise HTTPException(status_code=400, detail=f"Day {item.day_of_week}: morning start must be before end time.")
            if item.evening_start and item.evening_end and item.evening_start >= item.evening_end:
                raise HTTPException(status_code=400, detail=f"Day {item.day_of_week}: evening start must be before end time.")
            if item.break_start and item.break_end and item.break_start >= item.break_end:
                raise HTTPException(status_code=400, detail=f"Day {item.day_of_week}: break start must be before end time.")

    db.query(DoctorSchedule).filter(DoctorSchedule.doctor_id == doctor_id).delete()
    for item in schedules:
        db.add(DoctorSchedule(doctor_id=doctor_id, **item.model_dump()))

    flagged = flag_affected_appointments(db, doctor_id, "Doctor weekly schedule updated — verify slot")
    record_audit_log(db, "doctor_schedule_updated", "doctor", str(doctor_id), staff.id, {"flagged_appointments": flagged})
    db.commit()
    ws_manager.broadcast_sync("schedule_updated", {"doctor_id": doctor_id, "flagged_appointments": flagged})
    db.refresh(doc)
    dept_map = {d.id: d.name for d in db.query(Department).all()}
    res = _serialize_doctor(doc, dept_map)
    res["flagged_appointments"] = flagged
    return res


@router.get("/{doctor_id}/leaves")
def list_doctor_leaves(doctor_id: int, db: Session = Depends(get_db)):
    rows = db.query(DoctorLeave).filter(DoctorLeave.doctor_id == doctor_id).order_by(DoctorLeave.leave_date.asc()).all()
    return [
        {
            "id": r.id,
            "doctor_id": r.doctor_id,
            "leave_date": r.leave_date.isoformat(),
            "reason": r.reason,
            "is_full_day": r.is_full_day,
            "start_time": _fmt_time(r.start_time),
            "end_time": _fmt_time(r.end_time),
        }
        for r in rows
    ]


@router.post("/{doctor_id}/leaves")
def add_doctor_leave(
    doctor_id: int,
    payload: DoctorLeaveCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")
    if payload.is_full_day:
        dup = (
            db.query(DoctorLeave)
            .filter(
                DoctorLeave.doctor_id == doctor_id,
                DoctorLeave.leave_date == payload.leave_date,
                DoctorLeave.is_full_day.is_(True),
            )
            .first()
        )
        if dup:
            raise HTTPException(status_code=409, detail=f"Full-day leave is already scheduled on {payload.leave_date.isoformat()}.")
    leave = DoctorLeave(doctor_id=doctor_id, **payload.model_dump())
    db.add(leave)
    flagged = flag_affected_appointments(db, doctor_id, f"Doctor on leave: {payload.reason}", target_date=payload.leave_date)
    record_audit_log(db, "doctor_leave_added", "doctor", str(doctor_id), staff.id, {"leave_date": payload.leave_date.isoformat(), "flagged_appointments": flagged})
    db.commit()
    ws_manager.broadcast_sync("schedule_updated", {"doctor_id": doctor_id, "flagged_appointments": flagged})
    db.refresh(leave)
    return {
        "id": leave.id,
        "leave_date": leave.leave_date.isoformat(),
        "reason": leave.reason,
        "flagged_appointments": flagged,
    }


@router.delete("/{doctor_id}/leaves/{leave_id}")
def delete_doctor_leave(
    doctor_id: int,
    leave_id: int,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    leave = db.query(DoctorLeave).filter(DoctorLeave.id == leave_id, DoctorLeave.doctor_id == doctor_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="Leave record not found")
    db.delete(leave)
    record_audit_log(db, "doctor_leave_removed", "doctor", str(doctor_id), staff.id, {"leave_id": leave_id})
    db.commit()
    ws_manager.broadcast_sync("schedule_updated", {"doctor_id": doctor_id})
    return {"message": "Leave removed"}


@router.get("/{doctor_id}/overrides")
def list_schedule_overrides(doctor_id: int, db: Session = Depends(get_db)):
    rows = db.query(ScheduleOverride).filter(ScheduleOverride.doctor_id == doctor_id).order_by(ScheduleOverride.override_date.asc()).all()
    return [
        {
            "id": r.id,
            "doctor_id": r.doctor_id,
            "override_date": r.override_date.isoformat(),
            "morning_start": _fmt_time(r.morning_start),
            "morning_end": _fmt_time(r.morning_end),
            "evening_start": _fmt_time(r.evening_start),
            "evening_end": _fmt_time(r.evening_end),
            "break_start": _fmt_time(r.break_start),
            "break_end": _fmt_time(r.break_end),
            "is_closed": r.is_closed,
            "is_extra_availability": r.is_extra_availability,
            "reason": r.reason,
        }
        for r in rows
    ]


@router.post("/{doctor_id}/overrides")
def upsert_schedule_override(
    doctor_id: int,
    payload: ScheduleOverrideCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")

    existing = (
        db.query(ScheduleOverride)
        .filter(ScheduleOverride.doctor_id == doctor_id, ScheduleOverride.override_date == payload.override_date)
        .first()
    )
    if existing:
        for k, v in payload.model_dump().items():
            setattr(existing, k, v)
        ov = existing
    else:
        ov = ScheduleOverride(doctor_id=doctor_id, **payload.model_dump())
        db.add(ov)

    flagged = 0
    if payload.is_closed:
        flagged = flag_affected_appointments(
            db,
            doctor_id,
            f"Schedule override closed: {payload.reason or 'Unavailable'}",
            target_date=payload.override_date,
        )

    record_audit_log(db, "schedule_override_saved", "doctor", str(doctor_id), staff.id, {"date": payload.override_date.isoformat(), "flagged_appointments": flagged})
    db.commit()
    ws_manager.broadcast_sync("schedule_updated", {"doctor_id": doctor_id, "flagged_appointments": flagged})
    db.refresh(ov)
    return {"id": ov.id, "override_date": ov.override_date.isoformat(), "flagged_appointments": flagged}


@router.delete("/{doctor_id}/overrides/{override_id}")
def delete_schedule_override(
    doctor_id: int,
    override_id: int,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    ov = db.query(ScheduleOverride).filter(ScheduleOverride.id == override_id, ScheduleOverride.doctor_id == doctor_id).first()
    if not ov:
        raise HTTPException(status_code=404, detail="Schedule override not found")
    db.delete(ov)
    record_audit_log(db, "schedule_override_removed", "doctor", str(doctor_id), staff.id, {"override_id": override_id})
    db.commit()
    ws_manager.broadcast_sync("schedule_updated", {"doctor_id": doctor_id})
    return {"message": "Schedule override removed"}


@router.get("/{doctor_id}/slots")
def get_available_slots(
    doctor_id: int,
    target_date: date = Query(...),
    db: Session = Depends(get_db),
):
    doc = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")
    return get_doctor_slots_for_date(db, doc, target_date)
