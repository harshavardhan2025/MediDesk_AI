from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    AppointmentStatusHistory,
    CancellationRequest,
    HospitalPolicy,
)
from app.security import record_audit_log
from app.services.booking import BookingError
from app.services.reminders import cancel_reminders_for_appointment


def request_cancellation(
    db: Session,
    appointment_id: int,
    reason: str,
    requested_by: str = "patient_telegram",
    now_dt: Optional[datetime] = None,
) -> dict:
    """Process a patient cancellation request using hospital's configurable cutoff policy."""
    now_dt = now_dt or datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise BookingError("Appointment not found.", 404)

    if appt.status in ("Cancelled", "Completed", "No-show", "Rescheduled"):
        raise BookingError(f"Cannot cancel an appointment with status '{appt.status}'.", 400)

    appt_dt = datetime.combine(appt.appointment_date, appt.slot_start)
    if now_dt >= appt_dt:
        raise BookingError("Cancellation closed: appointment time has already passed.", 400)

    policy = db.query(HospitalPolicy).filter(HospitalPolicy.hospital_id == appt.hospital_id).first()
    cutoff_hours = policy.auto_cancel_cutoff_hours if policy else 2.0
    cutoff_dt = appt_dt - timedelta(hours=cutoff_hours)

    if now_dt < cutoff_dt:
        # Automatic cancellation
        old_status = appt.status
        appt.status = "Cancelled"
        appt.needs_reschedule_attention = False
        cancel_reminders_for_appointment(db, appt.id, reason="Auto-cancelled")
        req = CancellationRequest(
            appointment_id=appt.id,
            requested_by=requested_by,
            reason=reason,
            status="Auto-Approved",
            requested_at=now_dt,
            reviewed_at=now_dt,
            staff_remarks=f"Automatically approved (>{cutoff_hours}h before appointment).",
        )
        db.add(req)
        db.add(
            AppointmentStatusHistory(
                appointment_id=appt.id,
                old_status=old_status,
                new_status="Cancelled",
                reason=f"Auto-cancelled ({cutoff_hours}h policy): {reason}",
            )
        )
        record_audit_log(
            db,
            action="appointment_auto_cancelled",
            entity_type="appointment",
            entity_id=str(appt.id),
            details={"token": appt.token_number, "reason": reason, "cutoff_hours": cutoff_hours},
        )
        db.commit()
        db.refresh(req)
        return {
            "outcome": "auto_cancelled",
            "message": f"Appointment {appt.token_number} has been cancelled automatically and the slot is released.",
            "appointment_status": appt.status,
            "request_id": req.id,
        }

    # Within cutoff -> Human approval required
    old_status = appt.status
    appt.status = "Cancellation requested"
    req = CancellationRequest(
        appointment_id=appt.id,
        requested_by=requested_by,
        reason=reason,
        status="Pending",
        requested_at=now_dt,
    )
    db.add(req)
    db.add(
        AppointmentStatusHistory(
            appointment_id=appt.id,
            old_status=old_status,
            new_status="Cancellation requested",
            reason=f"Cancellation requested within {cutoff_hours}h cutoff: {reason}",
        )
    )
    record_audit_log(
        db,
        action="cancellation_requested",
        entity_type="appointment",
        entity_id=str(appt.id),
        details={"token": appt.token_number, "reason": reason, "cutoff_hours": cutoff_hours},
    )
    db.commit()
    db.refresh(req)
    return {
        "outcome": "pending_approval",
        "message": (
            f"Your cancellation request for {appt.token_number} is within {cutoff_hours} hours of the appointment "
            "and has been sent to hospital staff for approval."
        ),
        "appointment_status": appt.status,
        "request_id": req.id,
    }


def review_cancellation_request(
    db: Session,
    request_id: int,
    action: str,
    staff_user_id: int,
    staff_remarks: Optional[str] = None,
) -> CancellationRequest:
    req = db.query(CancellationRequest).filter(CancellationRequest.id == request_id).first()
    if not req:
        raise BookingError("Cancellation request not found.", 404)
    if req.status != "Pending":
        raise BookingError(f"Cancellation request is already '{req.status}'.", 400)

    appt = db.query(Appointment).filter(Appointment.id == req.appointment_id).first()
    if not appt:
        raise BookingError("Associated appointment not found.", 404)

    now_dt = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    action_clean = action.strip().lower()
    if action_clean == "approve":
        req.status = "Approved"
        old_status = appt.status
        appt.status = "Cancelled"
        appt.needs_reschedule_attention = False
        cancel_reminders_for_appointment(db, appt.id, reason="Cancellation approved")
        new_appt_status = "Cancelled"
    elif action_clean == "reject":
        req.status = "Rejected"
        old_status = appt.status
        appt.status = "Confirmed"
        new_appt_status = "Confirmed"
    else:
        raise BookingError("Action must be 'approve' or 'reject'.", 400)

    req.reviewed_by_staff_id = staff_user_id
    req.reviewed_at = now_dt
    req.staff_remarks = staff_remarks

    db.add(
        AppointmentStatusHistory(
            appointment_id=appt.id,
            old_status=old_status,
            new_status=new_appt_status,
            changed_by_staff_id=staff_user_id,
            reason=f"Cancellation {req.status.lower()}: {staff_remarks or ''}".strip(),
        )
    )
    record_audit_log(
        db,
        action=f"cancellation_{req.status.lower()}",
        entity_type="cancellation_request",
        entity_id=str(req.id),
        staff_user_id=staff_user_id,
        details={"appointment_id": appt.id, "token": appt.token_number, "remarks": staff_remarks},
    )
    db.commit()
    db.refresh(req)
    return req


def direct_cancel_appointment(
    db: Session,
    appointment_id: int,
    reason: str,
    staff_user_id: int,
) -> Appointment:
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise BookingError("Appointment not found.", 404)
    if appt.status == "Cancelled":
        raise BookingError("Appointment is already cancelled.", 400)

    old_status = appt.status
    appt.status = "Cancelled"
    appt.needs_reschedule_attention = False
    cancel_reminders_for_appointment(db, appt.id, reason="Direct staff cancellation")
    now_dt = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)

    req = CancellationRequest(
        appointment_id=appt.id,
        requested_by="hospital_staff",
        reason=reason,
        status="Approved",
        requested_at=now_dt,
        reviewed_by_staff_id=staff_user_id,
        reviewed_at=now_dt,
        staff_remarks=f"Direct staff cancellation: {reason}",
    )
    db.add(req)
    db.add(
        AppointmentStatusHistory(
            appointment_id=appt.id,
            old_status=old_status,
            new_status="Cancelled",
            changed_by_staff_id=staff_user_id,
            reason=f"Direct staff cancellation: {reason}",
        )
    )
    record_audit_log(
        db,
        action="appointment_direct_cancelled",
        entity_type="appointment",
        entity_id=str(appt.id),
        staff_user_id=staff_user_id,
        details={"token": appt.token_number, "reason": reason},
    )
    db.commit()
    db.refresh(appt)
    return appt
