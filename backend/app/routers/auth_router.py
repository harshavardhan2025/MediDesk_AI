import hmac
import secrets
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, StaffUser
from app.schemas import LoginRequest, OTPVerifyRequest, StaffCreate, StaffUpdate
from app.security import (
    bearer_scheme,
    create_access_token,
    get_current_staff,
    hash_password,
    record_audit_log,
    require_roles,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Auth & Staff"])


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    settings = get_settings()
    raw_id = (payload.identifier or payload.email or "").strip()
    if not raw_id:
        raise HTTPException(status_code=400, detail="Login ID or email is required")

    # Management ID + Password login (configured via ADMIN_LOGIN_ID / ADMIN_LOGIN_PASSWORD)
    if (
        settings.ADMIN_LOGIN_ID
        and settings.ADMIN_LOGIN_PASSWORD
        and hmac.compare_digest(raw_id, settings.ADMIN_LOGIN_ID)
    ):
        if not hmac.compare_digest(payload.password, settings.ADMIN_LOGIN_PASSWORD):
            raise HTTPException(status_code=401, detail="Invalid Management ID or password")
        admin = db.query(StaffUser).filter(StaffUser.role == "admin", StaffUser.is_active.is_(True)).first()
        if not admin:
            admin = StaffUser(
                email="admin@medidesk.ai",
                full_name="Hospital Admin",
                role="admin",
                hashed_password=hash_password(secrets.token_hex(16)),
                is_active=True,
            )
            db.add(admin)
            db.flush()
        token = create_access_token(admin)
        record_audit_log(db, "management_login", "staff_user", str(admin.id), admin.id)
        db.commit()
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {"id": admin.id, "email": admin.email, "full_name": admin.full_name, "role": admin.role},
        }

    staff = db.query(StaffUser).filter(StaffUser.email == raw_id.lower()).first()
    if not staff or not verify_password(payload.password, staff.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid ID/email or password")
    if not staff.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")

    token = create_access_token(staff)
    record_audit_log(db, "staff_login", "staff_user", str(staff.id), staff.id)
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": staff.id, "email": staff.email, "full_name": staff.full_name, "role": staff.role},
    }


@router.get("/verify")
def verify_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    """Strictly verify a Bearer JWT without falling back to single-admin dev mode."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    settings = get_settings()
    try:
        payload = jwt.decode(credentials.credentials, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        staff_id = int(payload["sub"])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    staff = db.query(StaffUser).filter(StaffUser.id == staff_id, StaffUser.is_active.is_(True)).first()
    if not staff:
        raise HTTPException(status_code=401, detail="Account not found or inactive")
    return {"id": staff.id, "email": staff.email, "full_name": staff.full_name, "role": staff.role}


@router.post("/request-otp")
def request_otp(email: str, db: Session = Depends(get_db)):
    staff = db.query(StaffUser).filter(StaffUser.email == email.strip().lower(), StaffUser.is_active.is_(True)).first()
    if not staff:
        raise HTTPException(status_code=404, detail="Staff account not found")
    otp = f"{secrets.randbelow(900000) + 100000}"
    staff.otp_code = otp
    staff.otp_expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    db.commit()
    # In production, send via email/SMS; returned in dev mode for demo verification
    return {"message": "OTP generated", "dev_otp": otp}


@router.post("/verify-otp")
def verify_otp(payload: OTPVerifyRequest, db: Session = Depends(get_db)):
    staff = db.query(StaffUser).filter(StaffUser.email == payload.email.strip().lower()).first()
    if not staff or not staff.otp_code or staff.otp_code != payload.otp_code:
        raise HTTPException(status_code=401, detail="Invalid OTP")
    if staff.otp_expires_at and staff.otp_expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="OTP expired")
    staff.otp_code = None
    staff.otp_expires_at = None
    db.commit()
    token = create_access_token(staff)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": staff.id, "email": staff.email, "full_name": staff.full_name, "role": staff.role},
    }


@router.get("/me")
def get_me(staff: StaffUser = Depends(get_current_staff)):
    return {"id": staff.id, "email": staff.email, "full_name": staff.full_name, "role": staff.role}


@router.get("/staff")
def list_staff(db: Session = Depends(get_db), _staff: StaffUser = Depends(require_roles("admin"))):
    rows = db.query(StaffUser).order_by(StaffUser.id.asc()).all()
    return [
        {
            "id": r.id,
            "email": r.email,
            "full_name": r.full_name,
            "role": r.role,
            "is_active": r.is_active,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/staff")
def create_staff(
    payload: StaffCreate,
    db: Session = Depends(get_db),
    admin: StaffUser = Depends(require_roles("admin")),
):
    email = payload.email.strip().lower()
    if db.query(StaffUser).filter(StaffUser.email == email).first():
        raise HTTPException(status_code=400, detail="Email already exists")
    user = StaffUser(
        email=email,
        full_name=payload.full_name.strip(),
        role=payload.role,
        hashed_password=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_audit_log(db, "staff_created", "staff_user", str(user.id), admin.id, {"role": user.role})
    db.commit()
    db.refresh(user)
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role, "is_active": user.is_active}


@router.patch("/staff/{staff_id}")
def update_staff(
    staff_id: int,
    payload: StaffUpdate,
    db: Session = Depends(get_db),
    admin: StaffUser = Depends(require_roles("admin")),
):
    user = db.query(StaffUser).filter(StaffUser.id == staff_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Staff user not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(user, k, v)
    record_audit_log(db, "staff_updated", "staff_user", str(user.id), admin.id, payload.model_dump(exclude_unset=True))
    db.commit()
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role, "is_active": user.is_active}


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = 100,
    db: Session = Depends(get_db),
    _admin: StaffUser = Depends(require_roles("admin")),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    staff_map = {s.id: s.full_name for s in db.query(StaffUser).all()}
    return [
        {
            "id": l.id,
            "staff_name": staff_map.get(l.staff_user_id, "System / Telegram"),
            "action": l.action,
            "entity_type": l.entity_type,
            "entity_id": l.entity_id,
            "details": l.details,
            "created_at": l.created_at,
        }
        for l in logs
    ]
