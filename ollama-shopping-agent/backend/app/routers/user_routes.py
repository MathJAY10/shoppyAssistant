# from fastapi import APIRouter, Depends
# from sqlalchemy.orm import Session
# from ..controllers import user_controller
# from ..database import get_db
# from ..schemas import (
#     AuthResponse,
#     OtpSentResponse,
#     RequestOtpRequest,
#     ResendOtpRequest,
#     SignInRequest,
#     VerifyOtpRequest,
# )

# router = APIRouter(prefix="/auth", tags=["auth"])


# @router.post("/signup/request-otp", response_model=OtpSentResponse)
# def request_otp(payload: RequestOtpRequest, db: Session = Depends(get_db)) -> OtpSentResponse:
#     return user_controller.request_signup_otp(payload, db)


# @router.post("/signup/resend-otp", response_model=OtpSentResponse)
# def resend_otp(payload: ResendOtpRequest) -> OtpSentResponse:
#     return user_controller.resend_signup_otp(payload)


# @router.post("/signup/verify-otp", response_model=AuthResponse, status_code=201)
# def verify_otp(payload: VerifyOtpRequest, db: Session = Depends(get_db)) -> AuthResponse:
#     return user_controller.verify_signup_otp(payload, db)


# @router.post("/signin", response_model=AuthResponse)
# def signin(payload: SignInRequest, db: Session = Depends(get_db)) -> AuthResponse:
#     return user_controller.signin_user(payload, db)

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from ..controllers import user_controller
from ..database import get_db
from ..models import User
from ..schemas import (
    AuthResponse,
    LogoutRequest,
    MessageResponse,
    OtpSentResponse,
    RefreshTokenRequest,
    RequestOtpRequest,
    ResendOtpRequest,
    SignInRequest,
    TokenResponse,
    UserPublic,
    VerifyOtpRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Dependency for protected routes: `user: User = Depends(get_current_user)`."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_controller.authenticate_access_token(credentials.credentials, db)


@router.post("/signup/request-otp", response_model=OtpSentResponse)
def request_otp(payload: RequestOtpRequest, db: Session = Depends(get_db)) -> OtpSentResponse:
    return user_controller.request_signup_otp(payload, db)


@router.post("/signup/resend-otp", response_model=OtpSentResponse)
def resend_otp(payload: ResendOtpRequest) -> OtpSentResponse:
    return user_controller.resend_signup_otp(payload)


@router.post("/signup/verify-otp", response_model=AuthResponse, status_code=201)
def verify_otp(payload: VerifyOtpRequest, db: Session = Depends(get_db)) -> AuthResponse:
    return user_controller.verify_signup_otp(payload, db)


@router.post("/signin", response_model=AuthResponse)
def signin(payload: SignInRequest, db: Session = Depends(get_db)) -> AuthResponse:
    return user_controller.signin_user(payload, db)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshTokenRequest, db: Session = Depends(get_db)) -> TokenResponse:
    return user_controller.refresh_tokens(payload, db)


@router.post("/logout", response_model=MessageResponse)
def logout(
    payload: LogoutRequest | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> MessageResponse:
    return user_controller.logout_user(
        db,
        access_token=credentials.credentials if credentials else None,
        refresh_token=payload.refresh_token if payload else None,
    )


@router.get("/me", response_model=UserPublic)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user