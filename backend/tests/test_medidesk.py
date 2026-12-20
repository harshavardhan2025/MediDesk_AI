from datetime import date, datetime, time, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Appointment, Doctor, DoctorLeave, Hospital, ScheduleOverride
from app.seed import seed_database
from app.services.booking import BookingError, book_appointment_tx
from app.services.cancellation import request_cancellation, review_cancellation_request
from app.services.scheduling import validate_slot_for_booking


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test_medidesk.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    seed_database(db)
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def client(db_session, monkeypatch):
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "build_telegram_application", lambda: None)

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _next_weekday(target_dow: int) -> date:
    d = date.today() + timedelta(days=1)
    while d.weekday() != target_dow:
        d += timedelta(days=1)
    return d


def test_appointment_time_validations(db_session):
    doc = db_session.query(Doctor).filter(Doctor.name == "Dr. Ramesh Kumar").first()
    assert doc is not None
    monday = _next_weekday(0)  # Dr. Ramesh works 09:00-13:00, break 11:00-11:20, 20-min slots
    sunday = _next_weekday(6)  # Hospital & doctor closed on Sunday

    # 1. Past date -> Reject
    ok, _, err = validate_slot_for_booking(db_session, doc, date.today() - timedelta(days=1), time(9, 0))
    assert not ok and "past date" in err.lower()

    # 2. Past time today -> Reject
    now_noon = datetime.combine(date.today(), time(12, 0))
    ok, _, err = validate_slot_for_booking(db_session, doc, date.today(), time(9, 0), now_dt=now_noon)
    assert not ok and "past time" in err.lower()

    # 3. Hospital closed (Sunday) -> Reject
    ok, _, err = validate_slot_for_booking(db_session, doc, sunday, time(9, 0))
    assert not ok and "closed" in err.lower()

    # 4. Break time (11:00) -> Reject
    ok, _, err = validate_slot_for_booking(db_session, doc, monday, time(11, 0))
    assert not ok and "break" in err.lower()

    # 5. Valid future slot -> Allow
    ok, slot_end, err = validate_slot_for_booking(db_session, doc, monday, time(9, 0))
    assert ok and slot_end == time(9, 20) and err is None

    # 6. Book slot & verify duplicate booking is rejected
    appt = book_appointment_tx(
        db_session,
        doctor_id=doc.id,
        appointment_date=monday,
        slot_start=time(9, 0),
        patient_name="Test Patient",
        patient_phone="9999900001",
    )
    assert appt.token_number.startswith("MD-")

    with pytest.raises(BookingError) as exc_info:
        book_appointment_tx(
            db_session,
            doctor_id=doc.id,
            appointment_date=monday,
            slot_start=time(9, 0),
            patient_name="Second Patient",
            patient_phone="9999900002",
        )
    assert exc_info.value.status_code == 409

    # 7. Doctor on leave -> Reject
    wednesday = _next_weekday(2)
    db_session.add(DoctorLeave(doctor_id=doc.id, leave_date=wednesday, reason="Conference", is_full_day=True))
    db_session.commit()
    ok, _, err = validate_slot_for_booking(db_session, doc, wednesday, time(9, 0))
    assert not ok and "leave" in err.lower()

    # 8. Daily capacity reached -> Reject (pick a non-holiday weekday)
    cap_day = _next_weekday(4)
    if cap_day.month == 12 and cap_day.day == 25:
        cap_day += timedelta(days=7)
    doc.max_patients_per_day = 1
    db_session.commit()
    book_appointment_tx(db_session, doc.id, cap_day, time(10, 0), patient_name="Cap 1", patient_phone="9999900003")
    ok, _, err = validate_slot_for_booking(db_session, doc, cap_day, time(10, 20))
    assert not ok and "capacity" in err.lower()


