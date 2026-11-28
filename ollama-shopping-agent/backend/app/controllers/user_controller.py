# from datetime import timedelta
# from email.message import EmailMessage
# import secrets
# import smtplib
# from uuid import uuid4
# from fastapi import HTTPException, status
# from pwdlib import PasswordHash
# from sqlalchemy import or_, select
# from sqlalchemy.orm import Session
# from ..config import SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_USER
# from ..models import User
# from ..otp_store import (
#     _now_utc,
#     delete_pending_signup,
#     get_pending_signup,
#     save_pending_signup,
# )
# from ..schemas import (
#     AuthResponse,
#     OtpSentResponse,
#     RequestOtpRequest,
#     ResendOtpRequest,
#     SignInRequest,
#     VerifyOtpRequest,
# )

# password_hasher = PasswordHash.recommended()
# OTP_TTL_SECONDS = 300
# MAX_OTP_ATTEMPTS = 5


# def _generate_otp() -> str:
#     return f"{secrets.randbelow(1_000_000):06d}"


# def _send_otp_email(to_email: str, otp_code: str) -> None:
#     if not SMTP_USER or not SMTP_PASSWORD:
#         print(f"[DEV OTP] To: {to_email} | OTP: {otp_code} (expires in {OTP_TTL_SECONDS}s)")
#         return

#     msg = EmailMessage()
#     msg["Subject"] = "Your 6-Digit Verification Code"
#     msg["From"] = SMTP_USER
#     msg["To"] = to_email
#     msg.set_content(
#         f"Hi,\n\nYour 6-digit OTP is: {otp_code}\n\n"
#         f"It expires in {OTP_TTL_SECONDS // 60} minutes ({OTP_TTL_SECONDS} seconds)."
#     )

#     with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
#         server.ehlo()
#         server.starttls()
#         server.ehlo()
#         server.login(SMTP_USER, SMTP_PASSWORD)
#         server.send_message(msg)


# def _issue_auth_response(user: User, db: Session) -> AuthResponse:
#     access_token = user.generate_access_token()
#     refresh_token = user.generate_refresh_token()
#     user.refresh_token = refresh_token
#     db.commit()
#     db.refresh(user)

#     return AuthResponse(
#         access_token=access_token,
#         refresh_token=refresh_token,
#         user=user,
#         session_id=str(uuid4()),
#         memory_enabled=True,
#     )


# def request_signup_otp(payload: RequestOtpRequest, db: Session) -> OtpSentResponse:
#     username = payload.username.strip().lower()
#     email = payload.email.strip().lower()

#     existing_user = db.scalar(
#         select(User).where(or_(User.username == username, User.email == email))
#     )
#     if existing_user:
#         raise HTTPException(
#             status_code=status.HTTP_409_CONFLICT,
#             detail="User with that username or email already exists.",
#         )

#     otp_code = _generate_otp()
#     save_pending_signup(
#         email=email,
#         username=username,
#         password_hash=password_hasher.hash(payload.password),
#         otp_hash=password_hasher.hash(otp_code),
#         ttl_seconds=OTP_TTL_SECONDS,
#     )

#     _send_otp_email(to_email=email, otp_code=otp_code)
#     return OtpSentResponse(message="OTP sent to email.", expires_in_seconds=OTP_TTL_SECONDS)


# def resend_signup_otp(payload: ResendOtpRequest) -> OtpSentResponse:
#     email = payload.email.strip().lower()
#     pending = get_pending_signup(email)
#     if not pending:
#         raise HTTPException(
#             status_code=status.HTTP_404_NOT_FOUND,
#             detail="No active pending signup found. Request OTP again.",
#         )

#     otp_code = _generate_otp()
#     pending.otp_hash = password_hasher.hash(otp_code)
#     pending.attempts = 0
#     pending.expires_at = _now_utc() + timedelta(seconds=OTP_TTL_SECONDS)

#     _send_otp_email(to_email=pending.email, otp_code=otp_code)
#     return OtpSentResponse(message="OTP resent to email.", expires_in_seconds=OTP_TTL_SECONDS)


# def verify_signup_otp(payload: VerifyOtpRequest, db: Session) -> AuthResponse:
#     email = payload.email.strip().lower()
#     pending = get_pending_signup(email)
#     if not pending:
#         raise HTTPException(
#             status_code=status.HTTP_400_BAD_REQUEST,
#             detail="OTP expired or not found. Click Resend OTP.",
#         )

#     if pending.attempts >= MAX_OTP_ATTEMPTS:
#         delete_pending_signup(email)
#         raise HTTPException(
#             status_code=status.HTTP_429_TOO_MANY_REQUESTS,
#             detail="Too many wrong attempts. Request a new OTP.",
#         )

#     if not password_hasher.verify(payload.otp.strip(), pending.otp_hash):
#         pending.attempts += 1
#         raise HTTPException(
#             status_code=status.HTTP_400_BAD_REQUEST,
#             detail="Incorrect OTP.",
#         )

