import re
import threading
from datetime import date, datetime, time, timedelta
from typing import Any, Optional, TypedDict
from zoneinfo import ZoneInfo

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.agents.response_formatter import format_booking_confirmation
from app.config import get_settings
from app.models import (
    Appointment,
    Department,
    Doctor,
    Hospital,
)
from app.services.booking import BookingError, book_appointment_tx
from app.services.cancellation import request_cancellation
from app.services.rag import search_knowledge_base
from app.services.scheduling import (
    ACTIVE_APPOINTMENT_STATUSES,
    get_doctor_slots_for_date,
    validate_slot_for_booking,
)


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


RAG_RE = re.compile(
    r"\b(timings?|visiting|hours?|insurance|polic(y|ies)|facilit(y|ies)|emergency|"
    r"address|holidays?|christmas|new year|diwali|republic day|independence day|"
    r"opening|closed|closing|hospital open|are you open|refund|privacy|patient rights|"
    r"faq|parking|pharmacy|lab)\b"
)
EMERGENCY_RE = re.compile(
    r"\b(chest pain|can'?t breathe|difficulty breathing|breathing problem|"
    r"unconscious|heavy bleeding|stroke)\b"
)


class AgentState(TypedDict, total=False):
    telegram_id: str
    username: str
    first_name: str
    message: str
    intent: str
    extracted: dict[str, Any]
    response: str
    metadata: dict[str, Any]


# Runtime in-memory only (not persisted to database)
_USER_SESSIONS: dict[str, dict[str, Any]] = {}
_RUNTIME_CHAT_HISTORY: list[dict[str, Any]] = []
_USER_LOCKS_GUARD = threading.Lock()
_USER_LOCKS: dict[str, threading.Lock] = {}


def _get_user_lock(telegram_id: str) -> threading.Lock:
    with _USER_LOCKS_GUARD:
        lock = _USER_LOCKS.get(telegram_id)
        if lock is None:
            lock = threading.Lock()
            _USER_LOCKS[telegram_id] = lock
        return lock


def get_runtime_chat_history(telegram_id: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]:
    rows = _RUNTIME_CHAT_HISTORY
    if telegram_id:
        masked = f"***{telegram_id[-4:]}" if len(telegram_id) >= 4 else "***"
        rows = [r for r in rows if r["telegram_id"] == masked]
    return list(reversed(rows[-limit:]))


def _append_runtime_chat(
    telegram_id: str,
    role: str,
    message: str,
    intent: Optional[str] = None,
    metadata: Optional[dict] = None,
    display_name: Optional[str] = None,
) -> None:
    masked = f"***{telegram_id[-4:]}" if len(telegram_id) >= 4 else "***"
    _RUNTIME_CHAT_HISTORY.append(
        {
            "id": len(_RUNTIME_CHAT_HISTORY) + 1,
            "telegram_id": masked,
            "display_name": display_name or ("MediDesk Bot" if role == "assistant" else "Patient"),
            "role": role,
            "message": message,
            "intent": intent,
            "metadata": metadata or {},
            "created_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),
        }
    )
    if len(_RUNTIME_CHAT_HISTORY) > 500:
        del _RUNTIME_CHAT_HISTORY[: len(_RUNTIME_CHAT_HISTORY) - 500]