def test_cancellation_policy_and_approval_workflow(db_session):
    doc = db_session.query(Doctor).filter(Doctor.name == "Dr. Ramesh Kumar").first()
    monday = _next_weekday(0)
    appt = book_appointment_tx(
        db_session,
        doctor_id=doc.id,
        appointment_date=monday,
        slot_start=time(10, 0),
        patient_name="Cancel Tester",
        patient_phone="9999900010",
    )

    # 1. Before 2-hour cutoff (e.g., 07:30 for 10:00 appt) -> Auto-cancelled & slot released
    res_auto = request_cancellation(
        db_session,
        appt.id,
        reason="Plans changed",
        now_dt=datetime.combine(monday, time(7, 30)),
    )
    assert res_auto["outcome"] == "auto_cancelled"
    assert res_auto["appointment_status"] == "Cancelled"

    # Slot 10:00 should now be bookable again!
    appt2 = book_appointment_tx(
        db_session,
        doctor_id=doc.id,
        appointment_date=monday,
        slot_start=time(10, 0),
        patient_name="Rebook Tester",
        patient_phone="9999900011",
    )

    # 2. Within 2-hour cutoff (e.g., 09:00 for 10:00 appt) -> Pending human approval
    res_pending = request_cancellation(
        db_session,
        appt2.id,
        reason="Traffic delay",
        now_dt=datetime.combine(monday, time(9, 0)),
    )
    assert res_pending["outcome"] == "pending_approval"
    assert res_pending["appointment_status"] == "Cancellation requested"

    # Staff approves cancellation
    req = review_cancellation_request(db_session, res_pending["request_id"], "approve", staff_user_id=1, staff_remarks="Approved by front desk")
    assert req.status == "Approved"
    db_session.refresh(appt2)
    assert appt2.status == "Cancelled"

    # 3. After appointment time -> Cancellation closed
    appt3 = book_appointment_tx(
        db_session,
        doctor_id=doc.id,
        appointment_date=monday,
        slot_start=time(10, 20),
        patient_name="Late Tester",
        patient_phone="9999900012",
    )
    with pytest.raises(BookingError) as exc:
        request_cancellation(db_session, appt3.id, reason="Missed", now_dt=datetime.combine(monday, time(10, 30)))
    assert "closed" in exc.value.message.lower()


def test_flag_affected_appointments_on_leave_never_deletes(client, db_session):
    login_res = client.post("/api/auth/login", json={"email": "admin@medidesk.ai", "password": "admin123"})
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    doc = db_session.query(Doctor).filter(Doctor.name == "Dr. Priya Nair").first()
    monday = _next_weekday(0)
    appt = book_appointment_tx(
        db_session,
        doctor_id=doc.id,
        appointment_date=monday,
        slot_start=time(9, 0),
        patient_name="Flagged Patient",
        patient_phone="9999900020",
    )

    leave_res = client.post(
        f"/api/doctors/{doc.id}/leaves",
        json={"leave_date": monday.isoformat(), "reason": "Emergency surgery", "is_full_day": True},
        headers=headers,
    )
    assert leave_res.status_code == 200
    assert leave_res.json()["flagged_appointments"] >= 1

    db_session.refresh(appt)
    assert appt.needs_reschedule_attention is True
    assert appt.status == "Confirmed"  # Never silently deleted


