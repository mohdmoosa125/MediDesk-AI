"""Application settings, loaded from environment variables (and an optional .env file)."""

import os
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRET = "replace-with-a-long-random-secret"
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    # The backend can be started from backend/ or from the repository root.
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "MediDesk AI"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"

    database_url: str
    # Optional separate login for Alembic migrations (schema owner). The runtime login in
    # DATABASE_URL can then be limited to data access (it cannot alter tables or triggers).
    migration_database_url: str = ""
    session_secret: SecretStr = SecretStr("")

    # "mock" (deterministic demo), "disabled" (Basic Draft only). A hosted provider adapter
    # plugs in behind app/providers once the hospital approves one.
    ai_provider: str = "mock"
    ai_api_key: SecretStr = SecretStr("")
    ai_model: str = ""
    ai_timeout_seconds: float = 20.0
    ai_attempts: int = 2
    # Optional custom endpoint for the hosted provider (e.g. a regional gateway).
    ai_base_url: str = ""
    # Hosted providers: "anthropic_bedrock" (India-only inference profile, AWS_REGION
    # ap-south-1) or "anthropic" (direct API — processes data outside India). Production
    # refuses "anthropic" unless this is true (only if the hospital's DPA allows it).
    ai_allow_outside_india: bool = False
    # AI drafting runs in a background worker thread (database job queue). Tests turn it
    # off and run jobs explicitly.
    ai_worker_enabled: bool = True
    ai_worker_poll_seconds: float = 2.0
    # Kiosk AI interview: time limit for one follow-up question (then the next fixed
    # question is asked instead).
    interview_ai_timeout_seconds: float = 4.0
    # Kiosk printed sheet: how long the sheet request waits for the AI draft before it prints
    # the version that exists (the Basic Draft).
    sheet_ai_wait_seconds: float = 25.0

    # Speech-to-text for voice answers and clinician dictation.
    # "mock" (deterministic demo), "disabled", or "openai_compatible" (any server exposing
    # POST /v1/audio/transcriptions, e.g. a self-hosted faster-whisper server on the LAN).
    stt_provider: str = "mock"
    stt_base_url: str = ""
    stt_api_key: SecretStr = SecretStr("")
    stt_model: str = ""
    stt_timeout_seconds: float = 30.0
    voice_max_seconds: int = 30  # research: 30 s clips (countdown from 25 s)
    voice_max_bytes: int = 4_000_000
    # Folder for retained audio (only when a Facility enables retention). Empty = retention
    # impossible (audio is always deleted after transcription).
    voice_audio_dir: str = ""
    # Retained audio is deleted after this many hours (only when a Facility retains audio).
    voice_retain_hours: int = 72

    # Two-step sign-in (TOTP). Key used to encrypt TOTP secrets at rest (Fernet, urlsafe
    # base64 32 bytes). Empty in development = derived from SESSION_SECRET.
    mfa_encryption_key: SecretStr = SecretStr("")
    # Key rotation: previous key(s), comma-separated, still accepted for decryption until
    # `python -m scripts.rotate_mfa_key` has re-encrypted every secret with the new key.
    mfa_encryption_key_previous: SecretStr = SecretStr("")
    mfa_issuer: str = "MediDesk AI"
    # Security keys / passkeys (WebAuthn). RP ID = the host name staff use (e.g.
    # "opd.hospital.lan"); origins = comma-separated full origins (e.g. "https://opd.hospital.lan").
    # Empty = derived from PUBLIC_BASE_URL, else localhost / http://localhost:5173 (dev).
    webauthn_rp_id: str = ""
    webauthn_origins: str = ""
    webauthn_rp_name: str = "MediDesk AI"
    # Approval needs a TOTP check within this many minutes when the approver has MFA.
    approval_mfa_minutes: int = 10

    # Comma-separated list, e.g. "http://localhost:5173,https://clinic.example".
    allowed_origins: str = "http://localhost:5173"
    log_level: str = "INFO"
    demo_mode: bool = True
    # Demo only (DEMO_MODE=true, never production): one-click sign-in as a demo account and a
    # "Try a demo visit" kiosk button. Works only inside the Facility named below. Off unless
    # explicitly switched on, and by default only for requests from this computer (loopback).
    demo_quick_access: bool = False
    demo_quick_access_loopback_only: bool = True
    demo_clinic_name: str = "Demo City Hospital (synthetic)"

    # Staff sessions (server-side; cookie holds an opaque token).
    session_cookie_name: str = "medidesk_session"
    session_idle_minutes: int = 30
    session_absolute_hours: int = 8
    # Approval needs a sign-in (or re-authentication) within this window.
    approval_reauth_minutes: int = 120
    # Secure cookies need HTTPS; forced on in production.
    cookie_secure: bool = False
    login_max_failures: int = 5
    login_lockout_minutes: int = 15

    # Patient intake
    intake_code_ttl_minutes: int = 120
    phone_idle_minutes: int = 10
    max_identity_attempts: int = 5
    # Failed /intake/start attempts (wrong code or year) allowed per client address.
    intake_start_max_failures: int = 20
    intake_start_window_minutes: int = 10

    # Address patient phones open from the QR code (must be reachable from hospital Wi-Fi),
    # e.g. "https://opd.hospital.lan". Empty = the address the staff browser uses.
    public_base_url: str = ""

    # Optional TTF font with Devanagari glyphs for PDFs (e.g. Noto Sans Devanagari).
    pdf_unicode_font_path: str = ""

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def _refuse_unsafe_production_config(self) -> "Settings":
        if not self.is_production:
            return self

        problems = []
        secret = self.session_secret.get_secret_value()
        if secret == PLACEHOLDER_SECRET or len(secret) < MIN_SECRET_LENGTH:
            problems.append(
                f"SESSION_SECRET must be a random value of at least {MIN_SECRET_LENGTH} characters"
            )
        if self.demo_mode:
            problems.append("DEMO_MODE must be false")
        if self.ai_provider == "mock":
            problems.append("AI_PROVIDER must not be 'mock'")
        if "*" in self.cors_origins:
            problems.append("ALLOWED_ORIGINS must not contain '*'")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true (HTTPS only)")
        if self.ai_provider == "anthropic" and not self.ai_allow_outside_india:
            problems.append(
                "AI_PROVIDER 'anthropic' processes data outside India; use 'anthropic_bedrock' "
                "or set AI_ALLOW_OUTSIDE_INDIA=true only if the hospital's DPA allows it"
            )
        # The container entrypoint runs migrations with MIGRATION_DATABASE_URL and removes it
        # before starting the server, so it is normally empty here; when present it must not
        # be the same login as the data-only runtime login.
        if self.migration_database_url and _db_user(self.migration_database_url) == _db_user(
            self.database_url
        ):
            problems.append(
                "MIGRATION_DATABASE_URL must use the schema-owner login, different from the "
                "data-only login in DATABASE_URL (see docs/deployment.md)"
            )
        if self.ai_provider in ("anthropic", "anthropic_bedrock") and not self.ai_worker_enabled:
            problems.append(
                "AI_WORKER_ENABLED must be true with a hosted AI provider (patients must never "
                "wait for the AI during submit)"
            )
        if not self.ai_allow_outside_india:
            if self.ai_base_url:
                problems.append(
                    "AI_BASE_URL is set (custom AI endpoint) without AI_ALLOW_OUTSIDE_INDIA"
                )
            if self.ai_provider == "anthropic_bedrock":
                region = os.environ.get("AWS_REGION", "ap-south-1").lower()
                if region not in ("ap-south-1", "ap-south-2"):
                    problems.append("AWS_REGION must be ap-south-1 or ap-south-2 (India)")
                if self.ai_model and not self.ai_model.startswith("in."):
                    problems.append("AI_MODEL must be an India-only Bedrock profile ('in.…')")
        if self.stt_provider == "mock":
            problems.append("STT_PROVIDER must not be 'mock'")
        if len(self.mfa_encryption_key.get_secret_value()) < 32:
            problems.append("MFA_ENCRYPTION_KEY must be set (Fernet key)")
        if problems:
            raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self


def _db_user(url: str) -> str:
    """User name part of a database URL (empty if none)."""
    from sqlalchemy.engine import make_url

    try:
        return make_url(url).username or ""
    except Exception:  # malformed URL: treat as no user
        return ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
