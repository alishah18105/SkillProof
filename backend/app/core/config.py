from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
_ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Application settings loaded securely from environment variables."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "SkillProof API"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Firebase Admin SDK
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_CREDENTIALS_PATH: str = ""
    FIREBASE_CREDENTIALS_JSON: str = ""

    # Supabase PostgreSQL & Storage (BACKEND ONLY — never expose to frontend!)
    SUPABASE_URL: str = ""
    SUPABASE_SECRET_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""  # Legacy fallback if using JWT service_role key
    SUPABASE_STORAGE_BUCKET: str = "skillproof-documents"
    CV_SIGNED_URL_EXPIRES_SECONDS: int = 300
    MAX_CV_SIZE_BYTES: int = 5 * 1024 * 1024  # 5 MB
    DATABASE_URL: str = ""

    # Trusted HR role assignment controls
    HR_INVITE_CODE: str = ""
    HR_ALLOWED_EMAIL_DOMAINS: str = ""

    # Firebase App Check enforcement (keep false until frontend+backend tested)
    APP_CHECK_ENFORCED: bool = False

    # Future AI phase
    GEMINI_API_KEY: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def hr_allowed_domains_list(self) -> List[str]:
        return [
            d.strip().lower().lstrip("@")
            for d in self.HR_ALLOWED_EMAIL_DOMAINS.split(",")
            if d.strip()
        ]

    @property
    def supabase_privileged_key(self) -> str:
        """Prefer modern sb_secret_ key; fall back to legacy service_role JWT."""
        return self.SUPABASE_SECRET_KEY.strip() or self.SUPABASE_SERVICE_ROLE_KEY.strip()

    @property
    def supabase_key_type(self) -> str:
        key = self.supabase_privileged_key
        if not key:
            return "none"
        if key.startswith("sb_secret_"):
            return "secret"
        return "service_role"

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.SUPABASE_URL.strip() and self.supabase_privileged_key)

    @property
    def is_firebase_admin_configured(self) -> bool:
        return bool(
            self.FIREBASE_CREDENTIALS_PATH.strip()
            or self.FIREBASE_CREDENTIALS_JSON.strip()
        )

    def resolve_firebase_credentials_path(self) -> Optional[Path]:
        raw = self.FIREBASE_CREDENTIALS_PATH.strip()
        if not raw:
            return None
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