def test_rag_and_telegram_simulator_booking(client, db_session):
    from app.models import Conversation, Patient

    # 0. Greeting & farewell stay short and don't dump RAG
    r_hi = client.post("/api/telegram/simulate", json={"telegram_id": "tg_hi_1", "first_name": "Rohan", "message": "hello"})
    assert r_hi.status_code == 200 and r_hi.json()["intent"] == "smalltalk"
    r_bye = client.post("/api/telegram/simulate", json={"telegram_id": "tg_hi_1", "first_name": "Rohan", "message": "bye"})
    assert r_bye.status_code == 200 and r_bye.json()["intent"] == "smalltalk"

    # 0b. Symptom-based doctor recommendation -> asks for preferred date -> accepts DD-MM-YYYY & typos like 'tommorow'
    r_sym = client.post("/api/telegram/simulate", json={"telegram_id": "tg_sym_1", "first_name": "Rohan", "message": "I have fever and feel weak"})
    assert r_sym.status_code == 200 and r_sym.json()["intent"] == "book"
    assert "recommend" in r_sym.json()["reply"].lower() and "date" in r_sym.json()["reply"].lower()

    r_typo = client.post("/api/telegram/simulate", json={"telegram_id": "tg_sym_1", "first_name": "Rohan", "message": "tommorow"})
    assert r_typo.status_code == 200 and ("available slots" in r_typo.json()["reply"].lower() or "no available slots" in r_typo.json()["reply"].lower())

    # 0c. Partial doctor name matching (e.g. "book ramesh") + one-by-one patient details
    r_doc = client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": "book ramesh"})
    assert r_doc.status_code == 200 and "dr. ramesh kumar" in r_doc.json()["reply"].lower() and "date" in r_doc.json()["reply"].lower()

    monday_str = _next_weekday(0).isoformat()
    assert client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": monday_str}).status_code == 200
    assert client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": "09:40"}).status_code == 200
    s1 = client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": "Harsha"})
    assert "Name: Harsha" in s1.json()["reply"] and "Age" in s1.json()["reply"]
    s2 = client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": "20"})
    assert "Age: 20" in s2.json()["reply"] and "Gender" in s2.json()["reply"]
    s3 = client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": "Male"})
    assert "Gender: Male" in s3.json()["reply"] and "City" in s3.json()["reply"]
    s4 = client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": "Kadapa"})
    assert "confirm" in s4.json()["reply"].lower() and len(s4.json()["metadata"]["buttons"]) > 0
    s5 = client.post("/api/telegram/simulate", json={"telegram_id": "tg_doc_1", "first_name": "Rohan", "message": "confirm_booking"})
    assert "Appointment Confirmed" in s5.json()["reply"] and "Kadapa" in s5.json()["reply"]

    # 1. RAG search for hospital insurance
    rag_res = client.get("/api/knowledge/search", params={"q": "cashless insurance providers"})
    assert rag_res.status_code == 200
    hits = rag_res.json()["results"]
    assert len(hits) > 0
    assert any("insurance" in h["category"].lower() or "insurance" in h["content"].lower() for h in hits)

    # 2. Telegram multi-turn booking (Doctor+Date -> Slot -> Name, Age, Gender, City)
    monday = _next_weekday(0).isoformat()
    r1 = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_test_555", "username": "testuser", "first_name": "Rohan", "message": f"Book Dr. Ramesh Kumar on {monday}"},
    )
    assert r1.status_code == 200
    assert "09:00" in r1.json()["metadata"]["slots"]
    assert len(r1.json()["metadata"]["buttons"]) > 0

    r2 = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_test_555", "username": "testuser", "first_name": "Rohan", "message": "09:00"},
    )
    assert r2.status_code == 200
    assert "Name" in r2.json()["reply"] and "Age" in r2.json()["reply"] and "Gender" in r2.json()["reply"] and "City" in r2.json()["reply"]

    r3 = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_test_555", "username": "testuser", "first_name": "Rohan", "message": "Rohan Verma, male, Bengaluru, ae is 29"},
    )
    assert r3.status_code == 200 and "confirm" in r3.json()["reply"].lower()
    r4 = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_test_555", "username": "testuser", "first_name": "Rohan", "message": "confirm_booking"},
    )
    assert r4.status_code == 200
    assert "Appointment Confirmed" in r4.json()["reply"]
    assert "MD-" in r4.json()["reply"]

    # Verify conversations are NOT stored in DB, while booking + patient details + telegram_id ARE stored
    assert db_session.query(Conversation).count() == 0
    appt = db_session.query(Appointment).filter(Appointment.telegram_id == "tg_test_555").first()
    assert appt is not None
    pat = db_session.query(Patient).filter(Patient.id == appt.patient_id).first()
    assert pat.full_name == "Rohan Verma"
    assert pat.age == 29
    assert pat.gender == "Male"
    assert pat.city == "Bengaluru"

    # 3. Strict Telegram ID isolation: another user cannot see or cancel someone else's booking
    c_other = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_other_999", "first_name": "Other", "message": "cancel my appointment"},
    )
    assert c_other.status_code == 200 and "no active appointments" in c_other.json()["reply"].lower()

    c_stolen = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_other_999", "first_name": "Other", "message": f"cancel {appt.token_number}"},
    )
    assert c_stolen.status_code == 200 and "does not belong" in c_stolen.json()["reply"].lower()

    # Owner cancels with their token
    c_own = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_test_555", "first_name": "Rohan", "message": f"cancel {appt.token_number}"},
    )
    assert c_own.status_code == 200 and "cancelled" in c_own.json()["reply"].lower()


