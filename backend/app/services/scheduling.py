from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    Doctor,
    DoctorLeave,
    DoctorSchedule,
    Hospital,
    HospitalPolicy,
    ScheduleOverride,
)

ACTIVE_APPOINTMENT_STATUSES = ("Pending", "Confirmed", "Cancellation requested")
DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass
class SlotInfo:
    start: time
    end: time
    session: str  # morning | evening | extra
    available: bool
    reason: Optional[str] = None


def _to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _from_minutes(m: int) -> time:
    return time(hour=m // 60, minute=m % 60)


def _is_hospital_closed(hospital: Hospital, target_date: date) -> tuple[bool, Optional[str]]:
    date_str = target_date.isoformat()
    for hol in hospital.holidays or []:
        if hol.get("date") == date_str:
            return True, f"Hospital closed for holiday: {hol.get('name', 'Holiday')}"

    day_key = DAY_KEYS[target_date.weekday()]
    timing = (hospital.timings or {}).get(day_key)
    if timing and str(timing).strip().lower() == "closed":
        return True, f"Hospital is closed on {target_date.strftime('%A')}"
    return False, None


def _get_effective_schedule(db: Session, doctor_id: int, target_date: date):
    override = (
        db.query(ScheduleOverride)
        .filter(ScheduleOverride.doctor_id == doctor_id, ScheduleOverride.override_date == target_date)
        .first()
    )
    if override:
        return override, True

    weekly = (
        db.query(DoctorSchedule)
        .filter(DoctorSchedule.doctor_id == doctor_id, DoctorSchedule.day_of_week == target_date.weekday())
        .first()
    )
    return weekly, False


def _overlaps(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    return _to_minutes(a_start) < _to_minutes(b_end) and _to_minutes(b_start) < _to_minutes(a_end)


def get_doctor_slots_for_date(
    db: Session,
    doctor: Doctor,
    target_date: date,
    now_dt: Optional[datetime] = None,
) -> dict:
    """Compute available and booked slots for a doctor on a given date."""
    now_dt = now_dt or datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    today = now_dt.date()

    if not doctor.is_active:
        return {"available": False, "reason": "Doctor is currently inactive.", "slots": [], "remaining_capacity": 0}

    if target_date < today:
        return {"available": False, "reason": "Cannot book an appointment for a past date.", "slots": [], "remaining_capacity": 0}

    hospital = db.query(Hospital).filter(Hospital.id == doctor.hospital_id).first()
    if hospital:
        closed, reason = _is_hospital_closed(hospital, target_date)
        if closed:
            return {"available": False, "reason": reason, "slots": [], "remaining_capacity": 0}

        policy = db.query(HospitalPolicy).filter(HospitalPolicy.hospital_id == hospital.id).first()
        if policy:
            if not policy.allow_same_day_booking and target_date == today:
                return {"available": False, "reason": "Same-day booking is disabled by hospital policy.", "slots": [], "remaining_capacity": 0}
            if (target_date - today).days > policy.max_advance_booking_days:
                return {
                    "available": False,
                    "reason": f"Cannot book more than {policy.max_advance_booking_days} days in advance.",
                    "slots": [],
                    "remaining_capacity": 0,
                }

    leaves = (
        db.query(DoctorLeave)
        .filter(DoctorLeave.doctor_id == doctor.id, DoctorLeave.leave_date == target_date)
        .all()
    )
    for lv in leaves:
        if lv.is_full_day:
            return {"available": False, "reason": f"Doctor is on leave: {lv.reason}", "slots": [], "remaining_capacity": 0}

    sched, is_override = _get_effective_schedule(db, doctor.id, target_date)
    if not sched or sched.is_closed:
        return {"available": False, "reason": "Doctor is not scheduled to work on this date.", "slots": [], "remaining_capacity": 0}

    active_appointments = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor.id,
            Appointment.appointment_date == target_date,
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
        )
        .all()
    )
    booked_starts = {appt.slot_start for appt in active_appointments}
    remaining_capacity = max(0, doctor.max_patients_per_day - len(active_appointments))

    duration = max(5, doctor.appointment_duration_mins or 15)
    sessions = []
    if sched.morning_start and sched.morning_end and _to_minutes(sched.morning_start) < _to_minutes(sched.morning_end):
        sessions.append(("morning", sched.morning_start, sched.morning_end))
    if sched.evening_start and sched.evening_end and _to_minutes(sched.evening_start) < _to_minutes(sched.evening_end):
        sessions.append(("evening", sched.evening_start, sched.evening_end))

    if not sessions:
        return {"available": False, "reason": "No working sessions configured for this date.", "slots": [], "remaining_capacity": remaining_capacity}

    slots: list[dict] = []
    for session_name, s_start, s_end in sessions:
        cur = _to_minutes(s_start)
        end_m = _to_minutes(s_end)
        while cur + duration <= end_m:
            slot_s = _from_minutes(cur)
            slot_e = _from_minutes(cur + duration)
            avail = True
            reason = None

            if target_date == today and datetime.combine(today, slot_s) < now_dt + timedelta(minutes=15):
                avail = False
                reason = "Past time or within 15-min cutoff"
            elif sched.break_start and sched.break_end and _overlaps(slot_s, slot_e, sched.break_start, sched.break_end):
                avail = False
                reason = "Doctor break time"
            elif any(
                not lv.is_full_day and lv.start_time and lv.end_time and _overlaps(slot_s, slot_e, lv.start_time, lv.end_time)
                for lv in leaves
            ):
                avail = False
                reason = "Doctor partial leave"
            elif slot_s in booked_starts:
                avail = False
                reason = "Already booked"
            elif remaining_capacity <= 0:
                avail = False
                reason = "Daily capacity reached"

            slots.append(
                {
                    "slot_start": slot_s.strftime("%H:%M"),
                    "slot_end": slot_e.strftime("%H:%M"),
                    "session": "extra" if (is_override and getattr(sched, "is_extra_availability", False)) else session_name,
                    "available": avail,
                    "reason": reason,
                }
            )
            cur += duration

    return {
        "available": any(s["available"] for s in slots),
        "reason": None if any(s["available"] for s in slots) else "No available slots remaining",
        "is_override": is_override,
        "remaining_capacity": remaining_capacity,
        "slots": slots,
    }


