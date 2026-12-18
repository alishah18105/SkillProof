from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field

UserRole = Literal["student", "hr"]


class UserProfile(BaseModel):
    """Canonical server-verified user profile returned to the frontend."""

    id: str
    email: EmailStr
    role: UserRole
    full_name: str = ""
    avatar_url: Optional[str] = None
    auth_provider: str = "password"
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class StudentRegisterRequest(BaseModel):
    """Student registration metadata (role is ALWAYS enforced server-side)."""

    full_name: str = Field(min_length=2, max_length=120)


class HRRegisterRequest(BaseModel):
    """HR registration payload requiring a trusted invite code or approved domain."""

    full_name: str = Field(min_length=2, max_length=120)
    company_name: str = Field(min_length=2, max_length=160)
    job_title: Optional[str] = Field(default=None, max_length=120)
    invite_code: Optional[str] = Field(default=None, max_length=200)


class UpdateProfileRequest(BaseModel):
    """Fields a user is permitted to self-update. Role is explicitly excluded."""

    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    avatar_url: Optional[str] = Field(default=None, max_length=500)

    def model_post_init(self, __context: object) -> None:
        if self.avatar_url:
            lowered = self.avatar_url.strip().lower()
            if not (lowered.startswith("https://") or lowered.startswith("http://")):
                raise ValueError("avatar_url must use http:// or https:// scheme.")


class AuthResponse(BaseModel):
    user: UserProfile
    message: str