def _parse_date(text: str, use_llm: bool = True) -> Optional[date]:
    low = text.lower().strip()
    today = _today()
    if "day after tomorrow" in low or "day after tommorow" in low:
        return today + timedelta(days=2)
    if "today" in low or re.search(r"\btdy\b", low):
        return today
    if any(w in low for w in ["tomorrow", "tommorow", "tomorow", "tommorrow", "tmrw", "tmr"]):
        return today + timedelta(days=1)

    # YYYY-MM-DD or YYYY/MM/DD
    m_iso = re.search(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b", text)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            pass

    # DD-MM-YYYY or DD/MM/YYYY
    m_dmy = re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", text)
    if m_dmy:
        try:
            return date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        except ValueError:
            pass

    # Weekday name (e.g. "monday", "next friday")
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for idx, wd in enumerate(weekdays):
        if re.search(rf"\b{wd}\b", low):
            delta = (idx - today.weekday()) % 7
            if delta == 0:
                delta = 7
            return today + timedelta(days=delta)

    # LLM fallback for natural dates like "13 dec"
    if use_llm and len(text.strip()) <= 40:
        llm = _get_groq_llm(temperature=0.0, max_tokens=40)
        if llm:
            try:
                from langchain_core.messages import HumanMessage, SystemMessage

                res = llm.invoke(
                    [
                        SystemMessage(content=f"Today is {today.isoformat()}. Extract the intended date from the text and reply ONLY in YYYY-MM-DD format, or NONE if no date is mentioned."),
                        HumanMessage(content=text),
                    ]
                )
                m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", str(res.content))
                if m:
                    return date.fromisoformat(m.group(1))
            except Exception:
                pass
    return None


def _parse_time(text: str) -> Optional[time]:
    m24 = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
    if m24:
        hh, mm = int(m24.group(1)), int(m24.group(2))
        low = text.lower()
        if "pm" in low and hh < 12:
            hh += 12
        elif "am" in low and hh == 12:
            hh = 0
        return time(hour=hh, minute=mm)
    m_ampm = re.search(r"\b(1[0-2]|0?[1-9])\s*(am|pm)\b", text.lower())
    if m_ampm:
        hh = int(m_ampm.group(1))
        if m_ampm.group(2) == "pm" and hh < 12:
            hh += 12
        elif m_ampm.group(2) == "am" and hh == 12:
            hh = 0
        return time(hour=hh, minute=0)
    return None


def _parse_patient_details(text: str, existing: dict[str, Any]) -> dict[str, Any]:
    """Parse Name, Age, Gender, and City flexibly in any order, with Groq LLM fallback."""
    details = dict(existing)

    # 1. Explicit labeled fields
    name_m = re.search(r"\bname\s*[:=-]\s*([^,\n]+)", text, re.IGNORECASE)
    age_m = re.search(r"\b(?:age|ae)\s*(?:is|:|=|-)?\s*(\d{1,3})\b", text, re.IGNORECASE)
    gender_m = re.search(r"\b(?:gender\s*[:=-]\s*)?(male|female|other)\b", text, re.IGNORECASE)
    city_m = re.search(r"\bcity\s*[:=-]\s*([^,\n]+)", text, re.IGNORECASE)

    if name_m:
        details["patient_name"] = name_m.group(1).strip()
    if age_m and 1 <= int(age_m.group(1)) <= 120:
        details["patient_age"] = int(age_m.group(1))
    if gender_m:
        details["patient_gender"] = gender_m.group(1).capitalize()
    if city_m:
        details["patient_city"] = city_m.group(1).strip()

    # 2. Order-independent comma/token parsing
    if details.get("patient_age") is None:
        stripped_for_age = re.sub(r"\b(?:name|city)\s*[:=-]\s*[^,\n]+", "", text, flags=re.IGNORECASE)
        any_num = re.search(r"\b(\d{1,3})\b", stripped_for_age)
        if any_num and 1 <= int(any_num.group(1)) <= 120:
            details["patient_age"] = int(any_num.group(1))

    if not details.get("patient_gender"):
        g_short = re.search(r"(?:^|[\s,])(m|f)(?:$|[\s,])", text, re.IGNORECASE)
        if g_short:
            details["patient_gender"] = {"m": "Male", "f": "Female"}[g_short.group(1).lower()]

    # Extract remaining text chunks (ignoring age/gender phrases) for name & city
    leftover_parts = []
    for raw_part in re.split(r"[,\n]+", text):
        p = raw_part.strip()
        if not p:
            continue
        p_low = p.lower()
        if re.fullmatch(r"(?:(?:age|ae)\s*(?:is|:|=|-)?\s*)?\d{1,3}(?:\s*(?:yrs?|years?))?", p_low):
            continue
        if re.fullmatch(r"(?:gender\s*[:=-]\s*)?(male|female|other|m|f)", p_low):
            continue
        if re.match(r"^(name|city)\s*[:=-]", p_low):
            continue
        leftover_parts.append(p)

    if not details.get("patient_name") and leftover_parts:
        details["patient_name"] = leftover_parts.pop(0)
    if not details.get("patient_city") and leftover_parts:
        details["patient_city"] = leftover_parts.pop(0)

    # 3. Groq LLM JSON extraction fallback only when nothing new was captured deterministically
    newly_captured = any(
        details.get(k) != existing.get(k)
        for k in ("patient_name", "patient_age", "patient_gender", "patient_city")
    )
    if (
        not newly_captured
        and (
            not details.get("patient_name")
            or details.get("patient_age") is None
            or not details.get("patient_gender")
            or not details.get("patient_city")
        )
    ):
        llm = _get_groq_llm(temperature=0.0, max_tokens=120)
        if llm:
            try:
                import json
                from langchain_core.messages import HumanMessage, SystemMessage

                res = llm.invoke(
                    [
                        SystemMessage(
                            content=(
                                'Extract patient details from the text into strict JSON: '
                                '{"name": string|null, "age": int|null, "gender": "Male"|"Female"|"Other"|null, "city": string|null}. '
                                'Reply with JSON only.'
                            )
                        ),
                        HumanMessage(content=text),
                    ]
                )
                m_json = re.search(r"\{.*\}", str(res.content), re.DOTALL)
                if m_json:
                    parsed = json.loads(m_json.group(0))
                    if not details.get("patient_name") and parsed.get("name"):
                        details["patient_name"] = str(parsed["name"]).strip()
                    if details.get("patient_age") is None and parsed.get("age") is not None:
                        age_val = int(parsed["age"])
                        if 1 <= age_val <= 120:
                            details["patient_age"] = age_val
                    if not details.get("patient_gender") and parsed.get("gender"):
                        details["patient_gender"] = str(parsed["gender"]).capitalize()
                    if not details.get("patient_city") and parsed.get("city"):
                        details["patient_city"] = str(parsed["city"]).strip()
            except Exception:
                pass

    return details


GREETING_WORDS = {"hi", "hello", "hey", "hii", "hiii", "good morning", "good afternoon", "good evening", "namaste"}
FAREWELL_WORDS = {"bye", "goodbye", "see you", "cya", "exit", "quit"}
THANKS_WORDS = {"thanks", "thank you", "thx", "ty", "ok", "okay", "cool", "great"}
SYMPTOM_WORDS = {
    "fever", "weak", "weakness", "tired", "fatigue", "cold", "cough", "flu", "headache", "dizzy",
    "pain", "ache", "chest", "heart", "bp", "breathing", "bone", "joint", "knee", "back", "leg", "fracture", "facture",
    "skin", "rash", "allergy", "itching", "acne", "child", "baby", "kid", "stomach", "vomit", "sick", "unwell",
}


def _recommend_doctors_for_symptoms(msg: str, doctors: list[Doctor], depts: list[Department]) -> list[Doctor]:
    if not doctors:
        return []
    low = msg.lower()
    dept_by_id = {d.id: d.name.lower() for d in depts}

    keyword_dept_map = [
        ({"chest", "heart", "bp", "breathing"}, "cardio"),
        ({"bone", "joint", "knee", "back", "leg", "fracture", "facture"}, "ortho"),
        ({"skin", "rash", "allergy", "itching", "acne"}, "derma"),
        ({"child", "baby", "kid"}, "pediat"),
        ({"fever", "weak", "weakness", "tired", "fatigue", "cold", "cough", "flu", "headache", "dizzy", "sick", "unwell", "stomach", "vomit"}, "general"),
    ]

    for words, dept_hint in keyword_dept_map:
        if words & set(re.findall(r"[a-z]+", low)):
            matched = [
                doc for doc in doctors
                if dept_hint in dept_by_id.get(doc.department_id, "") or dept_hint in doc.specialization.lower()
            ]
            if matched:
                return matched

    llm = _get_groq_llm(temperature=0.0, max_tokens=20)
    if llm:
        try:
            from langchain_core.messages import HumanMessage, SystemMessage

            doc_options = "\n".join(f"ID {d.id}: {d.name} ({d.specialization})" for d in doctors)
            res = llm.invoke(
                [
                    SystemMessage(content="Pick the single best doctor ID from the list for the patient's symptoms. Reply with ONLY the integer ID."),
                    HumanMessage(content=f"Symptoms: {msg}\n\nDoctors:\n{doc_options}"),
                ]
            )
            m = re.search(r"\d+", str(res.content))
            if m:
                picked_id = int(m.group(0))
                for d in doctors:
                    if d.id == picked_id:
                        dept_docs = [x for x in doctors if x.department_id == d.department_id]
                        return dept_docs or [d]
        except Exception:
            pass

    return [doctors[0]]


RESET_WORDS = {"/start", "start", "reset", "restart", "menu", "clear"}


# Cached Groq client for fast reuse across turns
_GROQ_LLM_CACHE: dict[str, Any] = {}


def _get_groq_llm(temperature: float = 0.0, max_tokens: int = 220):
    settings = get_settings()
    if not settings.GROQ_API_KEY:
        return None
    key = f"{settings.GROQ_MODEL}:{temperature}:{max_tokens}"
    if key not in _GROQ_LLM_CACHE:
        from langchain_groq import ChatGroq

        _GROQ_LLM_CACHE[key] = ChatGroq(
            api_key=settings.GROQ_API_KEY,
            model=settings.GROQ_MODEL,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=10,
        )
    return _GROQ_LLM_CACHE[key]


def _extract_chat_entities(message: str, session: dict[str, Any], doctors: list[Doctor], depts: list[Department]) -> dict[str, Any]:
    """Fast-path obvious inputs in <5ms; use cached Groq LLM only when natural-language extraction is needed."""
    low = re.sub(r"[^\w\s/-]", "", message.lower()).strip()

    # Fast-path 1: Simple greetings, farewells, thanks, resets -> 0ms (no LLM call)
    if low in RESET_WORDS or low in GREETING_WORDS or low in FAREWELL_WORDS or low in THANKS_WORDS:
        return {"intent": "smalltalk"}

    # Fast-path 2: Active booking/cancel step with structured input -> 0ms (no LLM call)
    if session.get("flow") == "cancel":
        if re.search(r"\bMD-\d{8}-[A-Z0-9]{4}\b", message.upper()):
            return {"intent": "cancel"}
        session.pop("flow", None)
    if session.get("flow") == "booking":
        if session.get("awaiting_patient_details"):
            return {"intent": "book"}
        if _parse_date(message, use_llm=False) is not None or _parse_time(message) is not None:
            return {"intent": "book"}
        if re.fullmatch(r"\d{1,2}", low) and session.get("listed_doctor_ids"):
            return {"intent": "book"}

    # Fast-path 3: Clear single-intent keyword messages -> 0ms (no LLM call)
    if any(w in low for w in ["cancel", "cancellation", "cancle", "cancl"]):
        return {"intent": "cancel"}
    if any(w in low for w in ["my appointment", "my booking", "status", "token md-"]):
        return {"intent": "status"}
    if RAG_RE.search(low):
        return {"intent": "rag"}
    if any(w in low.split() for w in SYMPTOM_WORDS):
        return {"intent": "book"}

    llm = _get_groq_llm(temperature=0.0, max_tokens=200)
    if not llm:
        return {}
    try:
        import json
        from langchain_core.messages import HumanMessage, SystemMessage

        doc_names = ", ".join(d.name for d in doctors)
        dept_names = ", ".join(d.name for d in depts)
        today_str = _today().isoformat()
        flow_ctx = session.get("flow", "none")
        awaiting = bool(session.get("awaiting_patient_details"))

        res = llm.invoke(
            [
                SystemMessage(
                    content=(
                        f"Today is {today_str}. Current flow='{flow_ctx}', awaiting_patient_details={awaiting}.\n"
                        f"Doctors: {doc_names}\nDepartments: {dept_names}\n"
                        "Extract strict JSON ONLY:\n"
                        '{"intent":"book|cancel|status|rag|smalltalk","doctor_name":str|null,"department":str|null,'
                        '"symptoms":str|null,"date":"YYYY-MM-DD"|null,"time":"HH:MM"|null,"token_number":str|null,'
                        '"patient_name":str|null,"age":int|null,"gender":"Male|Female|Other"|null,"city":str|null}\n'
                        "If user mentions symptoms or doctor/department, intent MUST be 'book'."
                    )
                ),
                HumanMessage(content=message),
            ]
        )
        m = re.search(r"\{.*\}", str(res.content), re.DOTALL)
        if m:
            data = json.loads(m.group(0))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _classify_intent(message: str, session: dict[str, Any], extracted: Optional[dict[str, Any]] = None) -> str:
    low = re.sub(r"[^\w\s/-]", "", message.lower()).strip()
    if low in RESET_WORDS:
        session.clear()
        return "smalltalk"

    # Active multi-turn flow continuations
    if session.get("flow") == "cancel":
        if re.search(r"\bMD-\d{8}-[A-Z0-9]{4}\b", message.upper()):
            return "cancel"
        session.pop("flow", None)

    if session.get("flow") == "booking":
        if low in GREETING_WORDS and session.get("awaiting_patient_details") and not session.get("awaiting_confirmation"):
            return "smalltalk"
        if low in FAREWELL_WORDS or low in {"no", "no thanks", "nope", "nevermind", "cancel_booking_flow"}:
            session.clear()
            return "smalltalk"
        if low in {"confirm_booking", "confirm", "yes", "ok", "okay"} and session.get("awaiting_confirmation"):
            return "book"
        if any(w in low for w in ["cancel", "cancellation", "cancle", "cancl"]):
            session.clear()
            session["flow"] = "cancel"
            return "cancel"
        if any(w in low for w in ["my appointment", "my booking", "status", "token md-"]):
            return "status"
        if RAG_RE.search(low):
            return "rag"
        return "book"

    if extracted:
        ext_intent = str(extracted.get("intent") or "").lower().strip()
        if ext_intent != "cancel" and (extracted.get("symptoms") or extracted.get("doctor_name") or extracted.get("department")):
            return "book"
        if ext_intent in {"book", "cancel", "status", "rag", "smalltalk"}:
            if ext_intent == "cancel":
                session["flow"] = "cancel"
            elif ext_intent == "smalltalk" and low in FAREWELL_WORDS:
                session.clear()
            return ext_intent

    # Deterministic fallback when GROQ_API_KEY is unset or offline
    if any(w in low for w in ["cancel", "cancellation", "cancle", "cancl"]):
        session["flow"] = "cancel"
        return "cancel"
    if any(w in low for w in ["my appointment", "my booking", "status", "token md-"]):
        return "status"
    if low in GREETING_WORDS or low in FAREWELL_WORDS or low in THANKS_WORDS:
        if low in FAREWELL_WORDS:
            session.clear()
        return "smalltalk"
    if RAG_RE.search(low):
        return "rag"
    if any(w in low.split() for w in SYMPTOM_WORDS):
        return "book"
    if any(w in low for w in ["book", "appointment", "doctor", "doctors", "doc", "docs", "show", "list", "lsit", "available", "specialist", "slot", "schedule", "consult", "cardio", "ortho", "pediatric", "derma", "medicine", "general"]):
        if "show" in low or "list" in low or "lsit" in low or "available" in low:
            session.pop("doctor_id", None)
            session.pop("department_id", None)
        return "book"
    return "smalltalk"


def _main_menu_buttons() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": "📅 Book Appointment", "callback_data": "Book an appointment"},
            {"text": "🕒 Hospital Timings", "callback_data": "Hospital open timings"},
        ],
        [
            {"text": "📋 My Appointments", "callback_data": "My appointments"},
            {"text": "❌ Cancel Appointment", "callback_data": "Cancel appointment"},
        ],
    ]


