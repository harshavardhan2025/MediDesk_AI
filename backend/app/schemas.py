from datetime import date, datetime, time
from typing import Any, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: Optional[str] = None
    identifier: Optional[str] = None
    password: str


class OTPVerifyRequest(BaseModel):
    email: str
    otp_code: str


class StaffCreate(BaseModel):
    email: str
    full_name: str
    role: str = "receptionist"
    password: str


class StaffUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


class HospitalUpdate(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    website: Optional[str] = None
    facilities: Optional[list[str]] = None
    timings: Optional[dict[str, str]] = None
    emergency_contact: Optional[str] = None
    holidays: Optional[list[dict[str, str]]] = None
    policies_summary: Optional[str] = None


class PolicyUpdate(BaseModel):
    auto_cancel_cutoff_hours: Optional[float] = None
    allow_same_day_booking: Optional[bool] = None
    max_advance_booking_days: Optional[int] = None
    require_verified_completion: Optional[bool] = None
    allow_telegram_booking: Optional[bool] = None
    extra_rules: Optional[dict[str, Any]] = None


class DepartmentCreate(BaseModel):
    name: str
    description: str = ""
    floor_location: Optional[str] = None
    is_active: bool = True


class DepartmentUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    floor_location: Optional[str] = None
    is_active: Optional[bool] = None


class DoctorScheduleItem(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    morning_start: Optional[time] = None
    morning_end: Optional[time] = None
    evening_start: Optional[time] = None
    evening_end: Optional[time] = None
    break_start: Optional[time] = None
    break_end: Optional[time] = None
    is_closed: bool = False


class DoctorCreate(BaseModel):
    department_id: Optional[int] = None
    name: str
    photo_url: Optional[str] = None
    qualification: str = ""
    specialization: str = ""
    experience_years: int = 0
    consultation_fee: float = 500.0
    follow_up_fee: float = 250.0
    appointment_duration_mins: int = 15
    max_patients_per_day: int = 25
    bio: str = ""
    is_active: bool = True
    schedules: Optional[list[DoctorScheduleItem]] = None


class DoctorUpdate(BaseModel):
    department_id: Optional[int] = None
    name: Optional[str] = None
    photo_url: Optional[str] = None
    qualification: Optional[str] = None
    specialization: Optional[str] = None
    experience_years: Optional[int] = None
    consultation_fee: Optional[float] = None
    follow_up_fee: Optional[float] = None
    appointment_duration_mins: Optional[int] = None
    max_patients_per_day: Optional[int] = None
    bio: Optional[str] = None
    is_active: Optional[bool] = None


class DoctorLeaveCreate(BaseModel):
    leave_date: date
    reason: str = "On Leave"
    is_full_day: bool = True
    start_time: Optional[time] = None
    end_time: Optional[time] = None


class ScheduleOverrideCreate(BaseModel):
    override_date: date
    morning_start: Optional[time] = None
    morning_end: Optional[time] = None
    evening_start: Optional[time] = None
    evening_end: Optional[time] = None
    break_start: Optional[time] = None
    break_end: Optional[time] = None
    is_closed: bool = False
    is_extra_availability: bool = False
    reason: str = ""


class PatientCreate(BaseModel):
    full_name: str
    phone: str
    email: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None
    city: Optional[str] = None
    date_of_birth: Optional[date] = None
    address: Optional[str] = None
    medical_notes: Optional[str] = None


class AppointmentCreate(BaseModel):
    patient_id: Optional[int] = None
    patient_name: Optional[str] = None
    patient_phone: Optional[str] = None
    patient_age: Optional[int] = None
    patient_gender: Optional[str] = None
    patient_city: Optional[str] = None
    doctor_id: int
    appointment_date: date
    slot_start: time
    visit_type: str = "consultation"
    booking_source: str = "manual"
    notes: Optional[str] = None


class AppointmentStatusUpdate(BaseModel):
    status: str
    reason: Optional[str] = None


class AppointmentRescheduleRequest(BaseModel):
    new_date: date
    new_slot_start: time
    new_doctor_id: Optional[int] = None
    reason: Optional[str] = None


class CancellationRequestCreate(BaseModel):
    reason: str = "Patient requested cancellation"
    requested_by: str = "patient_telegram"


class CancellationReview(BaseModel):
    action: str  # approve | reject
    staff_remarks: Optional[str] = None


class DirectCancelRequest(BaseModel):
    reason: str


class PaymentCreate(BaseModel):
    appointment_id: int
    amount: float = Field(gt=0)
    payment_method: str = "Cash"
    status: str = "Paid"
    transaction_ref: Optional[str] = None


class KnowledgeDocCreate(BaseModel):
    title: str
    category: str = "General"
    content_text: str
    status: str = "approved"


class TelegramSimulatorRequest(BaseModel):
    telegram_id: str = "sim_user_1001"
    username: str = "rahul_sharma"
    first_name: str = "Rahul"
    message: str
