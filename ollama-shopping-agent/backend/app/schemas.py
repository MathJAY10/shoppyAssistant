from pydantic import BaseModel, Field
from pydantic import BaseModel, ConfigDict, EmailStr, field_validator, model_validator

class MessageItem(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=3000)
    session_id: str = Field(min_length=8, max_length=100)
    stream: bool = True
    history: list[MessageItem] = []

class CartMutation(BaseModel):
    product_id: str = Field(min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=20)

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _clean_email(val):
    # Must not crash on non-string input; let EmailStr report the validation error instead.
    return val.strip().lower() if isinstance(val, str) else val


class RequestOtpRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

    _email = field_validator("email", mode="before")(_clean_email)

    @field_validator("username", mode="before")
    @classmethod
    def _clean_username(cls, val):
        return val.strip() if isinstance(val, str) else val

    @field_validator("password")
    @classmethod
    def _bcrypt_byte_limit(cls, val: str) -> str:
        # bcrypt only accepts up to 72 *bytes*; multi-byte characters can exceed that.
        if len(val.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes long.")
        return val


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")

    _email = field_validator("email", mode="before")(_clean_email)

    @field_validator("otp", mode="before")
    @classmethod
    def _clean_otp(cls, val):
        return val.strip() if isinstance(val, str) else val


class ResendOtpRequest(BaseModel):
    email: EmailStr

    _email = field_validator("email", mode="before")(_clean_email)


class SignInRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)

    _email = field_validator("email", mode="before")(_clean_email)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    # Optional: logout can be authenticated with the Bearer access token instead.
    refresh_token: str | None = None


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    email: str


class OtpSentResponse(BaseModel):
    message: str
    expires_in_seconds: int = 300


class MessageResponse(BaseModel):
    message: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserPublic
    session_id: str
    memory_enabled: bool = True