def test_appointment_reminder_workflow(db_session):
    from app.models import AppointmentReminder
    from app.services.booking import reschedule_appointment_tx
    from app.services.reminders import IST, process_due_reminders

    doc = db_session.query(Doctor).filter(Doctor.name == "Dr. Ramesh Kumar").first()
    # Pick a Monday >= 3 days from today so both 24h and 2h windows are in the future
    target_monday = _next_weekday(0)
    if (target_monday - date.today()).days < 2:
        target_monday += timedelta(days=7)

    appt = book_appointment_tx(
        db_session,
        doctor_id=doc.id,
        appointment_date=target_monday,
        slot_start=time(10, 0),
        patient_name="Reminder Patient",
        patient_phone="9999900099",
        telegram_id="tg_rem_101",
        booking_source="telegram",
    )

    rems = db_session.query(AppointmentReminder).filter(AppointmentReminder.appointment_id == appt.id).all()
    assert {r.reminder_type for r in rems} == {"24h", "2h"}
    assert all(r.status == "pending" for r in rems)

    # 1. Simulate Telegram failure on 24h reminder -> retry_count=1, status='failed'
    appt_dt_ist = datetime.combine(target_monday, time(10, 0), tzinfo=IST)
    t_24h = appt_dt_ist - timedelta(hours=24) + timedelta(minutes=1)

    def failing_sender(_chat_id, _text):
        raise RuntimeError("Telegram network timeout")

    stats_fail = process_due_reminders(db_session, send_fn=failing_sender, current_ist=t_24h)
    assert stats_fail["failed"] == 1
    rem_24 = db_session.query(AppointmentReminder).filter(
        AppointmentReminder.appointment_id == appt.id, AppointmentReminder.reminder_type == "24h"
    ).first()
    assert rem_24.status == "failed" and rem_24.retry_count == 1

    # 2. Retry succeeds -> status='sent', and duplicate run does NOT re-send
    sent_messages = []

    def ok_sender(chat_id, text):
        sent_messages.append((chat_id, text))

    stats_ok = process_due_reminders(db_session, send_fn=ok_sender, current_ist=t_24h)
    assert stats_ok["sent"] == 1 and len(sent_messages) == 1
    stats_dup = process_due_reminders(db_session, send_fn=ok_sender, current_ist=t_24h)
    assert stats_dup["sent"] == 0 and len(sent_messages) == 1

    # 3. 2h reminder fires at T-2h
    t_2h = appt_dt_ist - timedelta(hours=2) + timedelta(minutes=1)
    stats_2h = process_due_reminders(db_session, send_fn=ok_sender, current_ist=t_2h)
    assert stats_2h["sent"] == 1 and len(sent_messages) == 2

    # 4. Rescheduling cancels old reminders and schedules fresh ones for the new slot
    next_wed = target_monday + timedelta(days=2)
    appt_new = reschedule_appointment_tx(db_session, appt.id, next_wed, time(9, 0), reason="Patient requested")
    old_rems = db_session.query(AppointmentReminder).filter(AppointmentReminder.appointment_id == appt.id).all()
    assert all(r.status in ("sent", "cancelled") for r in old_rems)
    new_rems = db_session.query(AppointmentReminder).filter(AppointmentReminder.appointment_id == appt_new.id).all()
    assert len(new_rems) == 2 and all(r.status == "pending" for r in new_rems)

    # 5. Cancelling the appointment cancels its pending reminders so none are sent
    request_cancellation(
        db_session,
        appt_new.id,
        reason="Cancelled before visit",
        now_dt=datetime.combine(date.today(), time(9, 0)),
    )
    cancelled_rems = db_session.query(AppointmentReminder).filter(AppointmentReminder.appointment_id == appt_new.id).all()
    assert all(r.status == "cancelled" for r in cancelled_rems)
    new_appt_dt_ist = datetime.combine(next_wed, time(9, 0), tzinfo=IST)
    stats_after_cancel = process_due_reminders(db_session, send_fn=ok_sender, current_ist=new_appt_dt_ist)
    assert stats_after_cancel["sent"] == 0 and len(sent_messages) == 2