def _chunk_buttons(items: list[dict[str, str]], per_row: int = 2) -> list[list[dict[str, str]]]:
    return [items[i : i + per_row] for i in range(0, len(items), per_row)]


def _date_buttons() -> list[list[dict[str, str]]]:
    today = _today()
    btns = [
        {"text": f"📅 Today ({today.strftime('%d %b')})", "callback_data": today.isoformat()},
        {"text": f"📅 Tomorrow ({(today + timedelta(days=1)).strftime('%d %b')})", "callback_data": (today + timedelta(days=1)).isoformat()},
    ]
    d = today + timedelta(days=2)
    while len(btns) < 4:
        if d.weekday() != 6:
            btns.append({"text": f"📅 {d.strftime('%a %d %b')}", "callback_data": d.isoformat()})
        d += timedelta(days=1)
    return _chunk_buttons(btns, 2)


def _slot_buttons(open_slots: list[str]) -> list[list[dict[str, str]]]:
    btns = []
    for hhmm in open_slots:
        hh, mm = map(int, hhmm.split(":"))
        label = time(hour=hh, minute=mm).strftime("%I:%M %p").lstrip("0")
        btns.append({"text": label, "callback_data": hhmm})
    return _chunk_buttons(btns, 3)


def _maybe_polish_with_groq(
    system_instruction: str,
    factual_reply: str,
    user_message: str,
    recent_history: Optional[list[dict[str, Any]]] = None,
) -> str:
    llm = _get_groq_llm(temperature=0.2, max_tokens=700)
    if not llm:
        return factual_reply
    try:
        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

        msgs: list[Any] = [
            SystemMessage(
                content=(
                    f"{system_instruction}\n"
                    "CRITICAL: Preserve every doctor name, fee, date, time slot, and token number verbatim. "
                    "Do not invent any slots, doctors, or booking confirmations."
                )
            )
        ]
        if recent_history:
            for turn in reversed(recent_history):
                if turn.get("role") == "user":
                    msgs.append(HumanMessage(content=turn["message"]))
                elif turn.get("role") == "assistant":
                    msgs.append(AIMessage(content=turn["message"]))
        msgs.append(HumanMessage(content=f"Patient message: {user_message}\n\nVerified system output:\n{factual_reply}"))
        res = llm.invoke(msgs)
        return str(res.content).strip() or factual_reply
    except Exception:
        return factual_reply