#     existing_user = db.scalar(
#         select(User).where(or_(User.username == pending.username, User.email == pending.email))
#     )
#     if existing_user:
#         delete_pending_signup(email)
#         raise HTTPException(
#             status_code=status.HTTP_409_CONFLICT,
#             detail="Account already registered.",
#         )

#     user = User(
#         id=str(uuid4()),
#         username=pending.username,
#         email=pending.email,
#         password_hash=pending.password_hash,
#     )
#     db.add(user)
#     db.commit()
#     db.refresh(user)

#     delete_pending_signup(email)
#     return _issue_auth_response(user, db)


# def signin_user(payload: SignInRequest, db: Session) -> AuthResponse:
#     email = payload.email.strip().lower()
#     user = db.scalar(select(User).where(User.email == email))

#     if not user or not password_hasher.verify(payload.password, user.password_hash):
#         raise HTTPException(
#             status_code=status.HTTP_401_UNAUTHORIZED,
#             detail="Invalid email or password.",
#         )

#     return _issue_auth_response(user, db)






from datetime import timedelta
from email.message import EmailMessage
import hashlib
import hmac
import secrets
import smtplib
from uuid import uuid4
import jwt
from fastapi import HTTPException, status
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..config import (
    ACCESS_TOKEN_SECRET,
    JWT_ALGORITHM,
    REFRESH_TOKEN_SECRET,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USER,
)
from ..models import User
from ..otp_store import (
    _now_utc,
    delete_pending_signup,
    get_pending_signup,
    save_pending_signup,
)
from ..schemas import (
    AuthResponse,
    OtpSentResponse,
    RefreshTokenRequest,
    RequestOtpRequest,
    ResendOtpRequest,
    SignInRequest,
    TokenResponse,
    UserPublic,
    VerifyOtpRequest,
    MessageResponse,
)


def _build_password_hasher() -> PasswordHash:
    # bcrypt is the primary hasher. Argon2 (the old default) is kept only to *verify*
    # hashes of existing accounts; they are upgraded to bcrypt on their next sign-in.
    hashers = [BcryptHasher()]
    try:
        from pwdlib.hashers.argon2 import Argon2Hasher

        hashers.append(Argon2Hasher())
    except Exception:
        pass
    return PasswordHash(tuple(hashers))


password_hasher = _build_password_hasher()
OTP_TTL_SECONDS = 300
MAX_OTP_ATTEMPTS = 5


def _generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _verify_secret(plain: str, hashed: str) -> bool:
    """Never raises: a malformed/unknown hash or over-long input simply means 'no match'."""
    try:
        return bool(password_hasher.verify(plain, hashed))
    except Exception:
        return False


# Used to keep sign-in timing similar whether or not the email exists.
_DUMMY_HASH = password_hasher.hash("dummy-password-for-timing")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _send_otp_email(to_email: str, otp_code: str) -> bool:
    """Returns True if a real email was sent, False if running in console/dev mode."""
    if not SMTP_USER or not SMTP_PASSWORD:
        print(f"[DEV OTP] To: {to_email} | OTP: {otp_code} (expires in {OTP_TTL_SECONDS}s)")
        return False

    msg = EmailMessage()
    msg["Subject"] = "Your 6-Digit Verification Code"
    msg["From"] = SMTP_USER
    msg["To"] = to_email
    msg.set_content(
        f"Hi,\n\nYour 6-digit OTP is: {otp_code}\n\n"
        f"It expires in {OTP_TTL_SECONDS // 60} minutes ({OTP_TTL_SECONDS} seconds)."
    )

    try:
        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                server.login(SMTP_USER, SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(SMTP_USER, SMTP_PASSWORD)
                server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        print(f"[SMTP ERROR] Could not send OTP to {to_email}: {exc!r}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not send the OTP email. Please try again later.",
        )
    return True


def _issue_auth_response(user: User, db: Session) -> AuthResponse:
    refresh_token = user.generate_refresh_token()
    session_hash = _hash_token(refresh_token)
    access_token = user.generate_access_token(session_id=session_hash)
    # Only a hash of the refresh token is stored, so a DB leak does not leak usable tokens.
    user.refresh_token = session_hash
    db.commit()
    db.refresh(user)

    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserPublic.model_validate(user),
        session_id=str(uuid4()),
        memory_enabled=True,
    )


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _decode_token(token: str, *, expected_type: str) -> dict:
    secret = ACCESS_TOKEN_SECRET if expected_type == "access" else REFRESH_TOKEN_SECRET
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token has expired.")
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid token.")
    if payload.get("type") != expected_type:
        raise _unauthorized("Invalid token type.")
    return payload


