import secrets
from datetime import date, datetime, time
from typing import Optional
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    AppointmentStatusHistory,
    Doctor,
    Patient,
    TelegramUser,
)
from app.security import encrypt_text, record_audit_log
from app.services.reminders import cancel_reminders_for_appointment, create_or_sync_reminders_for_appointment
from app.services.scheduling import validate_slot_for_booking

VALID_STATUSES = {
    "Pending",
    "Confirmed",
    "Cancellation requested",
    "Cancelled",
    "Completed",
    "No-show",
    "Rescheduled",
}


class BookingError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _generate_token(appt_date: date) -> str:
    suffix = secrets.token_hex(2).upper()
    return f"MD-{appt_date.strftime('%Y%m%d')}-{suffix}"


def book_appointment_tx(
    db: Session,
    doctor_id: int,
    appointment_date: date,
    slot_start: time,
    patient_id: Optional[int] = None,
    patient_name: Optional[str] = None,
    patient_phone: Optional[str] = None,
    patient_age: Optional[int] = None,
    patient_gender: Optional[str] = None,
    patient_city: Optional[str] = None,
    telegram_id: Optional[str] = None,
    telegram_username: Optional[str] = None,
    visit_type: str = "consultation",
    booking_source: str = "manual",
    notes: Optional[str] = None,
    staff_user_id: Optional[int] = None,
    now_dt: Optional[datetime] = None,
) -> Appointment:
    """Book an appointment inside a database transaction with slot locking."""
    # Lock doctor row to serialize concurrent bookings for the same doctor
    doctor_query = db.query(Doctor).filter(Doctor.id == doctor_id)
    if db.bind and db.bind.dialect.name != "sqlite":
        doctor_query = doctor_query.with_for_update()
    doctor = doctor_query.first()
    if not doctor:
        raise BookingError("Doctor not found.", 404)

    ok, slot_end, err = validate_slot_for_booking(db, doctor, appointment_date, slot_start, now_dt=now_dt)
    if not ok or slot_end is None:
        raise BookingError(err or "Slot validation failed.", 409 if "already booked" in (err or "").lower() else 400)

    if patient_id:
        patient = db.query(Patient).filter(Patient.id == patient_id).first()
        if not patient:
            raise BookingError("Patient not found.", 404)
        if patient_name:
            patient.full_name = patient_name.strip()
        if patient_age is not None:
            patient.age = patient_age
        if patient_gender:
            patient.gender = patient_gender
        if patient_city:
            patient.city = patient_city.strip()
    else:
        if not patient_name:
            raise BookingError("Patient name is required.", 400)
        clean_phone = (patient_phone or (f"TG-{telegram_id}" if telegram_id else "")).strip()
        if not clean_phone:
            raise BookingError("Patient phone or Telegram ID is required.", 400)
        patient = Patient(
            full_name=patient_name.strip(),
            phone_encrypted=encrypt_text(clean_phone),
            phone_last4=clean_phone[-4:] if len(clean_phone) >= 4 else clean_phone,
            age=patient_age,
            gender=patient_gender,
            city=patient_city.strip() if patient_city else None,
        )
        db.add(patient)
        db.flush()

    if telegram_id:
        tg = db.query(TelegramUser).filter(TelegramUser.telegram_id == telegram_id).first()
        if not tg:
            tg = TelegramUser(
                patient_id=patient.id,
                telegram_id=telegram_id,
                chat_id=telegram_id,
                username=telegram_username,
                first_name=patient.full_name,
            )
            db.add(tg)
        else:
            tg.patient_id = patient.id
            if telegram_username:
                tg.username = telegram_username

    fee_amount = doctor.follow_up_fee if visit_type == "follow_up" else doctor.consultation_fee
    token = _generate_token(appointment_date)
    while db.query(Appointment).filter(Appointment.token_number == token).first():
        token = _generate_token(appointment_date)

    appt = Appointment(
        token_number=token,
        hospital_id=doctor.hospital_id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        department_id=doctor.department_id,
        appointment_date=appointment_date,
        slot_start=slot_start,
        slot_end=slot_end,
        status="Confirmed",
        booking_source=booking_source,
        telegram_id=telegram_id,
        visit_type=visit_type,
        fee_amount=fee_amount,
        notes=notes,
    )
    db.add(appt)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise BookingError("This slot was just booked by another patient. Please choose a different time.", 409)

    db.add(
        AppointmentStatusHistory(
            appointment_id=appt.id,
            old_status=None,
            new_status="Confirmed",
            changed_by_staff_id=staff_user_id,
            reason=f"Booked via {booking_source}",
        )
    )
    record_audit_log(
        db,
        action="appointment_booked",
        entity_type="appointment",
        entity_id=str(appt.id),
        staff_user_id=staff_user_id,
        details={"token": appt.token_number, "doctor_id": doctor.id, "date": appointment_date.isoformat(), "source": booking_source},
    )
    create_or_sync_reminders_for_appointment(db, appt)
    db.commit()
    db.refresh(appt)
    return appt


