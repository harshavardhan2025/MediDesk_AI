import math
import re
from typing import Any, Optional


def escape_md(text: Any) -> str:
    """Escape special Telegram Markdown characters."""
    if text is None:
        return ""
    return re.sub(r"([_*\[\]`])", r"\\\1", str(text))


def format_smalltalk(text: str) -> str:
    return text.strip()


def format_doctor_list(
    doctors: list[dict[str, Any]],
    page: int = 1,
    per_page: int = 5,
    header: str = "MediDesk General Hospital — Available Doctors",
) -> tuple[str, list[list[dict[str, str]]]]:
    """Format numbered doctor profiles with pagination (5 per page)."""
    total = len(doctors)
    if total == 0:
        return "No active doctors are currently available.", []

    total_pages = max(1, math.ceil(total / per_page))
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    slice_docs = doctors[start : start + per_page]

    lines = [f"*{escape_md(header)}*"]
    if total_pages > 1:
        lines.append(f"_Page {page} of {total_pages}_")
    lines.append("")

    for idx, d in enumerate(slice_docs, start=start + 1):
        name = escape_md(d["name"])
        spec = escape_md(d.get("specialization", ""))
        exp = d.get("experience_years", 0)
        fee = int(d.get("consultation_fee", 0))
        lines.append(
            f"{idx}. *{name}*\n"
            f"   Specialization: {spec}\n"
            f"   Experience: {exp} years\n"
            f"   Consultation Fee: ₹{fee}"
        )

    lines.append("\nReply with the doctor's name and preferred date (e.g., `Dr. Ramesh Kumar tomorrow`).")

    buttons: list[list[dict[str, str]]] = []
    if total_pages > 1:
        nav_row = []
        if page > 1:
            nav_row.append({"text": "⬅️ Prev", "callback_data": f"docs_page_{page - 1}"})
        if page < total_pages:
            nav_row.append({"text": "Next ➡️", "callback_data": f"docs_page_{page + 1}"})
        if nav_row:
            buttons.append(nav_row)

    return "\n".join(lines), buttons


def format_available_slots(
    doctor_name: str,
    target_date_str: str,
    fee: float,
    open_slots: list[str],
) -> tuple[str, list[list[dict[str, str]]]]:
    """Format available slots with inline keyboard buttons."""
    text = (
        f"*Available Slots — {escape_md(doctor_name)}*\n"
        f"Date: `{target_date_str}`\n"
        f"Consultation Fee: ₹{int(fee)}\n\n"
        f"Select a time slot below or reply with your preferred time (e.g., `{open_slots[0]}`):"
    )
    # Group slot buttons 3 per row (up to 12 slots)
    buttons: list[list[dict[str, str]]] = []
    row: list[dict[str, str]] = []
    for slot in open_slots[:12]:
        row.append({"text": slot, "callback_data": slot})
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return text, buttons


def format_booking_confirmation(
    token: str,
    patient_name: str,
    patient_age: Any,
    patient_gender: str,
    patient_city: str,
    telegram_id: str,
    doctor_name: str,
    appt_date: str,
    slot_start: str,
    slot_end: str,
    fee: float,
) -> str:
    return (
        f"*Appointment Confirmed!*\n\n"
        f"*Token:* `{escape_md(token)}`\n"
        f"*Patient:* {escape_md(patient_name)} ({patient_age} yrs, {escape_md(patient_gender)}, {escape_md(patient_city)})\n"
        f"*Doctor:* {escape_md(doctor_name)}\n"
        f"*Date:* `{appt_date}`\n"
        f"*Time:* `{slot_start} - {slot_end}`\n"
        f"*Consultation Fee:* ₹{int(fee)}"
    )


def format_cancellation_result(token: str, status: str, message: str) -> str:
    return (
        f"*Cancellation Update*\n\n"
        f"*Booking ID:* `{escape_md(token)}`\n"
        f"*Status:* {escape_md(status)}\n"
        f"*Details:* {escape_md(message)}"
    )


def format_rag_answer(hospital_name: str, hits: list[dict[str, Any]], summary_text: Optional[str] = None) -> str:
    if summary_text:
        return f"*{escape_md(hospital_name)}*\n{summary_text.strip()}"
    lines = [f"*{escape_md(hospital_name)} — Information*"]
    for h in hits:
        lines.append(f"\n• *{escape_md(h['title'])}* ({escape_md(h['category'])})\n  {escape_md(h['content'])}")
    return "\n".join(lines)
