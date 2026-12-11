from datetime import date, datetime, time, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Hospital(Base):
    __tablename__ = "hospitals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    logo_url = Column(String(500), nullable=True)
    address = Column(Text, nullable=False, default="")
    contact_phone = Column(String(50), nullable=False, default="")
    contact_email = Column(String(150), nullable=False, default="")
    website = Column(String(250), nullable=True)
    facilities = Column(JSON, nullable=False, default=list)
    timings = Column(JSON, nullable=False, default=dict)  # e.g. {"mon": "08:00-20:00", ..., "sun": "Closed"}
    emergency_contact = Column(String(100), nullable=False, default="")
    holidays = Column(JSON, nullable=False, default=list)  # list of {"date": "YYYY-MM-DD", "name": "..."}
    policies_summary = Column(Text, nullable=False, default="")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    departments = relationship("Department", back_populates="hospital", cascade="all, delete-orphan")
    doctors = relationship("Doctor", back_populates="hospital", cascade="all, delete-orphan")
    policy_config = relationship("HospitalPolicy", back_populates="hospital", uselist=False, cascade="all, delete-orphan")


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=False, default="")
    floor_location = Column(String(100), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    hospital = relationship("Hospital", back_populates="departments")
    doctors = relationship("Doctor", back_populates="department")

    __table_args__ = (UniqueConstraint("hospital_id", "name", name="uq_department_hospital_name"),)


class Doctor(Base):
    __tablename__ = "doctors"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(180), nullable=False, index=True)
    photo_url = Column(String(500), nullable=True)
    qualification = Column(String(200), nullable=False, default="")
    specialization = Column(String(180), nullable=False, default="")
    experience_years = Column(Integer, nullable=False, default=0)
    consultation_fee = Column(Float, nullable=False, default=500.0)
    follow_up_fee = Column(Float, nullable=False, default=250.0)
    appointment_duration_mins = Column(Integer, nullable=False, default=15)
    max_patients_per_day = Column(Integer, nullable=False, default=25)
    bio = Column(Text, nullable=False, default="")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    hospital = relationship("Hospital", back_populates="doctors")
    department = relationship("Department", back_populates="doctors")
    schedules = relationship("DoctorSchedule", back_populates="doctor", cascade="all, delete-orphan")
    leaves = relationship("DoctorLeave", back_populates="doctor", cascade="all, delete-orphan")
    overrides = relationship("ScheduleOverride", back_populates="doctor", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="doctor")


class DoctorSchedule(Base):
    __tablename__ = "doctor_schedules"

    id = Column(Integer, primary_key=True, index=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False)
    day_of_week = Column(Integer, nullable=False)  # 0=Monday .. 6=Sunday
    morning_start = Column(Time, nullable=True)
    morning_end = Column(Time, nullable=True)
    evening_start = Column(Time, nullable=True)
    evening_end = Column(Time, nullable=True)
    break_start = Column(Time, nullable=True)
    break_end = Column(Time, nullable=True)
    is_closed = Column(Boolean, nullable=False, default=False)

    doctor = relationship("Doctor", back_populates="schedules")

    __table_args__ = (UniqueConstraint("doctor_id", "day_of_week", name="uq_doctor_day_of_week"),)


class DoctorLeave(Base):
    __tablename__ = "doctor_leaves"

    id = Column(Integer, primary_key=True, index=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False)
    leave_date = Column(Date, nullable=False, index=True)
    reason = Column(String(300), nullable=False, default="On Leave")
    is_full_day = Column(Boolean, nullable=False, default=True)
    start_time = Column(Time, nullable=True)
    end_time = Column(Time, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    doctor = relationship("Doctor", back_populates="leaves")


class ScheduleOverride(Base):
    __tablename__ = "schedule_overrides"

    id = Column(Integer, primary_key=True, index=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False)
    override_date = Column(Date, nullable=False, index=True)
    morning_start = Column(Time, nullable=True)
    morning_end = Column(Time, nullable=True)
    evening_start = Column(Time, nullable=True)
    evening_end = Column(Time, nullable=True)
    break_start = Column(Time, nullable=True)
    break_end = Column(Time, nullable=True)
    is_closed = Column(Boolean, nullable=False, default=False)
    is_extra_availability = Column(Boolean, nullable=False, default=False)
    reason = Column(String(300), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)

    doctor = relationship("Doctor", back_populates="overrides")

    __table_args__ = (UniqueConstraint("doctor_id", "override_date", name="uq_doctor_override_date"),)


class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(180), nullable=False, index=True)
    phone_encrypted = Column(Text, nullable=False)
    phone_last4 = Column(String(8), nullable=False, default="")
    email = Column(String(180), nullable=True)
    age = Column(Integer, nullable=True)
    gender = Column(String(30), nullable=True)
    city = Column(String(120), nullable=True)
    date_of_birth = Column(Date, nullable=True)
    address_encrypted = Column(Text, nullable=True)
    medical_notes_encrypted = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    telegram_account = relationship("TelegramUser", back_populates="patient", uselist=False)
    appointments = relationship("Appointment", back_populates="patient")


