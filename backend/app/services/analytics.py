from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session

IST = ZoneInfo("Asia/Kolkata")

from app.models import (
    Appointment,
    CancellationRequest,
    Department,
    Doctor,
    Payment,
)


def get_dashboard_analytics(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    today = datetime.now(IST).date()
    start_date = start_date or (today - timedelta(days=30))
    end_date = end_date or (today + timedelta(days=30))

    appts = (
        db.query(Appointment)
        .filter(Appointment.appointment_date >= start_date, Appointment.appointment_date <= end_date)
        .all()
    )
    doctors = {d.id: d for d in db.query(Doctor).all()}
    departments = {dep.id: dep for dep in db.query(Department).all()}

    appt_ids = [a.id for a in appts]
    payments = (
        db.query(Payment).filter(Payment.appointment_id.in_(appt_ids), Payment.status == "Paid").all()
        if appt_ids
        else []
    )
    paid_by_appt = defaultdict(float)
    for p in payments:
        paid_by_appt[p.appointment_id] += p.amount

    total = len(appts)
    completed = sum(1 for a in appts if a.status == "Completed")
    cancelled = sum(1 for a in appts if a.status == "Cancelled")
    no_shows = sum(1 for a in appts if a.status == "No-show")
    pending = sum(1 for a in appts if a.status in ("Pending", "Confirmed", "Cancellation requested"))
    flagged_reschedule = sum(1 for a in appts if a.needs_reschedule_attention)

    # Financial separation: expected fees (non-cancelled) vs actual collected payments
    active_or_done = [a for a in appts if a.status not in ("Cancelled", "Rescheduled")]
    expected_consultation_fees = sum(a.fee_amount for a in active_or_done if a.visit_type == "consultation")
    expected_follow_up_fees = sum(a.fee_amount for a in active_or_done if a.visit_type == "follow_up")
    expected_total_revenue = expected_consultation_fees + expected_follow_up_fees
    actual_collected_payments = sum(paid_by_appt[a.id] for a in appts)

    # Doctor-wise breakdown
    doc_stats = defaultdict(lambda: {"doctor_id": 0, "doctor_name": "", "total": 0, "completed": 0, "cancelled": 0, "expected_revenue": 0.0, "collected_revenue": 0.0, "max_daily": 25})
    dept_stats = defaultdict(lambda: {"department_id": 0, "department_name": "", "total": 0, "completed": 0, "expected_revenue": 0.0, "collected_revenue": 0.0})
    daily_trends = defaultdict(lambda: {"date": "", "total": 0, "completed": 0, "cancelled": 0, "telegram": 0, "manual": 0})
    peak_hours = defaultdict(int)
    source_counts = defaultdict(int)
    patient_appt_counts = defaultdict(int)
    lead_times_hours = []

    for a in appts:
        doc = doctors.get(a.doctor_id)
        doc_name = doc.name if doc else f"Doctor #{a.doctor_id}"
        ds = doc_stats[a.doctor_id]
        ds["doctor_id"] = a.doctor_id
        ds["doctor_name"] = doc_name
        ds["max_daily"] = doc.max_patients_per_day if doc else 25
        ds["total"] += 1
        if a.status == "Completed":
            ds["completed"] += 1
        if a.status == "Cancelled":
            ds["cancelled"] += 1
        if a.status not in ("Cancelled", "Rescheduled"):
            ds["expected_revenue"] += a.fee_amount
        ds["collected_revenue"] += paid_by_appt[a.id]

        dep_id = a.department_id or (doc.department_id if doc else 0) or 0
        dep = departments.get(dep_id)
        dep_name = dep.name if dep else "General"
        deps = dept_stats[dep_id]
        deps["department_id"] = dep_id
        deps["department_name"] = dep_name
        deps["total"] += 1
        if a.status == "Completed":
            deps["completed"] += 1
        if a.status not in ("Cancelled", "Rescheduled"):
            deps["expected_revenue"] += a.fee_amount
        deps["collected_revenue"] += paid_by_appt[a.id]

        d_key = a.appointment_date.isoformat()
        dt_entry = daily_trends[d_key]
        dt_entry["date"] = d_key
        dt_entry["total"] += 1
        if a.status == "Completed":
            dt_entry["completed"] += 1
        if a.status == "Cancelled":
            dt_entry["cancelled"] += 1
        if a.booking_source == "telegram":
            dt_entry["telegram"] += 1
        else:
            dt_entry["manual"] += 1

        peak_hours[a.slot_start.strftime("%H:00")] += 1
        source_counts[a.booking_source] += 1
        patient_appt_counts[a.patient_id] += 1

        if a.created_at:
            appt_dt = datetime.combine(a.appointment_date, a.slot_start)
            created_dt = a.created_at
            if created_dt.tzinfo is None:
                created_dt = created_dt.replace(tzinfo=timezone.utc)
            created_ist_naive = created_dt.astimezone(IST).replace(tzinfo=None)
            diff_h = max(0.0, (appt_dt - created_ist_naive).total_seconds() / 3600.0)
            lead_times_hours.append(diff_h)

    num_days = max(1, (end_date - start_date).days + 1)
    doctor_breakdown = []
    for ds in doc_stats.values():
        capacity_total = ds["max_daily"] * num_days
        ds["utilization_pct"] = round(min(100.0, (ds["total"] / capacity_total) * 100.0), 1) if capacity_total else 0.0
        doctor_breakdown.append(ds)

    cancel_reqs = (
        db.query(CancellationRequest).filter(CancellationRequest.appointment_id.in_(appt_ids)).all()
        if appt_ids
        else []
    )
    reviewed_reqs = [c for c in cancel_reqs if c.status in ("Approved", "Rejected")]
    approved_reqs = sum(1 for c in reviewed_reqs if c.status == "Approved")
    rejected_reqs = sum(1 for c in reviewed_reqs if c.status == "Rejected")

    repeat_patients = sum(1 for cnt in patient_appt_counts.values() if cnt > 1)
    total_unique_patients = len(patient_appt_counts)
    retention_rate = round((repeat_patients / total_unique_patients) * 100.0, 1) if total_unique_patients else 0.0
    avg_lead_hours = round(sum(lead_times_hours) / len(lead_times_hours), 1) if lead_times_hours else 0.0

    outstanding_balance = sum(max(0.0, a.fee_amount - paid_by_appt[a.id]) for a in active_or_done)
    return {
        "date_range": {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
        "summary": {
            "total_appointments": total,
            "completed": completed,
            "cancelled": cancelled,
            "no_shows": no_shows,
            "pending_or_upcoming": pending,
            "flagged_reschedule": flagged_reschedule,
        },
        "financials": {
            "expected_consultation_fees": round(expected_consultation_fees, 2),
            "expected_follow_up_fees": round(expected_follow_up_fees, 2),
            "expected_total_revenue": round(expected_total_revenue, 2),
            "actual_collected_payments": round(actual_collected_payments, 2),
            "outstanding_balance": round(outstanding_balance, 2),
        },
        "sources": {
            "telegram": source_counts.get("telegram", 0),
            "manual": source_counts.get("manual", 0),
        },
        "metrics": {
            "patient_retention_rate_pct": retention_rate,
            "total_unique_patients": total_unique_patients,
            "repeat_patients": repeat_patients,
            "avg_booking_lead_time_hours": avg_lead_hours,
            "cancellation_approval_rate_pct": round((approved_reqs / len(reviewed_reqs)) * 100.0, 1) if reviewed_reqs else 0.0,
            "cancellation_rejection_rate_pct": round((rejected_reqs / len(reviewed_reqs)) * 100.0, 1) if reviewed_reqs else 0.0,
        },
        "doctor_breakdown": sorted(doctor_breakdown, key=lambda x: x["total"], reverse=True),
        "department_breakdown": sorted(dept_stats.values(), key=lambda x: x["total"], reverse=True),
        "daily_trends": sorted(daily_trends.values(), key=lambda x: x["date"]),
        "peak_hours": [{"hour": k, "count": v} for k, v in sorted(peak_hours.items())],
    }


def get_daily_closing_report(db: Session, target_date: date) -> dict:
    appts = db.query(Appointment).filter(Appointment.appointment_date == target_date).all()
    doctors = {d.id: d for d in db.query(Doctor).all()}
    departments = {dep.id: dep for dep in db.query(Department).all()}
    appt_ids = [a.id for a in appts]
    payments = (
        db.query(Payment).filter(Payment.appointment_id.in_(appt_ids), Payment.status == "Paid").all()
        if appt_ids
        else []
    )
    collected_total = sum(p.amount for p in payments)

    doc_counts = defaultdict(int)
    dept_counts = defaultdict(int)
    for a in appts:
        doc_name = doctors[a.doctor_id].name if a.doctor_id in doctors else f"Doctor #{a.doctor_id}"
        dep_name = departments[a.department_id].name if a.department_id in departments else "General"
        doc_counts[doc_name] += 1
        dept_counts[dep_name] += 1

    return {
        "date": target_date.isoformat(),
        "is_future": target_date > datetime.now(IST).date(),
        "total_booked": len(appts),
        "completed": sum(1 for a in appts if a.status == "Completed"),
        "cancelled": sum(1 for a in appts if a.status == "Cancelled"),
        "no_shows": sum(1 for a in appts if a.status == "No-show"),
        "pending_or_confirmed": sum(1 for a in appts if a.status in ("Pending", "Confirmed", "Cancellation requested")),
        "total_consultation_fees_recorded": round(sum(a.fee_amount for a in appts if a.status not in ("Cancelled", "Rescheduled")), 2),
        "actual_payments_collected": round(collected_total, 2),
        "doctor_wise_counts": [{"doctor": k, "count": v} for k, v in doc_counts.items()],
        "department_wise_counts": [{"department": k, "count": v} for k, v in dept_counts.items()],
    }
