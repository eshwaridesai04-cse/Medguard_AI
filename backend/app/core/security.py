import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable, Optional

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import HashingError, InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import get_db, set_rls_user_context
from app.models.auth_session import AuthSession, LoginAttempt
from app.models.patient_profile import PatientProfile
from app.models.user import User

# OWASP Password Storage Cheat Sheet recommended Argon2id baseline (19 MiB, t=2, p=1).
# Avoids 64 MiB contiguous allocation failures (HashingError) on memory-constrained Windows hosts.
# Existing hashes with different parameters continue to verify automatically because Argon2id
# encodes its cost parameters inside each stored hash string.
_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=19456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

bearer_scheme = HTTPBearer(auto_error=False)


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g. SQLite test driver) to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    try:
        return _password_hasher.hash(password)
    except HashingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily low on memory. Please try again.",
        ) from exc


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _identifier_hash(normalized_email: str) -> str:
    return hashlib.sha256(normalized_email.encode("utf-8")).hexdigest()


def check_login_allowed(db: Session, normalized_email: str) -> None:
    """Reject login attempts while an identifier is temporarily locked after repeated failures."""
    ident = _identifier_hash(normalized_email)
    attempt = db.execute(
        select(LoginAttempt).where(LoginAttempt.identifier_hash == ident)
    ).scalar_one_or_none()
    if attempt is None or attempt.locked_until is None:
        return

    now = datetime.now(timezone.utc)
    locked_until = _ensure_utc(attempt.locked_until)
    if locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
        )

    # Lockout expired; reset counter
    attempt.failed_count = 0
    attempt.locked_until = None
    attempt.window_started_at = now
    db.commit()


def record_failed_login(db: Session, normalized_email: str) -> None:
    """Increment failed login counter and enforce temporary lockout on threshold."""
    settings = get_settings()
    ident = _identifier_hash(normalized_email)
    now = datetime.now(timezone.utc)

    attempt = db.execute(
        select(LoginAttempt).where(LoginAttempt.identifier_hash == ident)
    ).scalar_one_or_none()

    if attempt is None:
        attempt = LoginAttempt(
            identifier_hash=ident,
            failed_count=1,
            window_started_at=now,
            locked_until=None,
        )
        db.add(attempt)
    else:
        window_start = _ensure_utc(attempt.window_started_at)
        if now - window_start > timedelta(minutes=settings.LOGIN_ATTEMPT_WINDOW_MINUTES):
            attempt.failed_count = 1
            attempt.window_started_at = now
            attempt.locked_until = None
        else:
            attempt.failed_count += 1

    if attempt.failed_count >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
        attempt.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)

    db.commit()


def clear_failed_logins(db: Session, normalized_email: str) -> None:
    """Reset failed login counter upon successful authentication."""
    ident = _identifier_hash(normalized_email)
    attempt = db.execute(
        select(LoginAttempt).where(LoginAttempt.identifier_hash == ident)
    ).scalar_one_or_none()
    if attempt is not None:
        attempt.failed_count = 0
        attempt.locked_until = None
        attempt.window_started_at = datetime.now(timezone.utc)
        db.commit()


def issue_auth_session_token(
    db: Session,
    user: User,
    *,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a database-backed AuthSession and return a signed JWT whose `jti`
    maps directly to the session row for real token revocation support.
    """
    settings = get_settings()
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    expire = now + delta
    session_id = uuid.uuid4()

    set_rls_user_context(db, user.id)
    db_session = AuthSession(
        id=session_id,
        user_id=user.id,
        issued_at=now,
        expires_at=expire,
        revoked_at=None,
    )
    db.add(db_session)
    db.commit()

    payload = {
        "sub": str(user.id),
        "jti": str(session_id),
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.effective_jwt_secret, algorithm=settings.JWT_ALGORITHM)


def create_access_token(user: User) -> str:
    """Backwards-compatible helper when creating a stateless test token without session row."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user.id),
        "jti": str(uuid.uuid4()),
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.effective_jwt_secret, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    """Decode and validate JWT signature, expiry, `sub`, and `jti` claims."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.effective_jwt_secret,
            algorithms=[settings.JWT_ALGORITHM],
        )
        user_id = uuid.UUID(str(payload["sub"]))
        jti = uuid.UUID(str(payload["jti"]))
        return user_id, jti
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication credentials.",
        ) from exc


def get_current_session(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthSession:
    """
    Validate Bearer JWT, verify server-side AuthSession is active and unrevoked,
    verify user account is active, and bind PostgreSQL RLS session context.
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    user_id, jti = decode_access_token(credentials.credentials)

    auth_session = db.execute(
        select(AuthSession).where(AuthSession.id == jti, AuthSession.user_id == user_id)
    ).scalar_one_or_none()
    if auth_session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session not found or invalid.",
        )
    if auth_session.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has been revoked.",
        )
    if _ensure_utc(auth_session.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session has expired.",
        )

    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account is inactive or missing.",
        )

    # Bind PostgreSQL transaction-local RLS context for this authenticated user
    set_rls_user_context(db, user.id)
    return auth_session


def get_current_user(
    auth_session: AuthSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> User:
    """Return the authenticated User derived strictly from the verified JWT session."""
    user = db.execute(select(User).where(User.id == auth_session.user_id)).scalar_one_or_none()
    if user is None or user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account is inactive or missing.",
        )
    return user


def require_roles(allowed_roles: Iterable[str]) -> Callable:
    """Enforce role-based access control on authenticated endpoints."""
    allowed = set(allowed_roles)

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this resource.",
            )
        return current_user

    return _dependency


def get_current_patient_profile(
    current_user: User = Depends(require_roles({"patient"})),
    db: Session = Depends(get_db),
) -> PatientProfile:
    """
    Derive the authenticated patient's PatientProfile exclusively from current_user.id.
    """
    stmt = select(PatientProfile).where(PatientProfile.user_id == current_user.id)
    profile = db.execute(stmt).scalar_one_or_none()
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient profile not found.",
        )
    return profile