def authenticate_access_token(token: str, db: Session) -> User:
    """Used by the protected-route dependency: returns the User or raises 401."""
    payload = _decode_token(token, expected_type="access")
    user = db.get(User, payload["sub"])
    # user.refresh_token is None after logout; the sid must match the current session.
    if (
        not user
        or not user.refresh_token
        or not hmac.compare_digest(str(payload.get("sid", "")), user.refresh_token)
    ):
        raise _unauthorized("Session is no longer valid. Please sign in again.")
    return user


def refresh_tokens(payload: RefreshTokenRequest, db: Session) -> TokenResponse:
    claims = _decode_token(payload.refresh_token, expected_type="refresh")
    user = db.get(User, claims["sub"])
    if not user or not user.refresh_token:
        raise _unauthorized("Session is no longer valid. Please sign in again.")

    if not hmac.compare_digest(_hash_token(payload.refresh_token), user.refresh_token):
        # A correctly signed but already-rotated token was replayed: kill the session.
        user.refresh_token = None
        db.commit()
        raise _unauthorized("Refresh token was already used. Please sign in again.")

    new_refresh = user.generate_refresh_token()
    session_hash = _hash_token(new_refresh)
    new_access = user.generate_access_token(session_id=session_hash)
    user.refresh_token = session_hash
    db.commit()
    return TokenResponse(access_token=new_access, refresh_token=new_refresh)


def logout_user(
    db: Session,
    access_token: str | None = None,
    refresh_token: str | None = None,
) -> MessageResponse:
    if refresh_token:
        claims = _decode_token(refresh_token, expected_type="refresh")
        user = db.get(User, claims["sub"])
    elif access_token:
        user = authenticate_access_token(access_token, db)
    else:
        raise _unauthorized("Not authenticated.")

    if user:
        user.refresh_token = None
        db.commit()
    return MessageResponse(message="Logged out successfully.")


def request_signup_otp(payload: RequestOtpRequest, db: Session) -> OtpSentResponse:
    username = payload.username.strip().lower()
    email = payload.email.strip().lower()

    existing_user = db.scalar(
        select(User).where(or_(User.username == username, User.email == email))
    )
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User with that username or email already exists.",
        )

    otp_code = _generate_otp()
    save_pending_signup(
        email=email,
        username=username,
        password_hash=password_hasher.hash(payload.password),
        otp_hash=password_hasher.hash(otp_code),
        ttl_seconds=OTP_TTL_SECONDS,
    )

    try:
        delivered = _send_otp_email(to_email=email, otp_code=otp_code)
    except HTTPException:
        delete_pending_signup(email)
        raise
    message = (
        "OTP sent to email."
        if delivered
        else "SMTP is not configured; the OTP was printed in the server console (dev mode)."
    )
    return OtpSentResponse(message=message, expires_in_seconds=OTP_TTL_SECONDS)


def resend_signup_otp(payload: ResendOtpRequest) -> OtpSentResponse:
    email = payload.email.strip().lower()
    pending = get_pending_signup(email)
    if not pending:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active pending signup found. Request OTP again.",
        )

    otp_code = _generate_otp()
    pending.otp_hash = password_hasher.hash(otp_code)
    pending.attempts = 0
    pending.expires_at = _now_utc() + timedelta(seconds=OTP_TTL_SECONDS)

    delivered = _send_otp_email(to_email=pending.email, otp_code=otp_code)
    message = (
        "OTP resent to email."
        if delivered
        else "SMTP is not configured; the OTP was printed in the server console (dev mode)."
    )
    return OtpSentResponse(message=message, expires_in_seconds=OTP_TTL_SECONDS)


def verify_signup_otp(payload: VerifyOtpRequest, db: Session) -> AuthResponse:
    email = payload.email.strip().lower()
    pending = get_pending_signup(email)
    if not pending:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP expired or not found. Click Resend OTP.",
        )

    if pending.attempts >= MAX_OTP_ATTEMPTS:
        delete_pending_signup(email)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many wrong attempts. Request a new OTP.",
        )

    if not _verify_secret(payload.otp.strip(), pending.otp_hash):
        pending.attempts += 1
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect OTP.",
        )

    existing_user = db.scalar(
        select(User).where(or_(User.username == pending.username, User.email == pending.email))
    )
    if existing_user:
        delete_pending_signup(email)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account already registered.",
        )

    user = User(
        id=str(uuid4()),
        username=pending.username,
        email=pending.email,
        password_hash=pending.password_hash,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        delete_pending_signup(email)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account already registered.",
        )
    db.refresh(user)

    delete_pending_signup(email)
    return _issue_auth_response(user, db)


def signin_user(payload: SignInRequest, db: Session) -> AuthResponse:
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))

    if not user:
        _verify_secret(payload.password, _DUMMY_HASH)  # equalise timing
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    try:
        valid, upgraded_hash = password_hasher.verify_and_update(payload.password, user.password_hash)
    except Exception:
        valid, upgraded_hash = False, None

    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if upgraded_hash:
        user.password_hash = upgraded_hash  # legacy argon2 -> bcrypt

    return _issue_auth_response(user, db)