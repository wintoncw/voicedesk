"""Utilities for masking sensitive data in logs."""

import re


def mask_phone(phone: str | None) -> str:
    """Mask a phone number for logging, keeping only last 4 digits.

    Examples:
        "+14155551234" -> "+1*******1234"
        "415-555-1234" -> "***-***-1234"
        None -> "<none>"
    """
    if not phone:
        return "<none>"

    # For E.164 format (+1234567890)
    if phone.startswith("+") and len(phone) > 6:
        return phone[:2] + "*" * (len(phone) - 6) + phone[-4:]

    # For other formats, just show last 4
    if len(phone) > 4:
        # Preserve any formatting characters in the masked portion
        masked = re.sub(r"\d", "*", phone[:-4]) + phone[-4:]
        return masked

    return phone


def mask_email(email: str | None) -> str:
    """Mask an email address for logging.

    Examples:
        "user@example.com" -> "u***@example.com"
        None -> "<none>"
    """
    if not email:
        return "<none>"

    if "@" not in email:
        return email[:1] + "***" if len(email) > 1 else email

    local, domain = email.rsplit("@", 1)
    masked_local = local[0] + "*" * (len(local) - 1) if len(local) > 1 else local
    return f"{masked_local}@{domain}"