def validate_slot_for_booking(
    db: Session,
    doctor: Doctor,
    target_date: date,
    slot_start: time,
    now_dt: Optional[datetime] = None,
) -> tuple[bool, Optional[time], Optional[str]]:
    """Strict backend validation for booking a specific slot."""
    now_dt = now_dt or datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    today = now_dt.date()

    if not doctor.is_active:
        return False, None, "Doctor is currently inactive."
    if target_date < today:
        return False, None, "Booking for a past date is not allowed."
    if target_date == today and datetime.combine(today, slot_start) < now_dt + timedelta(minutes=15):
        return False, None, "Booking for a past time today or within 15 minutes of the slot is not allowed."

    hospital = db.query(Hospital).filter(Hospital.id == doctor.hospital_id).first()
    if hospital:
        closed, reason = _is_hospital_closed(hospital, target_date)
        if closed:
            return False, None, reason
        policy = db.query(HospitalPolicy).filter(HospitalPolicy.hospital_id == hospital.id).first()
        if policy:
            if not policy.allow_same_day_booking and target_date == today:
                return False, None, "Same-day booking is disabled by hospital policy."
            if (target_date - today).days > policy.max_advance_booking_days:
                return False, None, f"Cannot book more than {policy.max_advance_booking_days} days in advance."

    leaves = (
        db.query(DoctorLeave)
        .filter(DoctorLeave.doctor_id == doctor.id, DoctorLeave.leave_date == target_date)
        .all()
    )
    for lv in leaves:
        if lv.is_full_day:
            return False, None, f"Doctor is on leave: {lv.reason}"

    sched, _ = _get_effective_schedule(db, doctor.id, target_date)
    if not sched or sched.is_closed:
        return False, None, "Doctor is not available on this date."

    duration = max(5, doctor.appointment_duration_mins or 15)
    slot_end_mins = _to_minutes(slot_start) + duration
    if slot_end_mins >= 24 * 60:
        return False, None, "Invalid slot end time."
    slot_end = _from_minutes(slot_end_mins)

    # Check if slot falls on valid session grid
    in_morning = (
        sched.morning_start is not None
        and sched.morning_end is not None
        and _to_minutes(slot_start) >= _to_minutes(sched.morning_start)
        and _to_minutes(slot_end) <= _to_minutes(sched.morning_end)
        and (_to_minutes(slot_start) - _to_minutes(sched.morning_start)) % duration == 0
    )
    in_evening = (
        sched.evening_start is not None
        and sched.evening_end is not None
        and _to_minutes(slot_start) >= _to_minutes(sched.evening_start)
        and _to_minutes(slot_end) <= _to_minutes(sched.evening_end)
        and (_to_minutes(slot_start) - _to_minutes(sched.evening_start)) % duration == 0
    )
    if not (in_morning or in_evening):
        return False, None, "Requested time is outside the doctor's schedule or slot duration."

    if sched.break_start and sched.break_end and _overlaps(slot_start, slot_end, sched.break_start, sched.break_end):
        return False, None, "Requested time falls during the doctor's break time."

    for lv in leaves:
        if not lv.is_full_day and lv.start_time and lv.end_time and _overlaps(slot_start, slot_end, lv.start_time, lv.end_time):
            return False, None, f"Doctor is on partial leave: {lv.reason}"

    active_count = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor.id,
            Appointment.appointment_date == target_date,
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
        )
        .count()
    )
    if active_count >= doctor.max_patients_per_day:
        return False, None, "Doctor has reached maximum daily appointment capacity."

    existing = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor.id,
            Appointment.appointment_date == target_date,
            Appointment.slot_start == slot_start,
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
        )
        .first()
    )
    if existing:
        return False, None, "This slot is already booked."

    return True, slot_end, None


def flag_affected_appointments(
    db: Session,
    doctor_id: int,
    reason: str,
    target_date: Optional[date] = None,
) -> int:
    """Flag existing future active appointments when doctor availability changes, never deleting them."""
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    query = db.query(Appointment).filter(
        Appointment.doctor_id == doctor_id,
        Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
    )
    if target_date is not None:
        query = query.filter(Appointment.appointment_date == target_date)
    else:
        query = query.filter(Appointment.appointment_date >= today)

    affected = query.all()
    for appt in affected:
        appt.needs_reschedule_attention = True
        appt.reschedule_reason = reason
    return len(affected)
