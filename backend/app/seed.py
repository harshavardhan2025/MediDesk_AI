from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    AppointmentStatusHistory,
    CancellationRequest,
    Department,
    Doctor,
    DoctorSchedule,
    Hospital,
    HospitalPolicy,
    KnowledgeDocument,
    Patient,
    Payment,
    StaffUser,
)
from app.security import encrypt_text, hash_password
from app.services.rag import index_knowledge_document, sync_doctors_to_rag


def seed_database(db: Session) -> None:
    if db.query(Hospital).first():
        return

    admin = StaffUser(
        email="admin@medidesk.ai",
        full_name="Dr. Ananya Rao (Admin)",
        role="admin",
        hashed_password=hash_password("admin123"),
        is_active=True,
    )
    receptionist = StaffUser(
        email="reception@medidesk.ai",
        full_name="Kiran Verma (Reception)",
        role="receptionist",
        hashed_password=hash_password("staff123"),
        is_active=True,
    )
    db.add_all([admin, receptionist])
    db.flush()

    hospital = Hospital(
        name="MediDesk General Hospital",
        logo_url=None,
        address="42 Health Avenue, Indiranagar, Bengaluru 560038",
        contact_phone="+91-80-4567-8900",
        contact_email="care@medidesk.ai",
        website="https://medidesk.ai",
        facilities=[
            "24x7 Emergency & Trauma Care",
            "ICU & Cardiac Care Unit",
            "Digital X-Ray & MRI Diagnostics",
            "In-House Pharmacy",
            "Pathology & Blood Bank",
            "Cashless Insurance Desk",
        ],
        timings={
            "mon": "08:00-21:00",
            "tue": "08:00-21:00",
            "wed": "08:00-21:00",
            "thu": "08:00-21:00",
            "fri": "08:00-21:00",
            "sat": "08:00-19:00",
            "sun": "Closed",
        },
        emergency_contact="108 / +91-80-4567-8999",
        holidays=[{"date": f"{datetime.now(ZoneInfo('Asia/Kolkata')).date().year}-12-25", "name": "Christmas Day"}],
        policies_summary=(
            "OPD consultations require prior slot booking. Automatic cancellation is allowed up to 2 hours "
            "before the appointment; requests within 2 hours require staff approval."
        ),
    )
    db.add(hospital)
    db.flush()

    policy = HospitalPolicy(
        hospital_id=hospital.id,
        auto_cancel_cutoff_hours=2.0,
        allow_same_day_booking=True,
        max_advance_booking_days=30,
        require_verified_completion=True,
        allow_telegram_booking=True,
    )
    db.add(policy)

    dept_general = Department(hospital_id=hospital.id, name="General Medicine", description="Primary care, fever, weakness & general consultations", floor_location="Ground Floor, Wing A")
    dept_cardio = Department(hospital_id=hospital.id, name="Cardiology", description="Heart and vascular care", floor_location="2nd Floor, Wing A")
    dept_ortho = Department(hospital_id=hospital.id, name="Orthopedics", description="Bone, joint, and spine care", floor_location="1st Floor, Wing B")
    dept_pedia = Department(hospital_id=hospital.id, name="Pediatrics", description="Child and neonatal care", floor_location="3rd Floor, Wing A")
    dept_derma = Department(hospital_id=hospital.id, name="Dermatology", description="Skin, hair, and allergy clinic", floor_location="1st Floor, Wing A")
    db.add_all([dept_general, dept_cardio, dept_ortho, dept_pedia, dept_derma])
    db.flush()

    dr_sanjay = Doctor(
        hospital_id=hospital.id,
        department_id=dept_general.id,
        name="Dr. Sanjay Kulkarni",
        qualification="MBBS, MD (General Medicine)",
        specialization="General Physician",
        experience_years=12,
        consultation_fee=400.0,
        follow_up_fee=200.0,
        appointment_duration_mins=15,
        max_patients_per_day=30,
        bio="Senior General Physician for fever, infections, weakness, and primary care.",
    )

    dr_ramesh = Doctor(
        hospital_id=hospital.id,
        department_id=dept_cardio.id,
        name="Dr. Ramesh Kumar",
        qualification="MD, DM (Cardiology)",
        specialization="Cardiologist",
        experience_years=15,
        consultation_fee=600.0,
        follow_up_fee=300.0,
        appointment_duration_mins=20,
        max_patients_per_day=24,
        bio="Senior Interventional Cardiologist with 15 years of clinical experience.",
    )
    dr_priya = Doctor(
        hospital_id=hospital.id,
        department_id=dept_ortho.id,
        name="Dr. Priya Nair",
        qualification="MS (Orthopedics)",
        specialization="Orthopedic Surgeon",
        experience_years=11,
        consultation_fee=550.0,
        follow_up_fee=250.0,
        appointment_duration_mins=15,
        max_patients_per_day=28,
        bio="Specialist in sports injuries and joint replacement.",
    )
    dr_arvind = Doctor(
        hospital_id=hospital.id,
        department_id=dept_pedia.id,
        name="Dr. Arvind Mehta",
        qualification="MD (Pediatrics)",
        specialization="Pediatrician",
        experience_years=9,
        consultation_fee=450.0,
        follow_up_fee=200.0,
        appointment_duration_mins=15,
        max_patients_per_day=30,
        bio="Dedicated to child wellness, immunization, and pediatric care.",
    )
    dr_sneha = Doctor(
        hospital_id=hospital.id,
        department_id=dept_derma.id,
        name="Dr. Sneha Iyer",
        qualification="MD (Dermatology)",
        specialization="Dermatologist",
        experience_years=8,
        consultation_fee=500.0,
        follow_up_fee=250.0,
        appointment_duration_mins=15,
        max_patients_per_day=25,
        bio="Clinical & cosmetic dermatology specialist.",
    )
    db.add_all([dr_sanjay, dr_ramesh, dr_priya, dr_arvind, dr_sneha])
    db.flush()

    # Dynamic schedules for Mon-Sat, closed Sun
    for doc in [dr_sanjay, dr_ramesh, dr_priya, dr_arvind, dr_sneha]:
        for dow in range(7):
            if dow == 6:  # Sunday closed
                db.add(DoctorSchedule(doctor_id=doc.id, day_of_week=dow, is_closed=True))
            elif dow in (1, 4):  # Tue, Fri morning only
                db.add(
                    DoctorSchedule(
                        doctor_id=doc.id,
                        day_of_week=dow,
                        morning_start=time(10, 0),
                        morning_end=time(14, 0),
                        break_start=time(12, 0),
                        break_end=time(12, 30),
                        is_closed=False,
                    )
                )
            else:
                db.add(
                    DoctorSchedule(
                        doctor_id=doc.id,
                        day_of_week=dow,
                        morning_start=time(9, 0),
                        morning_end=time(13, 0),
                        evening_start=time(17, 0),
                        evening_end=time(20, 0),
                        break_start=time(11, 0),
                        break_end=time(11, 20),
                        is_closed=False,
                    )
                )

    p1 = Patient(full_name="Aarav Sharma", phone_encrypted=encrypt_text("+91-9845011223"), phone_last4="1223", gender="Male")
    p2 = Patient(full_name="Meera Krishnan", phone_encrypted=encrypt_text("+91-9845044556"), phone_last4="4556", gender="Female")
    p3 = Patient(full_name="Vikram Desai", phone_encrypted=encrypt_text("+91-9845077889"), phone_last4="7889", gender="Male")
    db.add_all([p1, p2, p3])
    db.flush()

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    yesterday = today - timedelta(days=1)
    tomorrow = today + timedelta(days=1)
    # Ensure tomorrow isn't Sunday for sample appointments
    if tomorrow.weekday() == 6:
        tomorrow = tomorrow + timedelta(days=1)

    a1 = Appointment(
        token_number=f"MD-{yesterday.strftime('%Y%m%d')}-1001",
        hospital_id=hospital.id,
        patient_id=p1.id,
        doctor_id=dr_ramesh.id,
        department_id=dept_cardio.id,
        appointment_date=yesterday,
        slot_start=time(9, 0),
        slot_end=time(9, 20),
        status="Completed",
        booking_source="telegram",
        visit_type="consultation",
        fee_amount=600.0,
    )
    a2 = Appointment(
        token_number=f"MD-{yesterday.strftime('%Y%m%d')}-1002",
        hospital_id=hospital.id,
        patient_id=p2.id,
        doctor_id=dr_priya.id,
        department_id=dept_ortho.id,
        appointment_date=yesterday,
        slot_start=time(10, 0),
        slot_end=time(10, 15),
        status="No-show",
        booking_source="manual",
        visit_type="consultation",
        fee_amount=550.0,
    )
    a3 = Appointment(
        token_number=f"MD-{tomorrow.strftime('%Y%m%d')}-2001",
        hospital_id=hospital.id,
        patient_id=p3.id,
        doctor_id=dr_ramesh.id,
        department_id=dept_cardio.id,
        appointment_date=tomorrow,
        slot_start=time(9, 20),
        slot_end=time(9, 40),
        status="Cancellation requested",
        booking_source="telegram",
        visit_type="consultation",
        fee_amount=600.0,
    )
    a4 = Appointment(
        token_number=f"MD-{tomorrow.strftime('%Y%m%d')}-2002",
        hospital_id=hospital.id,
        patient_id=p1.id,
        doctor_id=dr_arvind.id,
        department_id=dept_pedia.id,
        appointment_date=tomorrow,
        slot_start=time(10, 0),
        slot_end=time(10, 15),
        status="Confirmed",
        booking_source="telegram",
        visit_type="follow_up",
        fee_amount=200.0,
    )
    db.add_all([a1, a2, a3, a4])
    db.flush()

    db.add(AppointmentStatusHistory(appointment_id=a1.id, old_status="Confirmed", new_status="Completed", changed_by_staff_id=admin.id, reason="Verified visit"))
    db.add(Payment(appointment_id=a1.id, amount=600.0, payment_method="UPI", status="Paid", transaction_ref="UPI-998123", collected_by_staff_id=receptionist.id))
    db.add(CancellationRequest(appointment_id=a3.id, requested_by="patient_telegram", reason="Unable to travel tomorrow morning", status="Pending"))

    docs = [
        KnowledgeDocument(
            hospital_id=hospital.id,
            title="Hospital Visiting Hours & OPD Timings",
            category="Visiting Hours",
            source_type="manual",
            content_text=(
                "MediDesk General Hospital OPD is open Monday to Friday from 8:00 AM to 9:00 PM, "
                "and Saturday from 8:00 AM to 7:00 PM. Sunday is closed for regular OPD, while 24x7 Emergency & Trauma Care remains open all days. "
                "Inpatient visiting hours are 4:00 PM to 7:00 PM daily."
            ),
            status="approved",
        ),
        KnowledgeDocument(
            hospital_id=hospital.id,
            title="Appointment Cancellation & Rescheduling Policy",
            category="Policy",
            source_type="manual",
            content_text=(
                "Patients can cancel appointments automatically via Telegram up to 2 hours before the scheduled slot. "
                "Cancellations requested within 2 hours of the appointment require hospital staff approval in the admin portal. "
                "Cancellations are closed once the appointment time has passed."
            ),
            status="approved",
        ),
        KnowledgeDocument(
            hospital_id=hospital.id,
            title="Cashless Insurance & Billing Information",
            category="Insurance",
            source_type="manual",
            content_text=(
                "MediDesk General Hospital accepts major cashless health insurance providers including Star Health, HDFC Ergo, ICICI Lombard, and MediAssist. "
                "Please bring your policy card and government photo ID to the Cashless Insurance Desk on the Ground Floor."
            ),
            status="approved",
        ),
        KnowledgeDocument(
            hospital_id=hospital.id,
            title="Diagnostics, Pharmacy & Emergency Facilities",
            category="Facility",
            source_type="manual",
            content_text=(
                "Facilities include 24x7 Emergency & Trauma Care, ICU & Cardiac Care Unit, Digital X-Ray, MRI, Pathology Lab, "
                "Blood Bank, and an In-House Pharmacy open until 11:00 PM. Emergency helpline: 108 or +91-80-4567-8999."
            ),
            status="approved",
        ),
    ]
    db.add_all(docs)
    db.commit()

    for doc in docs:
        index_knowledge_document(db, doc)
    sync_doctors_to_rag(db, hospital.id)