class TelegramUser(Base):
    __tablename__ = "telegram_users"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="SET NULL"), nullable=True)
    telegram_id = Column(String(64), nullable=False, unique=True, index=True)
    chat_id = Column(String(64), nullable=False)
    username = Column(String(120), nullable=True)
    first_name = Column(String(120), nullable=True)
    last_name = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    patient = relationship("Patient", back_populates="telegram_account")


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    token_number = Column(String(40), nullable=False, unique=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    appointment_date = Column(Date, nullable=False, index=True)
    slot_start = Column(Time, nullable=False)
    slot_end = Column(Time, nullable=False)
    # Statuses: Pending, Confirmed, Cancellation requested, Cancelled, Completed, No-show, Rescheduled
    status = Column(String(40), nullable=False, default="Confirmed", index=True)
    booking_source = Column(String(30), nullable=False, default="manual")  # telegram | manual
    telegram_id = Column(String(64), nullable=True, index=True)
    visit_type = Column(String(30), nullable=False, default="consultation")  # consultation | follow_up
    fee_amount = Column(Float, nullable=False, default=0.0)
    notes = Column(Text, nullable=True)
    needs_reschedule_attention = Column(Boolean, nullable=False, default=False)
    reschedule_reason = Column(String(300), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    patient = relationship("Patient", back_populates="appointments")
    doctor = relationship("Doctor", back_populates="appointments")
    department = relationship("Department")
    status_history = relationship("AppointmentStatusHistory", back_populates="appointment", cascade="all, delete-orphan")
    cancellation_requests = relationship("CancellationRequest", back_populates="appointment", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="appointment", cascade="all, delete-orphan")
    reminders = relationship("AppointmentReminder", back_populates="appointment", cascade="all, delete-orphan")

    __table_args__ = (
        Index(
            "uq_active_doctor_slot",
            "doctor_id",
            "appointment_date",
            "slot_start",
            unique=True,
            sqlite_where=text("status NOT IN ('Cancelled', 'Rescheduled')"),
            postgresql_where=text("status NOT IN ('Cancelled', 'Rescheduled')"),
        ),
    )


class AppointmentReminder(Base):
    __tablename__ = "appointment_reminders"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False, index=True)
    reminder_type = Column(String(10), nullable=False)  # "24h" | "2h"
    scheduled_for = Column(DateTime(timezone=True), nullable=False, index=True)
    status = Column(String(30), nullable=False, default="pending", index=True)  # pending | sent | failed | skipped | cancelled
    retry_count = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    appointment = relationship("Appointment", back_populates="reminders")

    __table_args__ = (UniqueConstraint("appointment_id", "reminder_type", name="uq_appointment_reminder_type"),)


class AppointmentStatusHistory(Base):
    __tablename__ = "appointment_status_history"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False)
    old_status = Column(String(40), nullable=True)
    new_status = Column(String(40), nullable=False)
    changed_by_staff_id = Column(Integer, ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    appointment = relationship("Appointment", back_populates="status_history")


class CancellationRequest(Base):
    __tablename__ = "cancellation_requests"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False)
    requested_by = Column(String(50), nullable=False, default="patient_telegram")
    reason = Column(Text, nullable=False, default="")
    status = Column(String(30), nullable=False, default="Pending")  # Pending | Approved | Rejected | Auto-Approved
    requested_at = Column(DateTime(timezone=True), default=utcnow)
    reviewed_by_staff_id = Column(Integer, ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    staff_remarks = Column(Text, nullable=True)

    appointment = relationship("Appointment", back_populates="cancellation_requests")


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False)
    amount = Column(Float, nullable=False)
    payment_method = Column(String(40), nullable=False, default="Cash")  # Cash | UPI | Card | Online
    status = Column(String(30), nullable=False, default="Paid")  # Paid | Refunded | Pending
    transaction_ref = Column(String(120), nullable=True)
    collected_by_staff_id = Column(Integer, ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    paid_at = Column(DateTime(timezone=True), default=utcnow)

    appointment = relationship("Appointment", back_populates="payments")


class HospitalPolicy(Base):
    __tablename__ = "hospital_policies"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, unique=True)
    auto_cancel_cutoff_hours = Column(Float, nullable=False, default=2.0)
    allow_same_day_booking = Column(Boolean, nullable=False, default=True)
    max_advance_booking_days = Column(Integer, nullable=False, default=30)
    require_verified_completion = Column(Boolean, nullable=False, default=True)
    allow_telegram_booking = Column(Boolean, nullable=False, default=True)
    extra_rules = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    hospital = relationship("Hospital", back_populates="policy_config")


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    telegram_id = Column(String(64), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="SET NULL"), nullable=True)
    role = Column(String(20), nullable=False)  # user | assistant | system
    message = Column(Text, nullable=False)
    intent = Column(String(60), nullable=True)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(250), nullable=False)
    category = Column(String(80), nullable=False, default="General")  # Policy | FAQ | Insurance | Visiting Hours | Fees | Facility
    source_type = Column(String(30), nullable=False, default="manual")  # manual | pdf | text
    file_path = Column(String(500), nullable=True)
    content_text = Column(Text, nullable=False, default="")
    status = Column(String(30), nullable=False, default="approved")  # draft | approved | archived
    chunk_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    chunks = relationship("KnowledgeChunk", back_populates="document", cascade="all, delete-orphan")


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(JSON, nullable=False, default=list)  # Portable vector storage; pgvector index optional in Postgres
    created_at = Column(DateTime(timezone=True), default=utcnow)

    document = relationship("KnowledgeDocument", back_populates="chunks")


class StaffUser(Base):
    __tablename__ = "staff_users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(180), nullable=False, unique=True, index=True)
    full_name = Column(String(150), nullable=False)
    role = Column(String(40), nullable=False, default="admin")  # admin | receptionist | doctor | analyst
    hashed_password = Column(String(300), nullable=False)
    otp_code = Column(String(12), nullable=True)
    otp_expires_at = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    staff_user_id = Column(Integer, ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    action = Column(String(120), nullable=False, index=True)
    entity_type = Column(String(80), nullable=False)
    entity_id = Column(String(80), nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)
