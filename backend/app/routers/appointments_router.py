from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Appointment,
    AppointmentReminder,
    CancellationRequest,
    Department,
    Doctor,
    Patient,
    Payment,
    StaffUser,
)
from app.schemas import (
    AppointmentCreate,
    AppointmentRescheduleRequest,
    AppointmentStatusUpdate,
    CancellationRequestCreate,
    CancellationReview,
    DirectCancelRequest,
    PatientCreate,
    PaymentCreate,
)
from app.security import decrypt_text, encrypt_text, get_current_staff, record_audit_log
from app.services.booking import (
    BookingError,
    book_appointment_tx,
    reschedule_appointment_tx,
    update_appointment_status,
)
from app.services.cancellation import (
    direct_cancel_appointment,
    request_cancellation,
    review_cancellation_request,
)
from app.services.reminders import process_due_reminders
from app.ws import ws_manager

router = APIRouter(prefix="/api", tags=["Appointments, Patients & Payments"])


def _serialize_appointment(a: Appointment, doctors: dict, depts: dict, patients: dict, payments_by_appt: dict) -> dict:
    doc = doctors.get(a.doctor_id)
    dep = depts.get(a.department_id)
    pat = patients.get(a.patient_id)
    paid = payments_by_appt.get(a.id, 0.0)
    return {
        "id": a.id,
        "token_number": a.token_number,
        "patient_id": a.patient_id,
        "patient_name": pat.full_name if pat else f"Patient #{a.patient_id}",
        "patient_age": pat.age if pat else None,
        "patient_gender": pat.gender if pat else None,
        "patient_city": pat.city if pat else None,
        "patient_phone_last4": pat.phone_last4 if pat else "",
        "telegram_id": a.telegram_id,
        "doctor_id": a.doctor_id,
        "doctor_name": doc.name if doc else f"Doctor #{a.doctor_id}",
        "department_id": a.department_id,
        "department_name": dep.name if dep else "General",
        "appointment_date": a.appointment_date.isoformat(),
        "slot_start": a.slot_start.strftime("%H:%M"),
        "slot_end": a.slot_end.strftime("%H:%M"),
        "status": a.status,
        "booking_source": a.booking_source,
        "visit_type": a.visit_type,
        "fee_amount": a.fee_amount,
        "paid_amount": paid,
        "notes": a.notes,
        "needs_reschedule_attention": a.needs_reschedule_attention,
        "reschedule_reason": a.reschedule_reason,
        "created_at": a.created_at,
    }


@router.get("/appointments")
def list_appointments(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    doctor_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    flagged_only: bool = Query(False),
    db: Session = Depends(get_db),
    _staff: StaffUser = Depends(get_current_staff),
):
    q = db.query(Appointment)
    if start_date:
        q = q.filter(Appointment.appointment_date >= start_date)
    if end_date:
        q = q.filter(Appointment.appointment_date <= end_date)
    if doctor_id:
        q = q.filter(Appointment.doctor_id == doctor_id)
    if status:
        q = q.filter(Appointment.status == status)
    if source:
        q = q.filter(Appointment.booking_source == source)
    if flagged_only:
        q = q.filter(Appointment.needs_reschedule_attention.is_(True))

    appts = q.order_by(Appointment.appointment_date.desc(), Appointment.slot_start.asc()).all()
    doctors = {d.id: d for d in db.query(Doctor).all()}
    depts = {d.id: d for d in db.query(Department).all()}
    patients = {p.id: p for p in db.query(Patient).all()}
    payments_by_appt = {}
    for p in db.query(Payment).filter(Payment.status == "Paid").all():
        payments_by_appt[p.appointment_id] = payments_by_appt.get(p.appointment_id, 0.0) + p.amount

    return [_serialize_appointment(a, doctors, depts, patients, payments_by_appt) for a in appts]


