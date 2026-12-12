import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, StaffUser

settings = get_settings()
bearer_scheme = HTTPBearer(auto_error=False)


def _get_fernet() -> Fernet:
    if settings.ENCRYPTION_KEY:
        key = settings.ENCRYPTION_KEY.encode("utf-8")
    else:
        digest = hashlib.sha256(settings.JWT_SECRET_KEY.encode("utf-8")).digest()
        key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_text(value: Optional[str]) -> Optional[str]:
    if value is None or value == "":
        return value
    return _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_text(token: Optional[str]) -> Optional[str]:
    if token is None or token == "":
        return token
    try:
        return _get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return "[encrypted]"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, hashed: str) -> bool:
    try:
        algo, salt, expected_hex = hashed.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def create_access_token(staff: StaffUser) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(staff.id),
        "email": staff.email,
        "role": staff.role,
        "name": staff.full_name,
        "exp": expire,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def get_current_staff(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> StaffUser:
    if credentials is not None:
        try:
            payload = jwt.decode(credentials.credentials, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
            staff_id = int(payload["sub"])
            staff = db.query(StaffUser).filter(StaffUser.id == staff_id, StaffUser.is_active.is_(True)).first()
            if staff:
                return staff
        except Exception:
            pass

    if settings.REQUIRE_ADMIN_AUTH:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    # Single-admin mode: default to the primary Hospital Admin without requiring login
    admin = db.query(StaffUser).filter(StaffUser.role == "admin", StaffUser.is_active.is_(True)).first()
    if not admin:
        admin = StaffUser(
            email="admin@medidesk.ai",
            full_name="Hospital Admin",
            role="admin",
            hashed_password=hash_password("admin"),
            is_active=True,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
    return admin


def require_roles(*allowed_roles: str):
    def _checker(staff: StaffUser = Depends(get_current_staff)) -> StaffUser:
        if staff.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{staff.role}' does not have permission for this action",
            )
        return staff

    return _checker


def record_audit_log(
    db: Session,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    staff_user_id: Optional[int] = None,
    details: Optional[dict] = None,
) -> AuditLog:
    entry = AuditLog(
        staff_user_id=staff_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details or {},
    )
    db.add(entry)
    return entry
