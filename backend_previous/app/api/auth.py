from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.user import User
from app.schemas.api_schemas import (
    AuthResponse,
    LanguagePreferenceRequest,
    LoginRequest,
    RegisterRequest,
    UserResponse,
)
from app.security.audit import record_audit_event
from app.security.auth import create_access_token, get_current_user
from app.security.hashing import hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        preferred_language=user.preferred_language,
        phone=user.phone,
        date_of_birth=user.date_of_birth,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    role = payload.role.strip().lower()
    if role not in {"patient", "doctor"}:
        raise HTTPException(status_code=400, detail="Role must be 'patient' or 'doctor'.")

    lang = payload.preferred_language if payload.preferred_language in {"en", "kn", "hi"} else "en"

    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=role,
        preferred_language=lang,
        phone=payload.phone,
        date_of_birth=payload.date_of_birth,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    record_audit_event(
        db,
        actor_user_id=user.id,
        actor_email=user.email,
        actor_role=user.role,
        action="user_registered",
        resource_type="user",
        resource_id=str(user.id),
        details={"role": user.role, "password_hasher": "Argon2id"},
    )

    token = create_access_token(user)
    return AuthResponse(access_token=token, user=_to_user_response(user))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        record_audit_event(
            db,
            actor_user_id=user.id if user else None,
            actor_email=email,
            actor_role=user.role if user else "anonymous",
            action="user_login_failed",
            resource_type="user",
            resource_id=str(user.id) if user else None,
            outcome="denied",
        )
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    record_audit_event(
        db,
        actor_user_id=user.id,
        actor_email=user.email,
        actor_role=user.role,
        action="user_logged_in",
        resource_type="user",
        resource_id=str(user.id),
    )

    token = create_access_token(user)
    return AuthResponse(access_token=token, user=_to_user_response(user))


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return _to_user_response(current_user)


@router.patch("/language", response_model=UserResponse)
def update_language(
    payload: LanguagePreferenceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.preferred_language = payload.preferred_language
    db.commit()
    db.refresh(current_user)
    return _to_user_response(current_user)