@router.post("/appointments")
def create_appointment(
    payload: AppointmentCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    try:
        appt = book_appointment_tx(
            db=db,
            doctor_id=payload.doctor_id,
            appointment_date=payload.appointment_date,
            slot_start=payload.slot_start,
            patient_id=payload.patient_id,
            patient_name=payload.patient_name,
            patient_phone=payload.patient_phone,
            patient_age=payload.patient_age,
            patient_gender=payload.patient_gender,
            patient_city=payload.patient_city,
            visit_type=payload.visit_type,
            booking_source=payload.booking_source,
            notes=payload.notes,
            staff_user_id=staff.id,
        )
        ws_manager.broadcast_sync("appointment_created", {"id": appt.id, "token_number": appt.token_number})
        doctors = {d.id: d for d in db.query(Doctor).all()}
        depts = {d.id: d for d in db.query(Department).all()}
        patients = {p.id: p for p in db.query(Patient).all()}
        return _serialize_appointment(appt, doctors, depts, patients, {})
    except BookingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.patch("/appointments/{appointment_id}/status")
def change_appointment_status(
    appointment_id: int,
    payload: AppointmentStatusUpdate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    try:
        appt = update_appointment_status(db, appointment_id, payload.status, staff_user_id=staff.id, reason=payload.reason)
        ws_manager.broadcast_sync("appointment_updated", {"id": appt.id, "status": appt.status})
        return {"id": appt.id, "token_number": appt.token_number, "status": appt.status}
    except BookingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/appointments/{appointment_id}/reschedule")
def reschedule_appointment(
    appointment_id: int,
    payload: AppointmentRescheduleRequest,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    try:
        new_appt = reschedule_appointment_tx(
            db=db,
            appointment_id=appointment_id,
            new_date=payload.new_date,
            new_slot_start=payload.new_slot_start,
            new_doctor_id=payload.new_doctor_id,
            reason=payload.reason,
            staff_user_id=staff.id,
        )
        ws_manager.broadcast_sync("appointment_rescheduled", {"id": new_appt.id, "token_number": new_appt.token_number})
        return {"id": new_appt.id, "token_number": new_appt.token_number, "appointment_date": new_appt.appointment_date.isoformat(), "slot_start": new_appt.slot_start.strftime("%H:%M")}
    except BookingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/appointments/{appointment_id}/request-cancellation")
def submit_cancellation_request(
    appointment_id: int,
    payload: CancellationRequestCreate,
    db: Session = Depends(get_db),
):
    try:
        res = request_cancellation(db, appointment_id, payload.reason, requested_by=payload.requested_by)
        ws_manager.broadcast_sync("cancellation_updated", res)
        return res
    except BookingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/appointments/{appointment_id}/direct-cancel")
def staff_direct_cancel(
    appointment_id: int,
    payload: DirectCancelRequest,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    try:
        appt = direct_cancel_appointment(db, appointment_id, payload.reason, staff_user_id=staff.id)
        ws_manager.broadcast_sync("appointment_updated", {"id": appt.id, "status": appt.status})
        return {"id": appt.id, "token_number": appt.token_number, "status": appt.status}
    except BookingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/cancellations")
def list_cancellation_requests(
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _staff: StaffUser = Depends(get_current_staff),
):
    q = db.query(CancellationRequest)
    if status:
        q = q.filter(CancellationRequest.status == status)
    reqs = q.order_by(CancellationRequest.requested_at.desc()).all()

    appts = {a.id: a for a in db.query(Appointment).all()}
    doctors = {d.id: d for d in db.query(Doctor).all()}
    patients = {p.id: p for p in db.query(Patient).all()}

    out = []
    for r in reqs:
        a = appts.get(r.appointment_id)
        doc = doctors.get(a.doctor_id) if a else None
        pat = patients.get(a.patient_id) if a else None
        out.append(
            {
                "id": r.id,
                "appointment_id": r.appointment_id,
                "token_number": a.token_number if a else "",
                "patient_name": pat.full_name if pat else "",
                "doctor_name": doc.name if doc else "",
                "appointment_date": a.appointment_date.isoformat() if a else "",
                "slot_start": a.slot_start.strftime("%H:%M") if a else "",
                "reason": r.reason,
                "requested_by": r.requested_by,
                "status": r.status,
                "requested_at": r.requested_at,
                "reviewed_at": r.reviewed_at,
                "staff_remarks": r.staff_remarks,
            }
        )
    return out


@router.post("/cancellations/{request_id}/review")
def review_cancellation(
    request_id: int,
    payload: CancellationReview,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    try:
        req = review_cancellation_request(db, request_id, payload.action, staff_user_id=staff.id, staff_remarks=payload.staff_remarks)
        ws_manager.broadcast_sync("cancellation_updated", {"request_id": req.id, "status": req.status})
        return {"id": req.id, "status": req.status, "staff_remarks": req.staff_remarks}
    except BookingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/patients")
def list_patients(
    reveal_sensitive: bool = Query(False),
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    rows = db.query(Patient).order_by(Patient.created_at.desc()).all()
    appt_counts = {}
    for a in db.query(Appointment).all():
        appt_counts[a.patient_id] = appt_counts.get(a.patient_id, 0) + 1

    can_decrypt = reveal_sensitive and staff.role in ("admin", "receptionist", "doctor")
    if can_decrypt:
        record_audit_log(db, "patient_records_accessed", "patient", "bulk", staff.id, {"count": len(rows)})
        db.commit()
    return [
        {
            "id": p.id,
            "full_name": p.full_name,
            "phone": decrypt_text(p.phone_encrypted) if can_decrypt else f"******{p.phone_last4}",
            "email": p.email,
            "age": p.age,
            "gender": p.gender,
            "city": p.city,
            "date_of_birth": p.date_of_birth.isoformat() if p.date_of_birth else None,
            "total_appointments": appt_counts.get(p.id, 0),
            "created_at": p.created_at,
        }
        for p in rows
    ]


@router.post("/patients")
def create_patient(
    payload: PatientCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    clean_phone = payload.phone.strip()
    pat = Patient(
        full_name=payload.full_name.strip(),
        phone_encrypted=encrypt_text(clean_phone),
        phone_last4=clean_phone[-4:] if len(clean_phone) >= 4 else clean_phone,
        email=payload.email,
        age=payload.age,
        gender=payload.gender,
        city=payload.city,
        date_of_birth=payload.date_of_birth,
        address_encrypted=encrypt_text(payload.address),
        medical_notes_encrypted=encrypt_text(payload.medical_notes),
    )
    db.add(pat)
    db.flush()
    record_audit_log(db, "patient_created", "patient", str(pat.id), staff.id)
    db.commit()
    db.refresh(pat)
    ws_manager.broadcast_sync("patient_created", {"id": pat.id})
    return {"id": pat.id, "full_name": pat.full_name, "phone_last4": pat.phone_last4}


@router.get("/payments")
def list_payments(db: Session = Depends(get_db), _staff: StaffUser = Depends(get_current_staff)):
    rows = db.query(Payment).order_by(Payment.paid_at.desc()).all()
    appts = {a.id: a for a in db.query(Appointment).all()}
    patients = {p.id: p for p in db.query(Patient).all()}
    doctors = {d.id: d for d in db.query(Doctor).all()}

    out = []
    for p in rows:
        a = appts.get(p.appointment_id)
        pat = patients.get(a.patient_id) if a else None
        doc = doctors.get(a.doctor_id) if a else None
        out.append(
            {
                "id": p.id,
                "appointment_id": p.appointment_id,
                "token_number": a.token_number if a else "",
                "patient_name": pat.full_name if pat else "",
                "doctor_name": doc.name if doc else "",
                "amount": p.amount,
                "payment_method": p.payment_method,
                "status": p.status,
                "transaction_ref": p.transaction_ref,
                "paid_at": p.paid_at,
            }
        )
    return out


@router.post("/payments")
def record_payment(
    payload: PaymentCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(get_current_staff),
):
    appt = db.query(Appointment).filter(Appointment.id == payload.appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    payment = Payment(
        appointment_id=payload.appointment_id,
        amount=payload.amount,
        payment_method=payload.payment_method,
        status=payload.status,
        transaction_ref=payload.transaction_ref,
        collected_by_staff_id=staff.id,
    )
    db.add(payment)
    db.flush()
    record_audit_log(db, "payment_recorded", "payment", str(payment.id), staff.id, {"appointment_id": appt.id, "amount": payload.amount})
    db.commit()
    db.refresh(payment)
    ws_manager.broadcast_sync("payment_recorded", {"id": payment.id, "amount": payment.amount})
    return {"id": payment.id, "amount": payment.amount, "status": payment.status}


@router.get("/reminders")
def list_reminders(
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _staff: StaffUser = Depends(get_current_staff),
):
    q = db.query(AppointmentReminder)
    if status:
        q = q.filter(AppointmentReminder.status == status)
    rows = q.order_by(AppointmentReminder.scheduled_for.asc()).limit(200).all()
    appts = {a.id: a for a in db.query(Appointment).all()}
    return [
        {
            "id": r.id,
            "appointment_id": r.appointment_id,
            "token_number": appts[r.appointment_id].token_number if r.appointment_id in appts else "",
            "reminder_type": r.reminder_type,
            "scheduled_for": r.scheduled_for,
            "status": r.status,
            "retry_count": r.retry_count,
            "last_error": r.last_error,
            "sent_at": r.sent_at,
        }
        for r in rows
    ]


@router.post("/reminders/process")
def trigger_due_reminders(
    db: Session = Depends(get_db),
    _staff: StaffUser = Depends(get_current_staff),
):
    return process_due_reminders(db)
