"""Application configuration using Pydantic settings."""

from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Default/placeholder values that must be changed in production
DEFAULT_API_KEY = "change-me-in-production"
MIN_SECRET_LENGTH = 32
PLACEHOLDER_TRANSFER_NUMBER = "+15551234567"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Application
    app_name: str = "VoiceDesk"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    log_level: str = "INFO"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # Database
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "voicedesk"
    postgres_password: str = "voicedesk"
    postgres_db: str = "voicedesk"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Construct async database URL."""
        return str(
            PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.postgres_user,
                password=self.postgres_password,
                host=self.postgres_host,
                port=self.postgres_port,
                path=self.postgres_db,
            )
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sync_database_url(self) -> str:
        """Construct sync database URL for Alembic migrations."""
        return str(
            PostgresDsn.build(
                scheme="postgresql+psycopg2",
                username=self.postgres_user,
                password=self.postgres_password,
                host=self.postgres_host,
                port=self.postgres_port,
                path=self.postgres_db,
            )
        )

    # Security
    api_secret_key: str = "change-me-in-production"
    admin_api_key: str = ""  # Separate key for admin endpoints (falls back to api_secret_key)

    # ElevenLabs
    elevenlabs_api_key: str = ""
    elevenlabs_agent_id: str = ""
    elevenlabs_webhook_secret: str = ""

    # Webhook configuration (for ElevenLabs tool callbacks)
    webhook_base_url: str = "http://localhost:8000"  # Override in production

    # SIP Trunk / Telephony (provider-agnostic)
    # Primary provider is Zadarma with SIP forwarding to ElevenLabs
    sip_phone_number: str = ""  # E.164 format, e.g., +14155551234
    sip_phone_label: str = ""  # Human-readable label for the number
    sip_inbound_allowed_ips: str = ""  # Comma-separated CIDR blocks (optional)
    staff_transfer_number: str = PLACEHOLDER_TRANSFER_NUMBER  # Staff line for SIP REFER

    # Zadarma-specific (for outbound calls via ElevenLabs)
    zadarma_pbx_extension: str = ""  # e.g., "123456-100"
    zadarma_pbx_password: str = ""  # PBX extension password

    # Twilio (optional alternative provider)
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""

    # Business settings
    business_name: str = "VoiceDesk Demo Clinic"
    business_timezone: str = "America/Los_Angeles"
    slot_duration_minutes: int = 30
    booking_window_days: int = 14
    # ISO 3166-1 alpha-2 region for parsing local phone numbers (e.g. US, HK, GB)
    default_phone_region: str = "US"

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        """Ensure secure secrets are configured in production.

        In non-development environments, rejects:
        - Default API key
        - API key shorter than 32 characters
        - Empty webhook secret (if ElevenLabs integration is configured)
        - Placeholder staff transfer number
        """
        if self.app_env == "development":
            return self

        errors: list[str] = []

        # Check API key is not default
        if self.api_secret_key == DEFAULT_API_KEY:
            errors.append(
                f"API_SECRET_KEY must be changed from default in {self.app_env} environment"
            )

        # Check API key minimum length
        if len(self.api_secret_key) < MIN_SECRET_LENGTH:
            errors.append(
                f"API_SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters "
                f"in {self.app_env} environment"
            )

        # Check webhook secret if ElevenLabs is configured
        if self.elevenlabs_api_key and not self.elevenlabs_webhook_secret:
            errors.append(
                "ELEVENLABS_WEBHOOK_SECRET must be set when ELEVENLABS_API_KEY is configured "
                f"in {self.app_env} environment"
            )

        # Refuse placeholder transfer number in production
        if (
            not self.staff_transfer_number
            or self.staff_transfer_number == PLACEHOLDER_TRANSFER_NUMBER
            or self.staff_transfer_number.startswith("+1555")
        ):
            errors.append(
                "STAFF_TRANSFER_NUMBER must be set to a real phone number "
                f"(not a +1555 placeholder) in {self.app_env} environment"
            )

        if errors:
            # Raise a plain ValueError listing only field names, NOT their values
            # to prevent accidentally logging secrets on startup failure
            raise ValueError(
                f"Security configuration errors in {self.app_env}:\n- " + "\n- ".join(errors)
            ) from None

        return self


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