def run_agent_turn(
    db: Session,
    telegram_id: str,
    message: str,
    username: str = "",
    first_name: str = "Patient",
    on_booking_created: Optional[Any] = None,
) -> dict[str, Any]:
    """Execute one LangGraph supervisor turn using runtime memory only (no chat stored in DB)."""
    user_lock = _get_user_lock(str(telegram_id))
    with user_lock:
        return _run_agent_turn_locked(
            db=db,
            telegram_id=str(telegram_id),
            message=message,
            username=username,
            first_name=first_name,
            on_booking_created=on_booking_created,
        )


def _run_agent_turn_locked(
    db: Session,
    telegram_id: str,
    message: str,
    username: str = "",
    first_name: str = "Patient",
    on_booking_created: Optional[Any] = None,
) -> dict[str, Any]:
    session = _USER_SESSIONS.setdefault(telegram_id, {})
    message = message.strip()
    if message.startswith("/"):
        message = message.split()[0].split("@")[0].lower()
    message = {
        "/book": "Book an appointment",
        "/myappointments": "My appointments",
        "/cancel": "Cancel appointment",
    }.get(message, message)

    _append_runtime_chat(telegram_id, "user", message, display_name=first_name or username or "Patient")

    def quick_reply(intent: str, reply: str, metadata: dict) -> dict[str, Any]:
        _append_runtime_chat(telegram_id, "assistant", reply, intent=intent, metadata=metadata, display_name="MediDesk Bot")
        return {"telegram_id": telegram_id, "intent": intent, "reply": reply, "metadata": metadata}

    if EMERGENCY_RE.search(message.lower()):
        hospital = db.query(Hospital).first()
        number = hospital.emergency_contact if hospital else "108"
        return quick_reply(
            "emergency",
            f"This may be an emergency. Please call {number} or 108 now, or go to the nearest emergency department.",
            {},
        )

    if message.lower() in {"book an appointment", "book appointment"}:
        session.clear()

    if message == "confirm_booking" and not session.get("awaiting_confirmation"):
        return quick_reply(
            "book",
            "This booking session has expired. Please start again.",
            {"buttons": _main_menu_buttons()},
        )

    def supervisor_node(state: AgentState) -> AgentState:
        low_msg = state["message"].lower()
        if any(w in low_msg for w in ["show", "list", "lsit", "available"]) and re.search(r"\b(?:doc|docs|doctor|doctors)\b", low_msg):
            session.clear()
            return {**state, "intent": "book", "extracted": {}}
        if RAG_RE.search(low_msg):
            return {**state, "intent": "rag", "extracted": {}}
        if low_msg.strip() in {"status_present", "status_past", "present", "upcoming", "past", "history"} or (
            "cancel" not in low_msg and any(w in low_msg for w in ["show appointment", "show my appointment", "my appointment", "my appointments"])
        ):
            return {**state, "intent": "status", "extracted": {}}

        doctors = db.query(Doctor).filter(Doctor.is_active.is_(True)).all()
        depts = db.query(Department).filter(Department.is_active.is_(True)).all()
        extracted = _extract_chat_entities(state["message"], session, doctors, depts)
        intent = _classify_intent(state["message"], session, extracted=extracted)
        return {**state, "intent": intent, "extracted": extracted}

    def route_from_supervisor(state: AgentState) -> str:
        intent = state.get("intent", "smalltalk")
        if intent == "book":
            return "booking_agent"
        if intent == "cancel":
            return "cancellation_agent"
        if intent == "status":
            return "status_agent"
        if intent == "rag":
            return "knowledge_agent"
        return "smalltalk_agent"

    def smalltalk_agent_node(state: AgentState) -> AgentState:
        msg = state["message"].strip()
        low = re.sub(r"[^\w\s/_]", "", msg.lower()).strip()
        if low in FAREWELL_WORDS:
            reply = "Goodbye! Take care and stay healthy. Message me anytime you need an appointment."
            return {**state, "response": reply, "metadata": {"type": "smalltalk"}}
        if low in {"no", "no thanks", "nope", "nevermind", "cancel_booking_flow"}:
            reply = "No problem at all! Your booking was not placed. Let me know anytime if you need anything else."
            return {**state, "response": reply, "metadata": {"type": "smalltalk", "buttons": _main_menu_buttons()}}
        if low in THANKS_WORDS:
            reply = "You're very welcome! Wishing you good health—feel free to reach out anytime."
            return {**state, "response": reply, "metadata": {"type": "smalltalk", "buttons": _main_menu_buttons()}}

        hospital = db.query(Hospital).first()
        hosp_name = hospital.name if hospital else "MediDesk General Hospital"
        is_greeting = low in GREETING_WORDS or low in RESET_WORDS
        if is_greeting:
            fallback = (
                f"Hello {first_name}! Welcome to {hosp_name}. "
                "I can help you book an appointment, check doctor slots & fees, cancel a booking, "
                "or answer questions about hospital timings and insurance. How can I help you today?"
            )
            instruction = (
                f"You are MediDesk, the friendly AI assistant for {hosp_name}. "
                "Greet the user warmly in 2 natural sentences and briefly mention you can help with booking appointments, doctor slots/fees, cancellations, or hospital timings."
            )
        else:
            fallback = f"Got it! I'm {hosp_name}'s assistant—let me know if you'd like to book an appointment, check your booking, or ask about hospital services."
            instruction = (
                f"You are MediDesk, the friendly AI assistant for {hosp_name}. "
                "Respond naturally to the user's message in 1-2 short sentences (do NOT repeat 'Welcome to MediDesk General Hospital'), "
                "and if it's off-topic, politely mention you're here to help with hospital appointments and services."
            )
        reply = _maybe_polish_with_groq(instruction, fallback, msg, recent_history=get_runtime_chat_history(telegram_id, limit=6))
        return {**state, "response": reply, "metadata": {"type": "smalltalk", "buttons": _main_menu_buttons()}}

    def booking_agent_node(state: AgentState) -> AgentState:
        msg = state["message"].strip()
        low = msg.lower()
        ext = state.get("extracted") or {}
        session["flow"] = "booking"

        if "follow" in low:
            session["visit_type"] = "follow_up"

        # If we are already collecting patient details after slot selection,
        # parse against prior session state first so a single-word Name isn't reused as City
        # Allow changing slot, date, doctor, or patient fields before Confirm Booking
        if session.get("awaiting_patient_details"):
            if ("change" in low or "another" in low or "different" in low or "move" in low) and (
                "slot" in low or "time" in low or _parse_time(msg) is not None
            ):
                session.pop("awaiting_confirmation", None)
                new_t = _parse_time(msg)
                if new_t:
                    session["slot_start"] = new_t
                    session.pop("awaiting_patient_details", None)
                else:
                    session.pop("slot_start", None)
                    session.pop("awaiting_patient_details", None)
            elif ("change" in low or "another" in low or "different" in low) and ("date" in low or "data" in low):
                session.pop("date", None)
                session.pop("slot_start", None)
                session.pop("awaiting_patient_details", None)
                session.pop("awaiting_confirmation", None)
            elif ("change" in low or "other" in low or "another" in low or "different" in low) and ("doc" in low or "doctor" in low):
                session.pop("doctor_id", None)
                session.pop("date", None)
                session.pop("slot_start", None)
                session.pop("awaiting_patient_details", None)
                session.pop("awaiting_confirmation", None)
            elif any(p in low for p in ["change name", "edit name"]):
                session.pop("patient_name", None)
                session.pop("awaiting_confirmation", None)
                return {**state, "response": "Sure! Please enter the updated Patient Name.", "metadata": {"step": "collect_patient_details"}}
            elif any(p in low for p in ["change age", "edit age"]):
                session.pop("patient_age", None)
                session.pop("awaiting_confirmation", None)
                return {**state, "response": "Sure! Please enter the updated Age.", "metadata": {"step": "collect_patient_details"}}
            elif any(p in low for p in ["change gender", "edit gender"]):
                session.pop("patient_gender", None)
                session.pop("awaiting_confirmation", None)
                return {**state, "response": "Sure! Please enter the updated Gender (Male/Female/Other).", "metadata": {"step": "collect_patient_details"}}
            elif any(p in low for p in ["change city", "edit city"]):
                session.pop("patient_city", None)
                session.pop("awaiting_confirmation", None)
                return {**state, "response": "Sure! Please enter the updated City.", "metadata": {"step": "collect_patient_details"}}
            elif not (session.get("awaiting_confirmation") and low in {"confirm_booking", "confirm", "yes", "ok", "okay"}):
                parsed = _parse_patient_details(msg, session)
                session.update(parsed)

        # Apply any LLM-extracted patient details for still-missing fields
        if ext.get("patient_name") and not session.get("patient_name"):
            session["patient_name"] = str(ext["patient_name"]).strip()
        if ext.get("age") is not None and session.get("patient_age") is None:
            try:
                age_val = int(ext["age"])
                if 1 <= age_val <= 120:
                    session["patient_age"] = age_val
            except (TypeError, ValueError):
                pass
        if ext.get("gender") and not session.get("patient_gender"):
            session["patient_gender"] = str(ext["gender"]).capitalize()
        if ext.get("city") and not session.get("patient_city"):
            session["patient_city"] = str(ext["city"]).strip()

        if not session.get("awaiting_patient_details"):
            depts = db.query(Department).filter(Department.is_active.is_(True)).all()
            doctors = db.query(Doctor).filter(Doctor.is_active.is_(True)).all()

            dept_search = f"{low} {(ext.get('department') or '').lower()}"
            for dep in depts:
                if dep.name.lower() in dept_search:
                    session["department_id"] = dep.id
                    session.pop("doctor_id", None)

            # Accept numeric choice from a previously listed doctor list (e.g., "1" or "2")
            listed_ids = session.get("listed_doctor_ids") or []
            if re.fullmatch(r"\d{1,2}", low) and listed_ids:
                pick_idx = int(low) - 1
                if 0 <= pick_idx < len(listed_ids):
                    picked_id = listed_ids[pick_idx]
                    picked_doc = next((d for d in doctors if d.id == picked_id), None)
                    if picked_doc:
                        session["doctor_id"] = picked_doc.id
                        session["department_id"] = picked_doc.department_id
                        session.pop("listed_doctor_ids", None)
                        session.pop("slot_start", None)
                        session.pop("awaiting_patient_details", None)
                        session.pop("awaiting_confirmation", None)

            doc_first_tokens = {
                tok
                for d in doctors
                for tok in re.findall(r"[a-z]{3,}", d.name.lower().replace("dr.", ""))
                if tok not in {"and", "the", "for"}
            }
            wants_other = any(
                p in low
                for p in ["other doctor", "another doctor", "another docotr", "different doctor", "change doctor", "not this doctor", "not that doctor"]
            ) or any(re.search(rf"\bnot\s+(?:dr\.?\s*)?{tok}\b", low) for tok in doc_first_tokens)
            if wants_other:
                excluded_id = session.pop("doctor_id", None)
                session.pop("slot_start", None)
                session.pop("awaiting_patient_details", None)
                session.pop("awaiting_confirmation", None)
                remaining = [
                    d for d in doctors
                    if d.id != excluded_id and not any(t in low for t in re.findall(r"[a-z]{3,}", d.name.lower().replace("dr.", "")))
                ] or doctors
                session["listed_doctor_ids"] = [d.id for d in remaining]
                doc_lines = "\n".join(
                    f"{idx}. {d.name} ({d.specialization}) — ₹{int(d.consultation_fee)}"
                    for idx, d in enumerate(remaining, start=1)
                )
                doc_btns = _chunk_buttons(
                    [{"text": f"{d.name} (₹{int(d.consultation_fee)})", "callback_data": d.name} for d in remaining],
                    1,
                )
                return {
                    **state,
                    "response": f"Sure! Here are the other available doctors:\n\n{doc_lines}\n\nTap a doctor below or reply with the doctor's name and preferred date.",
                    "metadata": {"step": "select_doctor", "buttons": doc_btns},
                }

            doc_search = f"{low} {(ext.get('doctor_name') or '').lower()}"
            ignored_tokens = {"and", "for", "the", "not", "with", "have", "you", "doc", "doctor", "doctors", "book", "slot", "date", "time", "want", "need", "can", "please"}
            msg_tokens = {t for t in re.findall(r"[a-z]{3,}", doc_search) if t not in ignored_tokens}
            for doc in doctors:
                doc_clean = doc.name.lower().replace("dr.", "").strip()
                doc_tokens = {t for t in re.findall(r"[a-z]{3,}", doc_clean) if t not in ignored_tokens}
                if doc.name.lower() in doc_search or doc_clean in doc_search or bool(doc_tokens & msg_tokens):
                    if session.get("doctor_id") != doc.id:
                        session.pop("slot_start", None)
                        session.pop("awaiting_patient_details", None)
                        session.pop("awaiting_confirmation", None)
                    session["doctor_id"] = doc.id
                    session["department_id"] = doc.department_id
                    session.pop("listed_doctor_ids", None)
                    break

            parsed_date = None
            if ext.get("date"):
                try:
                    parsed_date = date.fromisoformat(str(ext["date"]))
                except ValueError:
                    parsed_date = None
            if not parsed_date:
                parsed_date = _parse_date(msg)
            if parsed_date:
                session["date"] = parsed_date

            parsed_time = None
            if ext.get("time"):
                parsed_time = _parse_time(str(ext["time"]))
            if not parsed_time:
                parsed_time = _parse_time(msg)
            if parsed_time:
                session["slot_start"] = parsed_time

        # 1. Select Doctor (or recommend based on symptoms)
        doctors = db.query(Doctor).filter(Doctor.is_active.is_(True)).all()
        depts = db.query(Department).filter(Department.is_active.is_(True)).all()
        if "doctor_id" not in session:
            # Check if patient described symptoms (either via SYMPTOM_WORDS or LLM-extracted symptoms)
            rec_docs = []
            has_symptoms = bool(ext.get("symptoms")) or any(
                w in re.sub(r"[^\w\s]", "", low).split() for w in SYMPTOM_WORDS
            )
            if has_symptoms:
                rec_docs = _recommend_doctors_for_symptoms(msg, doctors, depts)
            if len(rec_docs) == 1:
                rec_doc = rec_docs[0]
                session["doctor_id"] = rec_doc.id
                session["department_id"] = rec_doc.department_id
                if "date" not in session:
                    return {
                        **state,
                        "response": (
                            f"I'm sorry you're not feeling well. Based on your symptoms, I recommend consulting {rec_doc.name} ({rec_doc.specialization}, {rec_doc.experience_years} yrs exp).\n"
                            f"Consultation fee: ₹{int(rec_doc.consultation_fee)} (Follow-up: ₹{int(rec_doc.follow_up_fee)}).\n\n"
                            "Please tap a date below or type your preferred date (e.g., 'today', 'tomorrow', or YYYY-MM-DD)."
                        ),
                        "metadata": {"step": "select_date", "doctor_id": rec_doc.id, "recommended_by_symptoms": True, "buttons": _date_buttons()},
                    }
            if len(rec_docs) > 1:
                session["department_id"] = rec_docs[0].department_id
                session["listed_doctor_ids"] = [d.id for d in rec_docs]
                doc_lines = "\n".join(
                    f"{idx}. {d.name} ({d.specialization}, {d.experience_years} yrs) — ₹{int(d.consultation_fee)}"
                    for idx, d in enumerate(rec_docs, start=1)
                )
                doc_btns = _chunk_buttons(
                    [{"text": f"{d.name} (₹{int(d.consultation_fee)})", "callback_data": d.name} for d in rec_docs],
                    1,
                )
                return {
                    **state,
                    "response": (
                        f"I'm sorry you're not feeling well. Here are our available specialists who can help:\n\n{doc_lines}\n\n"
                        "Tap a doctor below or reply with the doctor's name (or number) and your preferred date."
                    ),
                    "metadata": {"step": "select_doctor", "recommended_by_symptoms": True, "buttons": doc_btns},
                }

            filtered_docs = (
                [d for d in doctors if d.department_id == session["department_id"]]
                if "department_id" in session
                else doctors
            )
            if not filtered_docs:
                return {**state, "response": "No active doctors found in that department. Please choose another department."}

            if "department_id" not in session and len(depts) > 1 and not any(d.name.lower() in low for d in doctors):
                session["listed_doctor_ids"] = [d.id for d in filtered_docs]
                dept_list = ", ".join(d.name for d in depts)
                doc_lines = "\n".join(
                    f"{idx}. {d.name} ({d.specialization}) — ₹{int(d.consultation_fee)}"
                    for idx, d in enumerate(filtered_docs, start=1)
                )
                doc_btns = _chunk_buttons(
                    [{"text": f"{d.name} (₹{int(d.consultation_fee)})", "callback_data": d.name} for d in filtered_docs],
                    1,
                )
                reply = (
                    f"Which department or doctor would you like to book?\n"
                    f"Departments: {dept_list}\n\nAvailable Doctors:\n{doc_lines}\n\n"
                    "Tap a doctor below or type the doctor's name and preferred date (e.g., 'Dr. Ramesh Kumar tomorrow')."
                )
                return {**state, "response": reply, "metadata": {"step": "select_doctor", "buttons": doc_btns}}

            if len(filtered_docs) == 1:
                session["doctor_id"] = filtered_docs[0].id
            else:
                session["listed_doctor_ids"] = [d.id for d in filtered_docs]
                doc_lines = "\n".join(
                    f"{idx}. {d.name} ({d.specialization}, {d.experience_years} yrs) — Fee: ₹{int(d.consultation_fee)}"
                    for idx, d in enumerate(filtered_docs, start=1)
                )
                doc_btns = _chunk_buttons(
                    [{"text": f"{d.name} (₹{int(d.consultation_fee)})", "callback_data": d.name} for d in filtered_docs],
                    1,
                )
                return {
                    **state,
                    "response": f"Available doctors:\n{doc_lines}\n\nTap a doctor below or type the doctor's name and your preferred date.",
                    "metadata": {"step": "select_doctor", "buttons": doc_btns},
                }

        doctor = db.query(Doctor).filter(Doctor.id == session["doctor_id"], Doctor.is_active.is_(True)).first()
        if not doctor:
            session.pop("doctor_id", None)
            return {**state, "response": "That doctor is no longer available. Please choose another doctor."}

        # 2. Select Date
        if "date" not in session:
            return {
                **state,
                "response": (
                    f"Selected {doctor.name} ({doctor.specialization}, {doctor.experience_years} yrs exp).\n"
                    f"Consultation fee: ₹{int(doctor.consultation_fee)} (Follow-up: ₹{int(doctor.follow_up_fee)}).\n\n"
                    "Please choose a date below or type your preferred date (e.g., 'today', 'tomorrow', or YYYY-MM-DD):"
                ),
                "metadata": {"step": "select_date", "doctor_id": doctor.id, "buttons": _date_buttons()},
            }

        target_date: date = session["date"]

        # 3. Select Slot (with inline buttons)
        if "slot_start" not in session:
            avail_info = get_doctor_slots_for_date(db, doctor, target_date)
            open_slots = [s["slot_start"] for s in avail_info.get("slots", []) if s["available"]]
            if not open_slots:
                reason = avail_info.get("reason") or "No slots available."
                session.pop("date", None)
                return {
                    **state,
                    "response": f"{doctor.name} has no available slots on {target_date.isoformat()} ({reason}). Please choose another date.",
                    "metadata": {"step": "select_date", "buttons": _date_buttons()},
                }

            return {
                **state,
                "response": (
                    f"Available slots – {target_date.strftime('%d %B %Y')} ({doctor.name}, ₹{int(doctor.consultation_fee)}):\n"
                    "Select your preferred time:"
                ),
                "metadata": {"step": "select_slot", "slots": open_slots, "buttons": _slot_buttons(open_slots)},
            }

        slot_time: time = session["slot_start"]
        # Validate requested slot immediately before collecting patient details
        if not session.get("awaiting_patient_details") and not session.get("awaiting_confirmation"):
            slot_ok, _slot_end, slot_err = validate_slot_for_booking(db, doctor, target_date, slot_time)
            if not slot_ok:
                session.pop("slot_start", None)
                avail_info = get_doctor_slots_for_date(db, doctor, target_date)
                open_slots = [s["slot_start"] for s in avail_info.get("slots", []) if s["available"]]
                if not open_slots:
                    session.pop("date", None)
                    return {
                        **state,
                        "response": f"{slot_err} {doctor.name} has no remaining open slots on {target_date.isoformat()}. Please choose another date.",
                        "metadata": {"step": "select_date", "buttons": _date_buttons()},
                    }
                return {
                    **state,
                    "response": f"{slot_err}\nAvailable slots on {target_date.isoformat()} ({doctor.name}):",
                    "metadata": {"step": "select_slot", "slots": open_slots, "buttons": _slot_buttons(open_slots)},
                }

        # 4. Collect Name, Age, Gender, City before confirming slot
        missing = []
        if not session.get("patient_name"):
            missing.append("Name")
        if session.get("patient_age") is None:
            missing.append("Age")
        if not session.get("patient_gender"):
            missing.append("Gender (Male/Female/Other)")
        if not session.get("patient_city"):
            missing.append("City")

        if missing:
            session["awaiting_patient_details"] = True
            captured = []
            if session.get("patient_name"):
                captured.append(f"Name: {session['patient_name']}")
            if session.get("patient_age") is not None:
                captured.append(f"Age: {session['patient_age']}")
            if session.get("patient_gender"):
                captured.append(f"Gender: {session['patient_gender']}")
            if session.get("patient_city"):
                captured.append(f"City: {session['patient_city']}")

            if captured:
                return {
                    **state,
                    "response": (
                        f"Got it ({', '.join(captured)}).\n"
                        f"Please provide your remaining detail(s): {', '.join(missing)}."
                    ),
                    "metadata": {"step": "collect_patient_details", "missing": missing, "captured": captured},
                }

            return {
                **state,
                "response": (
                    f"Slot {slot_time.strftime('%H:%M')} with {doctor.name} on {target_date.isoformat()} selected.\n"
                    f"To book this slot, please provide your {', '.join(missing)}.\n\n"
                    "You can send them all together (e.g., Rahul Sharma, 32, Male, Bengaluru) or one by one."
                ),
                "metadata": {"step": "collect_patient_details", "missing": missing},
            }

        # 5. Ask for final confirmation before saving to DB (with inline buttons)
        visit_type = session.get("visit_type", "consultation")
        applicable_fee = doctor.follow_up_fee if visit_type == "follow_up" else doctor.consultation_fee
        is_confirmed = low in {"confirm_booking", "confirm", "yes", "ok", "okay"}
        if not session.get("awaiting_confirmation") or not is_confirmed:
            session["awaiting_confirmation"] = True
            return {
                **state,
                "response": (
                    "Please confirm your appointment details:\n"
                    f"• Doctor: {doctor.name} ({doctor.specialization})\n"
                    f"• Date: {target_date.isoformat()}\n"
                    f"• Time: {slot_time.strftime('%H:%M')}\n"
                    f"• Visit Type: {'Follow-up' if visit_type == 'follow_up' else 'Consultation'}\n"
                    f"• Patient: {session['patient_name']} ({session['patient_age']} yrs, {session['patient_gender']}, {session['patient_city']})\n"
                    f"• Fee: ₹{int(applicable_fee)}"
                ),
                "metadata": {
                    "step": "confirm_booking",
                    "buttons": [[
                        {"text": "✅ Confirm Booking", "callback_data": "confirm_booking"},
                        {"text": "❌ No, Thanks", "callback_data": "cancel_booking_flow"},
                    ]],
                },
            }

        # 6. Book atomically and store ONLY the appointment + patient + telegram_id
        session.pop("awaiting_confirmation", None)
        try:
            appt = book_appointment_tx(
                db=db,
                doctor_id=doctor.id,
                appointment_date=target_date,
                slot_start=slot_time,
                patient_name=session["patient_name"],
                patient_age=session["patient_age"],
                patient_gender=session["patient_gender"],
                patient_city=session["patient_city"],
                telegram_id=telegram_id,
                telegram_username=username,
                visit_type=visit_type,
                booking_source="telegram",
            )
            p_name = session["patient_name"]
            p_age = session["patient_age"]
            p_gender = session["patient_gender"]
            p_city = session["patient_city"]
            session.clear()
            if on_booking_created:
                on_booking_created(appt)
            reply = format_booking_confirmation(
                token=appt.token_number,
                patient_name=p_name,
                patient_age=p_age,
                patient_gender=p_gender,
                patient_city=p_city,
                telegram_id=telegram_id,
                doctor_name=doctor.name,
                appt_date=appt.appointment_date.isoformat(),
                slot_start=appt.slot_start.strftime("%H:%M"),
                slot_end=appt.slot_end.strftime("%H:%M"),
                fee=appt.fee_amount,
            )
            return {**state, "response": reply, "metadata": {"step": "booked", "token": appt.token_number, "appointment_id": appt.id}}
        except BookingError as exc:
            session.pop("slot_start", None)
            session.pop("awaiting_patient_details", None)
            session.pop("awaiting_confirmation", None)
            avail_info = get_doctor_slots_for_date(db, doctor, target_date)
            open_slots = [s["slot_start"] for s in avail_info.get("slots", []) if s["available"]]
            if not open_slots:
                session.pop("date", None)
                return {
                    **state,
                    "response": f"Could not book that slot: {exc.message}\nNo slots remain on {target_date.isoformat()}. Please choose another date.",
                    "metadata": {"step": "select_date", "error": exc.message, "buttons": _date_buttons()},
                }
            slot_hint = ", ".join(open_slots)
            return {
                **state,
                "response": f"Could not book that slot: {exc.message}\nAvailable slots on {target_date.isoformat()}: {slot_hint}",
                "metadata": {"step": "select_slot", "error": exc.message, "slots": open_slots, "buttons": _slot_buttons(open_slots)},
            }

    def cancellation_agent_node(state: AgentState) -> AgentState:
        msg = state["message"].strip()
        token_match = re.search(r"\b(MD-\d{8}-[A-Z0-9]{4})\b", msg.upper())

        if not token_match:
            session["flow"] = "cancel"
            my_appts = (
                db.query(Appointment)
                .filter(
                    Appointment.telegram_id == str(telegram_id),
                    Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
                )
                .order_by(Appointment.appointment_date.asc(), Appointment.slot_start.asc())
                .all()
            )
            if my_appts:
                lines = []
                cancel_btns = []
                for a in my_appts:
                    doc = db.query(Doctor).filter(Doctor.id == a.doctor_id).first()
                    doc_name = doc.name if doc else "Doctor"
                    lines.append(f"• {a.token_number} ({doc_name}, {a.appointment_date.isoformat()} {a.slot_start.strftime('%H:%M')})")
                    cancel_btns.append({"text": f"❌ {a.token_number}", "callback_data": f"cancel {a.token_number}"})
                return {
                    **state,
                    "response": (
                        "Tap an appointment below to cancel, or enter its Token ID (e.g., MD-20261214-AB12).\n\n"
                        "Your active appointments:\n" + "\n".join(lines)
                    ),
                    "metadata": {"step": "ask_cancel_token", "buttons": _chunk_buttons(cancel_btns, 1)},
                }
            session.clear()
            return {
                **state,
                "response": "You have no active appointments booked under your Telegram account to cancel.",
                "metadata": {"step": "no_active_appointments", "buttons": _main_menu_buttons()},
            }

        token_str = token_match.group(1)
        appt = db.query(Appointment).filter(Appointment.token_number == token_str).first()
        if not appt:
            session.clear()
            return {
                **state,
                "response": f"No appointment found with token {token_str}. Please check your Token ID and try again.",
                "metadata": {"error": "not_found"},
            }

        # Strict ownership check: appointment must belong to this exact Telegram ID
        if not appt.telegram_id or str(appt.telegram_id) != str(telegram_id):
            session.clear()
            return {
                **state,
                "response": f"Access denied: Appointment {token_str} does not belong to your Telegram account. You can only cancel your own bookings.",
                "metadata": {"error": "unauthorized_token"},
            }

        try:
            res = request_cancellation(
                db=db,
                appointment_id=appt.id,
                reason=f"Telegram request: {msg[:180]}",
                requested_by="patient_telegram",
            )
            session.clear()
            return {**state, "response": res["message"], "metadata": res}
        except BookingError as exc:
            session.clear()
            return {**state, "response": f"Cancellation failed: {exc.message}", "metadata": {"error": exc.message}}

    def status_agent_node(state: AgentState) -> AgentState:
        from zoneinfo import ZoneInfo

        low = state["message"].strip().lower()
        if low not in {"status_present", "status_past", "present", "upcoming", "past", "history"}:
            return {
                **state,
                "response": "Which appointments would you like to view?",
                "metadata": {
                    "step": "select_status_filter",
                    "buttons": [
                        [
                            {"text": "📅 Present / Upcoming", "callback_data": "status_present"},
                            {"text": "🕘 Past Appointments", "callback_data": "status_past"},
                        ]
                    ],
                },
            }

        want_past = low in {"status_past", "past", "history"}
        appts = (
            db.query(Appointment)
            .filter(Appointment.telegram_id == str(telegram_id))
            .order_by(Appointment.appointment_date.desc(), Appointment.slot_start.desc())
            .all()
        )
        now_ist = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
        filtered = [
            a for a in appts
            if (datetime.combine(a.appointment_date, a.slot_start) < now_ist) == want_past
        ][:15]

        label = "Past" if want_past else "Present / Upcoming"
        if not filtered:
            return {
                **state,
                "response": f"You have no {label.lower()} appointments on record.",
                "metadata": {"count": 0, "buttons": _main_menu_buttons()},
            }
        lines = []
        for a in filtered:
            doc = db.query(Doctor).filter(Doctor.id == a.doctor_id).first()
            doc_name = doc.name if doc else f"Doctor #{a.doctor_id}"
            lines.append(f"- {a.token_number}: {doc_name} on {a.appointment_date.isoformat()} at {a.slot_start.strftime('%H:%M')} [{a.status}]")
        return {**state, "response": f"Your {label} appointments:\n" + "\n".join(lines), "metadata": {"count": len(filtered)}}

    def knowledge_agent_node(state: AgentState) -> AgentState:
        msg = state["message"].strip()
        low = msg.lower()
        hospital = db.query(Hospital).first()

        # 1. Identify exactly what the patient is asking
        if re.search(r"\b(holiday|holidays|christmas|new year|diwali|republic day|independence day)\b", low):
            topic = "holidays"
        elif re.search(r"\b(timing|timings|opening|open|closed|closing|opd hours)\b", low):
            topic = "timings"
        elif re.search(r"\b(address|location|where are you)\b", low):
            topic = "address"
        elif re.search(r"\b(phone|contact|email|call|number)\b", low):
            topic = "contact"
        elif re.search(r"\b(emergency|ambulance|trauma)\b", low):
            topic = "emergency"
        elif re.search(r"\b(facility|facilities|mri|x-ray|pharmacy|icu|lab|blood bank)\b", low):
            topic = "facilities"
        elif re.search(r"\b(insurance|cashless|billing)\b", low):
            topic = "insurance"
        elif re.search(r"\b(cancel|cancellation|refund)\b", low):
            topic = "cancellation"
        elif re.search(r"\b(book|booking|appointment policy)\b", low):
            topic = "booking"
        elif re.search(r"\b(privacy|personal data|data protection)\b", low):
            topic = "privacy"
        elif re.search(r"\b(patient rights|responsibilities|code of conduct)\b", low):
            topic = "patient_rights"
        else:
            topic = "general"

        # 2. Answer hospital timings directly from live configuration
        if topic == "timings" and hospital:
            timings = hospital.timings or {}

            def format_hours(value):
                value = str(value)
                match = re.match(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", value)
                if not match:
                    return value
                start = datetime.strptime(match.group(1), "%H:%M")
                end = datetime.strptime(match.group(2), "%H:%M")
                return f"{start.strftime('%I:%M %p').lstrip('0')} - {end.strftime('%I:%M %p').lstrip('0')}"

            day_names = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}
            lines = []
            for day in ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]:
                value = next((v for k, v in timings.items() if k.lower().startswith(day)), None)
                if value:
                    lines.append(f"- {day_names[day]}: {format_hours(value)}")

            reply = (
                f"{hospital.name} OPD timings:\n"
                + "\n".join(lines)
                + "\n\nEmergency services are available 24/7."
            )
            return {
                **state,
                "response": reply,
                "metadata": {"type": "live_hospital_data", "topic": topic, "rag_hits": 0},
            }

        # 3. Retrieve only top 2 relevant knowledge-base chunks
        hits = search_knowledge_base(db, msg, top_k=2)

        # 4. Build context using only the requested live information
        context_parts = []
        if hospital:
            if topic == "holidays":
                holidays = hospital.holidays or []
                context_parts.append(
                    "Hospital holidays:\n" + ("\n".join(f"- {h.get('date')}: {h.get('name')}" for h in holidays) or "No upcoming holidays listed.")
                )
            elif topic == "address":
                context_parts.append(f"Hospital address: {hospital.address}")
            elif topic == "contact":
                context_parts.append(f"Phone: {hospital.contact_phone}\nEmail: {hospital.contact_email}")
            elif topic == "emergency":
                context_parts.append(f"Emergency contact: {hospital.emergency_contact}")
            elif topic == "facilities":
                context_parts.append("Facilities:\n" + "\n".join(f"- {f}" for f in (hospital.facilities or [])))

        for hit in hits:
            content = str(hit.get("content", "")).strip()
            if content:
                context_parts.append(content[:1800])

        if not context_parts:
            return {
                **state,
                "response": "I couldn't find verified information about that. Please contact hospital administration for assistance.",
                "metadata": {"type": "knowledge", "topic": topic, "rag_hits": 0},
            }

        context = "\n\n".join(context_parts)
        instruction = (
            "You are MediDesk, a friendly and professional hospital assistant. "
            "Understand exactly what the patient is asking and answer that question directly. "
            "Use ONLY the verified hospital information provided. "
            "Give a complete, natural answer with enough detail to be useful. "
            "Use 2-5 sentences for normal questions and bullet points when listing information. "
            "Do not make answers unnecessarily short or unnecessarily long. "
            "Do not omit relevant details. "
            "Never repeat entire knowledge-base documents. "
            "Never invent hospital information, doctor details, fees, timings, or policies. "
            "If information is unavailable, politely say so. "
            "Do not output raw document titles, internal tags, or source labels.\n\n"
            f"PATIENT QUESTION: {msg}\n"
            f"QUESTION CATEGORY: {topic}"
        )
        polished = _maybe_polish_with_groq(instruction, context, msg, recent_history=None)
        return {
            **state,
            "response": polished,
            "metadata": {"type": "knowledge", "topic": topic, "rag_hits": len(hits)},
        }

    graph = StateGraph(AgentState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("smalltalk_agent", smalltalk_agent_node)
    graph.add_node("booking_agent", booking_agent_node)
    graph.add_node("cancellation_agent", cancellation_agent_node)
    graph.add_node("status_agent", status_agent_node)
    graph.add_node("knowledge_agent", knowledge_agent_node)

    graph.set_entry_point("supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_from_supervisor,
        {
            "smalltalk_agent": "smalltalk_agent",
            "booking_agent": "booking_agent",
            "cancellation_agent": "cancellation_agent",
            "status_agent": "status_agent",
            "knowledge_agent": "knowledge_agent",
        },
    )
    graph.add_edge("smalltalk_agent", END)
    graph.add_edge("booking_agent", END)
    graph.add_edge("cancellation_agent", END)
    graph.add_edge("status_agent", END)
    graph.add_edge("knowledge_agent", END)

    app = graph.compile()
    result = app.invoke(
        {
            "telegram_id": telegram_id,
            "username": username,
            "first_name": first_name,
            "message": message,
        }
    )

    reply_text = result.get("response", "How can I assist you today?")
    intent = result.get("intent", "general")
    metadata = result.get("metadata", {})

    _append_runtime_chat(telegram_id, "assistant", reply_text, intent=intent, metadata=metadata, display_name="MediDesk Bot")

    return {
        "telegram_id": telegram_id,
        "intent": intent,
        "reply": reply_text,
        "metadata": metadata,
    }
