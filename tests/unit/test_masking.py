"""Tests for data masking utilities."""

from app.core.masking import mask_email, mask_phone


class TestPhoneMasking:
    """Tests for phone number masking."""

    def test_mask_e164_phone(self) -> None:
        """Test masking E.164 format phone number."""
        # +14155551234 is 12 chars: +1 (2) + 415555 (6) + 1234 (4)
        # We keep first 2 and last 4, mask middle 6
        assert mask_phone("+14155551234") == "+1******1234"

    def test_mask_formatted_phone(self) -> None:
        """Test masking formatted phone number."""
        result = mask_phone("415-555-1234")
        assert result.endswith("1234")
        assert "*" in result

    def test_mask_short_phone(self) -> None:
        """Test masking short phone number."""
        assert mask_phone("1234") == "1234"

    def test_mask_none_phone(self) -> None:
        """Test masking None phone."""
        assert mask_phone(None) == "<none>"

    def test_mask_empty_phone(self) -> None:
        """Test masking empty phone."""
        assert mask_phone("") == "<none>"


class TestEmailMasking:
    """Tests for email masking."""

    def test_mask_normal_email(self) -> None:
        """Test masking normal email."""
        assert mask_email("user@example.com") == "u***@example.com"

    def test_mask_long_local(self) -> None:
        """Test masking email with long local part."""
        assert mask_email("longusername@example.com") == "l***********@example.com"

    def test_mask_single_char_local(self) -> None:
        """Test masking email with single character local."""
        assert mask_email("a@example.com") == "a@example.com"

    def test_mask_none_email(self) -> None:
        """Test masking None email."""
        assert mask_email(None) == "<none>"

    def test_mask_invalid_email(self) -> None:
        """Test masking invalid email (no @)."""
        assert mask_email("notanemail") == "n***"