def test_reschedule_preserves_telegram_id_and_rolls_back(db_session):
    from app.services.booking import reschedule_appointment_tx

    doc = db_session.query(Doctor).filter(Doctor.name == "Dr. Ramesh Kumar").first()
    monday = _next_weekday(0)
    appt = book_appointment_tx(
        db_session,
        doctor_id=doc.id,
        appointment_date=monday,
        slot_start=time(9, 0),
        patient_name="TG Rescheduler",
        patient_phone="9999900101",
        telegram_id="tg_resched_42",
        booking_source="telegram",
    )

    # Attempt invalid reschedule (doctor break time 11:00) -> old appointment must stay Confirmed
    with pytest.raises(BookingError):
        reschedule_appointment_tx(db_session, appt.id, monday, time(11, 0), reason="Bad slot")
    db_session.refresh(appt)
    assert appt.status == "Confirmed"

    # Attempt valid reschedule -> telegram_id must be preserved on new appointment
    new_appt = reschedule_appointment_tx(db_session, appt.id, monday, time(9, 40), reason="Moved later")
    db_session.refresh(appt)
    assert appt.status == "Rescheduled"
    assert new_appt.telegram_id == "tg_resched_42"
    assert new_appt.status == "Confirmed"


def test_validate_slot_enforces_hospital_policies(db_session):
    from app.models import HospitalPolicy

    doc = db_session.query(Doctor).filter(Doctor.name == "Dr. Ramesh Kumar").first()
    policy = db_session.query(HospitalPolicy).first()
    policy.allow_same_day_booking = False
    policy.max_advance_booking_days = 7
    db_session.commit()

    monday = _next_weekday(0)
    now_morning = datetime.combine(monday, time(8, 0))
    ok_same_day, _, err_same_day = validate_slot_for_booking(db_session, doc, monday, time(9, 0), now_dt=now_morning)
    assert not ok_same_day and "same-day" in err_same_day.lower()

    far_day = monday + timedelta(days=14)
    while far_day.weekday() == 6 or (far_day.month == 12 and far_day.day == 25):
        far_day += timedelta(days=1)
    ok_far, _, err_far = validate_slot_for_booking(db_session, doc, far_day, time(9, 0), now_dt=now_morning)
    assert not ok_far and "advance" in err_far.lower()