def update_appointment_status(
    db: Session,
    appointment_id: int,
    new_status: str,
    staff_user_id: Optional[int] = None,
    reason: Optional[str] = None,
) -> Appointment:
    if new_status not in VALID_STATUSES:
        raise BookingError(f"Invalid status '{new_status}'.", 400)

    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise BookingError("Appointment not found.", 404)

    old_status = appt.status
    appt.status = new_status
    if new_status in ("Cancelled", "Completed", "No-show", "Rescheduled"):
        appt.needs_reschedule_attention = False
        cancel_reminders_for_appointment(db, appt.id, reason=f"Status changed to {new_status}")

    db.add(
        AppointmentStatusHistory(
            appointment_id=appt.id,
            old_status=old_status,
            new_status=new_status,
            changed_by_staff_id=staff_user_id,
            reason=reason or f"Status changed to {new_status}",
        )
    )
    record_audit_log(
        db,
        action="appointment_status_updated",
        entity_type="appointment",
        entity_id=str(appt.id),
        staff_user_id=staff_user_id,
        details={"old_status": old_status, "new_status": new_status, "reason": reason},
    )
    db.commit()
    db.refresh(appt)
    return appt


def reschedule_appointment_tx(
    db: Session,
    appointment_id: int,
    new_date: date,
    new_slot_start: time,
    new_doctor_id: Optional[int] = None,
    reason: Optional[str] = None,
    staff_user_id: Optional[int] = None,
    now_dt: Optional[datetime] = None,
) -> Appointment:
    old_appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not old_appt:
        raise BookingError("Appointment not found.", 404)
    if old_appt.status in ("Cancelled", "Completed", "No-show", "Rescheduled"):
        raise BookingError(f"Cannot reschedule a {old_appt.status} appointment.", 400)

    target_doctor_id = new_doctor_id or old_appt.doctor_id
    if (
        target_doctor_id == old_appt.doctor_id
        and new_date == old_appt.appointment_date
        and new_slot_start == old_appt.slot_start
    ):
        raise BookingError("Please choose a different doctor, date, or time slot to reschedule.", 400)

    target_doctor = db.query(Doctor).filter(Doctor.id == target_doctor_id).first()
    if not target_doctor:
        raise BookingError("Target doctor not found.", 404)

    ok, _slot_end, err = validate_slot_for_booking(db, target_doctor, new_date, new_slot_start, now_dt=now_dt)
    if not ok:
        raise BookingError(err or "New slot validation failed.", 409 if "already booked" in (err or "").lower() else 400)

    old_status = old_appt.status
    old_appt.status = "Rescheduled"
    old_appt.needs_reschedule_attention = False
    cancel_reminders_for_appointment(db, old_appt.id, reason="Rescheduled to new slot")
    db.add(
        AppointmentStatusHistory(
            appointment_id=old_appt.id,
            old_status=old_status,
            new_status="Rescheduled",
            changed_by_staff_id=staff_user_id,
            reason=reason or "Rescheduled to new slot",
        )
    )
    try:
        db.flush()
        new_appt = book_appointment_tx(
            db=db,
            doctor_id=target_doctor_id,
            appointment_date=new_date,
            slot_start=new_slot_start,
            patient_id=old_appt.patient_id,
            telegram_id=old_appt.telegram_id,
            visit_type=old_appt.visit_type,
            booking_source=old_appt.booking_source,
            notes=f"Rescheduled from {old_appt.token_number}. {reason or ''}".strip(),
            staff_user_id=staff_user_id,
            now_dt=now_dt,
        )
        return new_appt
    except Exception:
        db.rollback()
        raise
