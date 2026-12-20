import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Appointment, AppointmentReminder, Doctor, Hospital, TelegramUser

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
MAX_REMINDER_RETRIES = 3
REMINDER_ELIGIBLE_STATUSES = ("Pending", "Confirmed")


def now_ist() -> datetime:
    return datetime.now(IST)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def create_or_sync_reminders_for_appointment(
    db: Session,
    appt: Appointment,
    current_ist: Optional[datetime] = None,
) -> list[AppointmentReminder]:
    """Schedule 24h and 2h reminders in Asia/Kolkata for a confirmed appointment."""
    if appt.status not in REMINDER_ELIGIBLE_STATUSES:
        return []

    ref_ist = current_ist or now_ist()
    if ref_ist.tzinfo is None:
        ref_ist = ref_ist.replace(tzinfo=IST)

    appt_dt_ist = datetime.combine(appt.appointment_date, appt.slot_start, tzinfo=IST)
    windows = [
        ("24h", appt_dt_ist - timedelta(hours=24)),
        ("2h", appt_dt_ist - timedelta(hours=2)),
    ]

    created_or_updated: list[AppointmentReminder] = []
    for r_type, sched_ist in windows:
        sched_utc = sched_ist.astimezone(timezone.utc)
        existing = (
            db.query(AppointmentReminder)
            .filter(
                AppointmentReminder.appointment_id == appt.id,
                AppointmentReminder.reminder_type == r_type,
            )
            .first()
        )
        # Skip scheduling a reminder whose window already passed
        if sched_ist <= ref_ist:
            if existing and existing.status == "pending":
                existing.status = "skipped"
                existing.last_error = "Reminder window already passed at booking time"
            continue

        if existing:
            if existing.status != "sent":
                existing.scheduled_for = sched_utc
                existing.status = "pending"
                existing.retry_count = 0
                existing.last_error = None
            created_or_updated.append(existing)
        else:
            rem = AppointmentReminder(
                appointment_id=appt.id,
                reminder_type=r_type,
                scheduled_for=sched_utc,
                status="pending",
                retry_count=0,
            )
            db.add(rem)
            created_or_updated.append(rem)

    return created_or_updated


def cancel_reminders_for_appointment(db: Session, appointment_id: int, reason: str = "Appointment cancelled/updated") -> int:
    """Cancel any unsent reminders so cancelled or rescheduled appointments never fire."""
    rows = (
        db.query(AppointmentReminder)
        .filter(
            AppointmentReminder.appointment_id == appointment_id,
            AppointmentReminder.status.in_(("pending", "failed")),
        )
        .all()
    )
    for r in rows:
        r.status = "cancelled"
        r.last_error = reason
    return len(rows)


def _default_telegram_sender(chat_id: str, text: str) -> None:
    settings = get_settings()
    if not settings.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

    from telegram import Bot

    async def _send():
        async with Bot(token=settings.TELEGRAM_BOT_TOKEN) as bot:
            await bot.send_message(chat_id=chat_id, text=text)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(lambda: asyncio.run(_send())).result(timeout=15)
    else:
        asyncio.run(_send())


def process_due_reminders(
    db: Session,
    send_fn: Optional[Callable[[str, str], None]] = None,
    current_ist: Optional[datetime] = None,
) -> dict[str, int]:
    """Process all due pending/retrying reminders with duplicate & cancellation guards."""
    ref_ist = current_ist or now_ist()
    if ref_ist.tzinfo is None:
        ref_ist = ref_ist.replace(tzinfo=IST)
    ref_utc = ref_ist.astimezone(timezone.utc)

    candidates = (
        db.query(AppointmentReminder)
        .filter(
            AppointmentReminder.status.in_(("pending", "failed")),
            AppointmentReminder.retry_count < MAX_REMINDER_RETRIES,
        )
        .order_by(AppointmentReminder.scheduled_for.asc())
        .all()
    )

    sender = send_fn or _default_telegram_sender
    stats = {"sent": 0, "failed": 0, "skipped": 0}

    hospital = db.query(Hospital).first()
    hosp_name = hospital.name if hospital else "MediDesk Hospital"

    for rem in candidates:
        sched_utc = _as_utc(rem.scheduled_for)
        if sched_utc > ref_utc:
            continue

        appt = db.query(Appointment).filter(Appointment.id == rem.appointment_id).first()
        if not appt or appt.status not in REMINDER_ELIGIBLE_STATUSES:
            rem.status = "cancelled" if (appt and appt.status in ("Cancelled", "Rescheduled")) else "skipped"
            rem.last_error = f"Skipped: appointment status is {appt.status if appt else 'missing'}"
            stats["skipped"] += 1
            continue

        chat_id = appt.telegram_id
        if not chat_id:
            tg = db.query(TelegramUser).filter(TelegramUser.patient_id == appt.patient_id).first()
            chat_id = tg.chat_id if tg else None

        if not chat_id:
            rem.status = "skipped"
            rem.last_error = "No Telegram chat_id for patient"
            stats["skipped"] += 1
            continue

        doc = db.query(Doctor).filter(Doctor.id == appt.doctor_id).first()
        doc_name = doc.name if doc else f"Doctor #{appt.doctor_id}"
        lead_label = "24 hours" if rem.reminder_type == "24h" else "2 hours"
        appt_time_str = appt.slot_start.strftime("%I:%M %p").lstrip("0")

        msg = (
            f"⏰ Appointment Reminder ({lead_label} left)\n\n"
            f"Hospital: {hosp_name}\n"
            f"Token: {appt.token_number}\n"
            f"Doctor: {doc_name}\n"
            f"Date: {appt.appointment_date.isoformat()} (IST)\n"
            f"Time: {appt_time_str}"
        )

        try:
            sender(str(chat_id), msg)
            rem.status = "sent"
            rem.sent_at = ref_utc
            rem.last_error = None
            stats["sent"] += 1
        except Exception as exc:
            rem.retry_count += 1
            rem.status = "failed"
            rem.last_error = str(exc)[:500]
            stats["failed"] += 1
            logger.warning("Reminder %s delivery failed (attempt %s): %s", rem.id, rem.retry_count, exc)

    db.commit()
    return stats
