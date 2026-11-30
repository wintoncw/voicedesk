"""Tests for Settings validation."""

import pytest
from pydantic import ValidationError

from app.core.config import PLACEHOLDER_TRANSFER_NUMBER, Settings


class TestProductionSecrets:
    """Production settings must refuse insecure defaults."""

    def test_default_api_key_rejected(self) -> None:
        with pytest.raises((ValueError, ValidationError)):
            Settings(
                app_env="production",
                api_secret_key="change-me-in-production",
                staff_transfer_number="+14155551212",
            )

    def test_placeholder_transfer_number_rejected(self) -> None:
        with pytest.raises((ValueError, ValidationError)) as exc:
            Settings(
                app_env="production",
                api_secret_key="a" * 40,
                staff_transfer_number=PLACEHOLDER_TRANSFER_NUMBER,
            )
        assert "STAFF_TRANSFER_NUMBER" in str(exc.value)

    def test_1555_placeholder_rejected(self) -> None:
        with pytest.raises((ValueError, ValidationError)):
            Settings(
                app_env="production",
                api_secret_key="a" * 40,
                staff_transfer_number="+15559999999",
            )

    def test_valid_production_settings_accepted(self) -> None:
        settings = Settings(
            app_env="production",
            api_secret_key="a" * 40,
            staff_transfer_number="+14155551212",
        )
        assert settings.staff_transfer_number == "+14155551212"

    def test_startup_error_hides_secret_values(self) -> None:
        """Failed validation must not echo secret field values."""
        marker = "SUPER_SECRET_WEBHOOK_MARKER_XYZ"
        with pytest.raises((ValueError, ValidationError)) as exc:
            Settings(
                app_env="production",
                api_secret_key="short",  # too short → fails
                elevenlabs_api_key="sk_test",
                elevenlabs_webhook_secret=marker,
                staff_transfer_number="+14155551212",
            )
        assert marker not in str(exc.value)
