from datetime import timedelta
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import quote, unquote

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_POSTGRES_SCHEMES = {"postgresql", "postgres", "postgresql+asyncpg"}


class Settings(BaseSettings):
    """Settings come from environment variables, or from apps/api/.env during local development."""

    # hide_input_in_errors: a bad setting must never print a password or secret in an error message.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_env: Literal["local", "preview", "staging", "production"] = "local"
    app_version: str = "0.1.0"
    database_url: str | None = None

    # The address people open in the browser. Google sends them back to <web_origin>/api/auth/google/callback.
    web_origin: str = "http://localhost:3000"

    # People sign in with the email and password an administrator gives them. Google sign-in is kept in the
    # code but off; GOOGLE_SIGN_IN=true shows "Sign in with Google" again, next to the password form.
    # HIPAA: a password alone is one factor. Before HIPAA mode, turn Google sign-in back on with a Workspace
    # domain that enforces 2-Step Verification, or add a second factor to password sign-in (COMPLIANCE.md).
    google_sign_in: bool = False

    # Google sign-in, when on (Google Cloud Console > APIs & Services > Credentials > OAuth client ID).
    google_client_id: str = ""
    google_client_secret: str = ""
    # Company Google Workspace domain, e.g. hiredbillingsupport.com. Required outside local development when
    # Google sign-in is on.
    # "*" accepts any verified Google account (still only registered, active people): for a team without
    # Google Workspace. APP_ENV=production insists on a real domain, so such a team keeps APP_ENV=staging.
    allowed_google_domain: str = ""

    # HIPAA mode, off by default. Everything it changes is marked "HIPAA:" in the code and listed in
    # COMPLIANCE.md, together with what else must be in place before switching it on (HIPAA_MODE=true).
    hipaa_mode: bool = False

    # "Today" for follow-up dates and aging is the team's local date, not the server's.
    business_timezone: str = "Asia/Karachi"

    # Where uploaded files are kept. "local" writes to LOCAL_STORAGE_DIR on this computer (development only).
    # Deployed copies use "supabase": a private Supabase Storage bucket, reached only by this API.
    storage_backend: Literal["local", "supabase"] = "local"
    local_storage_dir: str = ".storage"
    supabase_url: str = ""  # e.g. https://abcd1234.supabase.co
    supabase_service_role_key: str = ""  # server only; never in the web app
    storage_bucket: str = "ar-portal-files"
    max_upload_bytes: int = 4 * 1024 * 1024  # Vercel accepts request bodies up to 4.5 MB

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str | None) -> str | None:
        """
        Accepts the connection string exactly as Supabase shows it, with the password pasted in as-is.
        Selects the asyncpg driver and escapes special characters in the password (@ : / # [ ] ...).
        """
        if value is None:
            return None
        value = value.strip().strip("\"'").strip()
        if not value:
            return None

        scheme, separator, rest = value.partition("://")
        if not separator or scheme not in _POSTGRES_SCHEMES:
            raise ValueError(
                "DATABASE_URL must be a single line starting with postgresql:// "
                "(Supabase: Connect > Session pooler)"
            )

        # The host comes after the LAST "@", so an "@" inside the password is kept as part of it.
        credentials, at_sign, location = rest.rpartition("@")
        if not at_sign:
            return f"postgresql+asyncpg://{rest}"
        username, colon, password = credentials.partition(":")
        user_part = quote(unquote(username), safe="")
        if colon:
            user_part += ":" + quote(unquote(password), safe="")
        return f"postgresql+asyncpg://{user_part}@{location}"

    @field_validator("web_origin")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("allowed_google_domain")
    @classmethod
    def lowercase_domain(cls, value: str) -> str:
        return value.strip().lower()

    @model_validator(mode="after")
    def require_company_domain_outside_local(self) -> Self:
        if self.google_sign_in and self.app_env != "local" and not self.allowed_google_domain:
            raise ValueError(
                "With GOOGLE_SIGN_IN=true, ALLOWED_GOOGLE_DOMAIN must be set outside local development"
            )
        # HIPAA: with HIPAA mode, production sign-in is limited to the company's Google Workspace domain.
        if (
            self.hipaa_mode
            and self.google_sign_in
            and self.app_env == "production"
            and self.allowed_google_domain == "*"
        ):
            raise ValueError(
                "With HIPAA mode, production must restrict sign-in to the company Google domain, not '*'"
            )
        return self

    @model_validator(mode="after")
    def require_persistent_storage_outside_local(self) -> Self:
        if self.app_env != "local" and self.storage_backend != "supabase":
            raise ValueError("Deployed copies need STORAGE_BACKEND=supabase: Vercel has no permanent disk")
        if self.storage_backend == "supabase" and not (self.supabase_url and self.supabase_service_role_key):
            raise ValueError("STORAGE_BACKEND=supabase needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
        return self

    # HIPAA: automatic sign-out. HIPAA mode ends sessions after 30 minutes idle and 12 hours in total;
    # otherwise after 8 hours idle and 24 hours in total (about a working day).
    @property
    def session_idle(self) -> timedelta:
        return timedelta(minutes=30) if self.hipaa_mode else timedelta(hours=8)

    @property
    def session_lifetime(self) -> timedelta:
        return timedelta(hours=12) if self.hipaa_mode else timedelta(hours=24)

    @property
    def company_domain(self) -> str | None:
        """The domain sign-in is limited to, or None when any verified Google account may try."""
        return None if self.allowed_google_domain in ("", "*") else self.allowed_google_domain

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_local(self) -> bool:
        return self.app_env == "local"

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.web_origin}/api/auth/google/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()