def test_supervisor_and_router_regressions(client, db_session):
    # 1. "I am not well" should recommend a doctor, NOT say "other available doctors"
    r_unwell = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_1", "first_name": "Harsha", "message": "I am not well, fever"},
    )
    assert r_unwell.status_code == 200
    assert "other available doctors" not in r_unwell.json()["reply"].lower()
    assert "recommend" in r_unwell.json()["reply"].lower()

    # 2. Invalid break-time slot in single message rejected BEFORE asking patient details
    monday_str = _next_weekday(0).isoformat()
    r_break = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_2", "first_name": "Harsha", "message": f"Book Dr. Ramesh Kumar on {monday_str} at 11:00"},
    )
    assert r_break.status_code == 200
    assert "break" in r_break.json()["reply"].lower()
    assert r_break.json()["metadata"]["step"] == "select_slot"

    # 3. Greeting during patient detail collection does NOT overwrite patient_name
    assert client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_3", "first_name": "Harsha", "message": f"Book Dr. Ramesh Kumar on {monday_str}"},
    ).status_code == 200
    assert client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_3", "first_name": "Harsha", "message": "09:40"},
    ).status_code == 200
    r_hello = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_3", "first_name": "Harsha", "message": "hello"},
    )
    assert r_hello.json()["intent"] == "smalltalk"

    # 4. Changing slot during detail collection updates slot instead of saving as Name
    r_change = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_3", "first_name": "Harsha", "message": "change slot to 10:20"},
    )
    assert r_change.status_code == 200
    assert "Name: change slot" not in r_change.json()["reply"]
    assert "10:20" in r_change.json()["reply"]

    # 5. Holiday question routes to holidays topic, NOT timings
    r_hol = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_4", "first_name": "Harsha", "message": "Are you open on Christmas?"},
    )
    assert r_hol.status_code == 200
    assert r_hol.json()["metadata"].get("topic") == "holidays"

    # 6. Numeric choice selects doctor from list
    r_list = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_5", "first_name": "Harsha", "message": "Book an appointment"},
    )
    assert r_list.json()["metadata"]["step"] == "select_doctor"
    r_pick = client.post(
        "/api/telegram/simulate",
        json={"telegram_id": "tg_reg_5", "first_name": "Harsha", "message": "2"},
    )
    assert r_pick.json()["metadata"]["step"] == "select_date"

    # 7. Duplicate full-day leave rejected with 409 & bad image upload rejected with 400
    doc = db_session.query(Doctor).filter(Doctor.name == "Dr. Arvind Mehta").first()
    tuesday = _next_weekday(1).isoformat()
    lv1 = client.post(f"/api/doctors/{doc.id}/leaves", json={"leave_date": tuesday, "reason": "Leave 1", "is_full_day": True})
    assert lv1.status_code == 200
    lv2 = client.post(f"/api/doctors/{doc.id}/leaves", json={"leave_date": tuesday, "reason": "Leave 2", "is_full_day": True})
    assert lv2.status_code == 409

    bad_img = client.post(
        f"/api/doctors/{doc.id}/photo",
        files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")},
    )
    assert bad_img.status_code == 400


def test_management_login_and_strict_verify(client):
    # Unauthenticated strict verify must return 401 even when REQUIRE_ADMIN_AUTH=False
    assert client.get("/api/auth/verify").status_code == 401
    assert client.get("/api/auth/verify", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401

    # Wrong password rejected
    bad = client.post("/api/auth/login", json={"identifier": "9866963013", "password": "wrong"})
    assert bad.status_code == 401

    # Valid Management ID + Password succeeds and passes strict verify
    ok = client.post("/api/auth/login", json={"identifier": "9866963013", "password": "9866"})
    assert ok.status_code == 200
    token = ok.json()["access_token"]
    assert ok.json()["user"]["role"] == "admin"

    ver = client.get("/api/auth/verify", headers={"Authorization": f"Bearer {token}"})
    assert ver.status_code == 200
    assert ver.json()["role"] == "admin"

    # Public hospital endpoint exposes Telegram URL
    hosp = client.get("/api/hospital")
    assert hosp.status_code == 200
    assert hosp.json()["telegram_url"].startswith("https://t.me/")

    # Logo upload persists as base64 data URL (survives ephemeral filesystems)
    tiny_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    up_ok = client.post("/api/hospital/logo", files={"file": ("logo.png", tiny_png, "image/png")})
    assert up_ok.status_code == 200
    assert up_ok.json()["logo_url"].startswith("data:image/png;base64,")
    assert client.get("/api/hospital").json()["logo_url"].startswith("data:image/png;base64,")

    up_bad = client.post("/api/hospital/logo", files={"file": ("logo.svg", b"<svg/>", "image/svg+xml")})
    assert up_bad.status_code == 400

    # Public knowledge endpoint returns approved manual policies/FAQs and excludes system_sync & drafts
    pub_kb = client.get("/api/knowledge/public")
    assert pub_kb.status_code == 200
    pub_docs = pub_kb.json()
    assert len(pub_docs) > 0
    assert all(d["title"] != "Active Doctors & Consultation Fees Directory" for d in pub_docs)

    draft_res = client.post(
        "/api/knowledge",
        json={"title": "Internal Draft Note", "category": "Policy", "content_text": "Hidden", "status": "draft"},
    )
    assert draft_res.status_code == 200
    pub_after = client.get("/api/knowledge/public").json()
    assert all(d["title"] != "Internal Draft Note" for d in pub_after)
