from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    check_login_allowed,
    clear_failed_logins,
    get_current_patient_profile,
    get_current_session,
    get_current_user,
    hash_password,
    issue_auth_session_token,
    record_failed_login,
    verify_password,
)
from app.database.connection import get_db, set_rls_user_context
from app.models.auth_session import AuthSession
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.patient import (
    AuthProfileUpdateRequest,
    AuthTokenResponse,
    AuthenticatedPatientMeResponse,
    LogoutResponse,
    PatientProfileResponse,
    UserLoginRequest,
    UserPublicResponse,
    UserRegisterRequest,
)
from app.services.audit_service import record_audit_log
from app.services.patient_service import update_owned_patient_profile

router = APIRouter(prefix="/api/auth", tags=["Authentication & Patient Identity"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register_patient(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """
    Register a new patient user (Argon2id password hashing) and automatically
    create their corresponding UUID-identified PatientProfile.
    """
    existing = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="patient",
        account_status="active",
    )
    try:
        db.add(user)
        db.flush()

        # Bind PostgreSQL RLS context for the newly created user before inserting PatientProfile
        set_rls_user_context(db, user.id)
        profile = PatientProfile(
            user_id=user.id,
            full_name=payload.full_name,
            date_of_birth=payload.date_of_birth,
            preferred_language=payload.preferred_language,
        )
        db.add(profile)
        db.commit()
        db.refresh(user)
        set_rls_user_context(db, user.id)
        db.refresh(profile)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    except Exception:
        db.rollback()
        raise

    record_audit_log(
        db,
        actor_user_id=user.id,
        action="patient_registered",
        resource_type="users",
        resource_id=user.id,
        outcome="success",
    )

    token = issue_auth_session_token(db, user)
    return AuthTokenResponse(
        access_token=token,
        user=UserPublicResponse.model_validate(user),
        profile=PatientProfileResponse.model_validate(profile),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login_patient(
    payload: UserLoginRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """
    Authenticate with email + password using Argon2id verification, brute-force
    throttling, and generic errors that never reveal whether an email exists.
    """
    check_login_allowed(db, payload.email)

    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        record_failed_login(db, payload.email)
        record_audit_log(
            db,
            actor_user_id=user.id if user else None,
            action="user_login_failed",
            resource_type="users",
            resource_id=user.id if user else None,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if user.account_status != "active":
        record_audit_log(
            db,
            actor_user_id=user.id,
            action="inactive_account_login_blocked",
            resource_type="users",
            resource_id=user.id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    clear_failed_logins(db, payload.email)
    set_rls_user_context(db, user.id)
    profile = db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()

    token = issue_auth_session_token(db, user)
    record_audit_log(
        db,
        actor_user_id=user.id,
        action="user_logged_in",
        resource_type="users",
        resource_id=user.id,
        outcome="success",
    )

    return AuthTokenResponse(
        access_token=token,
        user=UserPublicResponse.model_validate(user),
        profile=PatientProfileResponse.model_validate(profile) if profile else None,
    )


@router.get("/me", response_model=AuthenticatedPatientMeResponse)
def get_authenticated_me(
    current_user: User = Depends(get_current_user),
    profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> AuthenticatedPatientMeResponse:
    """Return the authenticated patient's own user metadata and profile."""
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="auth_profile_viewed",
        resource_type="patient_profiles",
        resource_id=profile.id,
        outcome="success",
    )
    return AuthenticatedPatientMeResponse(
        user=UserPublicResponse.model_validate(current_user),
        profile=PatientProfileResponse.model_validate(profile),
    )


@router.put("/me", response_model=AuthenticatedPatientMeResponse)
def update_authenticated_me(
    payload: AuthProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> AuthenticatedPatientMeResponse:
    """Allow the authenticated patient to update only their own permitted profile fields."""
    updated = update_owned_patient_profile(db, profile=profile, payload=payload)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="auth_profile_updated",
        resource_type="patient_profiles",
        resource_id=updated.id,
        outcome="success",
    )
    return AuthenticatedPatientMeResponse(
        user=UserPublicResponse.model_validate(current_user),
        profile=PatientProfileResponse.model_validate(updated),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout_patient(
    auth_session: AuthSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the active JWT session in the database so the token can no longer be used."""
    auth_session.revoked_at = datetime.now(timezone.utc)
    db.commit()

    record_audit_log(
        db,
        actor_user_id=auth_session.user_id,
        action="user_logged_out",
        resource_type="auth_sessions",
        resource_id=auth_session.id,
        outcome="success",
    )
    return LogoutResponse(
        logged_out=True,
        detail="Session revoked successfully.",
    )
