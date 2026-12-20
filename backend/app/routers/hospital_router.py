import base64
import shutil
from pathlib import Path
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Department, Hospital, HospitalPolicy, StaffUser
from app.schemas import DepartmentCreate, DepartmentUpdate, HospitalUpdate, PolicyUpdate
from app.security import get_current_staff, record_audit_log, require_roles
from app.ws import ws_manager

ALLOWED_IMAGE_EXTS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
MAX_IMAGE_BYTES = 2 * 1024 * 1024

router = APIRouter(prefix="/api/hospital", tags=["Hospital & Departments"])


@router.get("")
def get_hospital_info(db: Session = Depends(get_db)):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not configured")
    policy = db.query(HospitalPolicy).filter(HospitalPolicy.hospital_id == hospital.id).first()
    settings = get_settings()
    bot_handle = (settings.TELEGRAM_BOT_USERNAME or "MediDesk_bot").lstrip("@")
    return {
        "id": hospital.id,
        "name": hospital.name,
        "logo_url": hospital.logo_url,
        "address": hospital.address,
        "contact_phone": hospital.contact_phone,
        "contact_email": hospital.contact_email,
        "website": hospital.website,
        "telegram_bot_username": bot_handle,
        "telegram_url": f"https://t.me/{bot_handle}",
        "facilities": hospital.facilities or [],
        "timings": hospital.timings or {},
        "emergency_contact": hospital.emergency_contact,
        "holidays": hospital.holidays or [],
        "policies_summary": hospital.policies_summary,
        "policy_config": {
            "auto_cancel_cutoff_hours": policy.auto_cancel_cutoff_hours if policy else 2.0,
            "allow_same_day_booking": policy.allow_same_day_booking if policy else True,
            "max_advance_booking_days": policy.max_advance_booking_days if policy else 30,
            "require_verified_completion": policy.require_verified_completion if policy else True,
            "allow_telegram_booking": policy.allow_telegram_booking if policy else True,
            "extra_rules": policy.extra_rules if policy else {},
        },
    }


@router.put("")
def update_hospital_info(
    payload: HospitalUpdate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(hospital, k, v)
    record_audit_log(db, "hospital_updated", "hospital", str(hospital.id), staff.id, updates)
    db.commit()
    ws_manager.broadcast_sync("hospital_updated", {"id": hospital.id})
    return get_hospital_info(db)


@router.post("/logo")
def upload_hospital_logo(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    ext = Path(file.filename or "logo.png").suffix.lower() or ".png"
    mime = ALLOWED_IMAGE_EXTS.get(ext)
    if not mime:
        raise HTTPException(status_code=400, detail="Unsupported image format. Use PNG, JPG, JPEG, WEBP, or GIF.")
    raw = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Image too large. Maximum allowed size is 2 MB.")
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    # Persist as data URL in DB so it survives ephemeral hosting restarts/redeploys
    encoded = base64.b64encode(raw).decode("ascii")
    hospital.logo_url = f"data:{mime};base64,{encoded}"
    record_audit_log(db, "hospital_logo_updated", "hospital", str(hospital.id), staff.id)
    db.commit()
    ws_manager.broadcast_sync("hospital_updated", {"id": hospital.id})
    return {"logo_url": hospital.logo_url}


@router.put("/policies")
def update_hospital_policies(
    payload: PolicyUpdate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    policy = db.query(HospitalPolicy).filter(HospitalPolicy.hospital_id == hospital.id).first()
    if not policy:
        policy = HospitalPolicy(hospital_id=hospital.id)
        db.add(policy)
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(policy, k, v)
    record_audit_log(db, "hospital_policy_updated", "hospital_policy", str(hospital.id), staff.id, updates)
    db.commit()
    ws_manager.broadcast_sync("hospital_updated", {"id": hospital.id})
    return get_hospital_info(db)["policy_config"]


@router.get("/departments")
def list_departments(db: Session = Depends(get_db)):
    depts = db.query(Department).order_by(Department.name.asc()).all()
    return [
        {
            "id": d.id,
            "hospital_id": d.hospital_id,
            "name": d.name,
            "description": d.description,
            "floor_location": d.floor_location,
            "is_active": d.is_active,
        }
        for d in depts
    ]


@router.post("/departments")
def create_department(
    payload: DepartmentCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    clean_name = payload.name.strip()
    if db.query(Department).filter(Department.hospital_id == hospital.id, Department.name == clean_name).first():
        raise HTTPException(status_code=400, detail="Department already exists")
    dept_data = payload.model_dump()
    dept_data["name"] = clean_name
    dept = Department(hospital_id=hospital.id, **dept_data)
    db.add(dept)
    db.flush()
    record_audit_log(db, "department_created", "department", str(dept.id), staff.id, {"name": dept.name})
    db.commit()
    ws_manager.broadcast_sync("doctor_updated", {"department_id": dept.id})
    db.refresh(dept)
    return {"id": dept.id, "name": dept.name, "description": dept.description, "floor_location": dept.floor_location, "is_active": dept.is_active}


@router.patch("/departments/{dept_id}")
def update_department(
    dept_id: int,
    payload: DepartmentUpdate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    dept = db.query(Department).filter(Department.id == dept_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(dept, k, v)
    record_audit_log(db, "department_updated", "department", str(dept.id), staff.id, updates)
    db.commit()
    ws_manager.broadcast_sync("doctor_updated", {"department_id": dept.id})
    return {"id": dept.id, "name": dept.name, "description": dept.description, "floor_location": dept.floor_location, "is_active": dept.is_active}


@router.delete("/departments/{dept_id}")
def delete_department(
    dept_id: int,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    dept = db.query(Department).filter(Department.id == dept_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    dept.is_active = False
    record_audit_log(db, "department_deactivated", "department", str(dept.id), staff.id)
    db.commit()
    ws_manager.broadcast_sync("doctor_updated", {"department_id": dept.id})
    return {"message": "Department deactivated"}
