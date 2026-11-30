"""Register a SIP trunk phone number with ElevenLabs.

This script registers a phone number (e.g., from Zadarma) as a SIP trunk
in ElevenLabs, enabling inbound and outbound calls through the AI agent.

Usage:
    # Set environment variables first (see .env.example)
    python -m agent.register_sip_number

    # Or with explicit parameters
    python -m agent.register_sip_number --phone=+442079460000 --label="My Number"

Environment Variables:
    ELEVENLABS_API_KEY: Required. ElevenLabs API key.
    SIP_PHONE_NUMBER: Phone number in E.164 format (e.g., +442079460000)
    SIP_PHONE_LABEL: Human-readable label for the number
    SIP_INBOUND_ALLOWED_IPS: Comma-separated CIDR blocks for IP allowlisting
    ZADARMA_PBX_EXTENSION: PBX extension for outbound calls (e.g., 123456-100)
    ZADARMA_PBX_PASSWORD: PBX extension password
    ELEVENLABS_AGENT_ID: Optional. Agent ID to assign the number to.

API Reference:
    https://elevenlabs.io/docs/api-reference/phone-numbers/create
"""

import argparse
import sys
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()

ELEVENLABS_API_BASE = "https://api.elevenlabs.io/v1"


def build_sip_trunk_payload(
    phone_number: str,
    label: str,
    agent_id: str | None = None,
    allowed_ips: list[str] | None = None,
    outbound_address: str | None = None,
    outbound_username: str | None = None,
    outbound_password: str | None = None,
) -> dict[str, Any]:
    """Build the API payload for SIP trunk registration.

    Args:
        phone_number: Phone number in E.164 format
        label: Human-readable label
        agent_id: Optional agent ID to assign
        allowed_ips: Optional list of CIDR blocks for IP allowlisting
        outbound_address: SIP server for outbound calls (e.g., pbx.zadarma.com)
        outbound_username: SIP authentication username
        outbound_password: SIP authentication password

    Returns:
        API request payload
    """
    payload: dict[str, Any] = {
        "provider": "sip_trunk",
        "phone_number": phone_number,
        "label": label,
        "inbound_trunk_config": {
            "media_encryption": "disabled",
        },
    }

    if agent_id:
        payload["agent_id"] = agent_id

    if allowed_ips:
        payload["inbound_trunk_config"]["allowed_addresses"] = allowed_ips

    if outbound_address:
        payload["outbound_trunk_config"] = {
            "address": outbound_address,
            "transport": "tcp",
            "media_encryption": "disabled",
        }

        if outbound_username and outbound_password:
            payload["outbound_trunk_config"]["credentials"] = {
                "username": outbound_username,
                "password": outbound_password,
            }

    return payload


async def register_sip_number(
    phone_number: str,
    label: str,
    agent_id: str | None = None,
    allowed_ips: list[str] | None = None,
    outbound_address: str | None = None,
    outbound_username: str | None = None,
    outbound_password: str | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Register a SIP trunk phone number with ElevenLabs.

    Args:
        phone_number: Phone number in E.164 format
        label: Human-readable label
        agent_id: Optional agent ID to assign
        allowed_ips: Optional list of CIDR blocks for IP allowlisting
        outbound_address: SIP server for outbound calls
        outbound_username: SIP authentication username
        outbound_password: SIP authentication password
        api_key: ElevenLabs API key (defaults to env var)

    Returns:
        API response with phone_number_id

    Raises:
        httpx.HTTPStatusError: If the API request fails
    """
    api_key = api_key or settings.elevenlabs_api_key

    if not api_key:
        raise ValueError("ELEVENLABS_API_KEY is required")

    payload = build_sip_trunk_payload(
        phone_number=phone_number,
        label=label,
        agent_id=agent_id,
        allowed_ips=allowed_ips,
        outbound_address=outbound_address,
        outbound_username=outbound_username,
        outbound_password=outbound_password,
    )

    logger.info(
        "registering_sip_number",
        phone_number=phone_number,
        label=label,
        has_outbound=bool(outbound_address),
        has_agent=bool(agent_id),
    )

    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{ELEVENLABS_API_BASE}/convai/phone-numbers",
            headers={
                "xi-api-key": api_key,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=30.0,
        )
        response.raise_for_status()

        result: dict[str, Any] = response.json()
        logger.info(
            "sip_number_registered",
            phone_number_id=result.get("phone_number_id"),
        )
        return result


async def get_phone_numbers(api_key: str | None = None) -> list[dict[str, Any]]:
    """List all registered phone numbers.

    Args:
        api_key: ElevenLabs API key (defaults to env var)

    Returns:
        List of phone number records
    """
    api_key = api_key or settings.elevenlabs_api_key

    if not api_key:
        raise ValueError("ELEVENLABS_API_KEY is required")

    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{ELEVENLABS_API_BASE}/convai/phone-numbers",
            headers={"xi-api-key": api_key},
            timeout=30.0,
        )
        response.raise_for_status()
        data: dict[str, Any] = response.json()
        numbers: list[dict[str, Any]] = data.get("phone_numbers", [])
        return numbers


async def delete_phone_number(phone_number_id: str, api_key: str | None = None) -> None:
    """Delete a registered phone number.

    Args:
        phone_number_id: ID of the phone number to delete
        api_key: ElevenLabs API key (defaults to env var)
    """
    api_key = api_key or settings.elevenlabs_api_key

    if not api_key:
        raise ValueError("ELEVENLABS_API_KEY is required")

    async with httpx.AsyncClient() as client:
        response = await client.delete(
            f"{ELEVENLABS_API_BASE}/convai/phone-numbers/{phone_number_id}",
            headers={"xi-api-key": api_key},
            timeout=30.0,
        )
        response.raise_for_status()
        logger.info("sip_number_deleted", phone_number_id=phone_number_id)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Register a SIP trunk phone number with ElevenLabs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Using environment variables
    python -m agent.register_sip_number

    # With explicit parameters
    python -m agent.register_sip_number --phone=+442079460000 --label="My Number"

    # With Zadarma outbound configuration
    python -m agent.register_sip_number \\
        --phone=+442079460000 \\
        --label="Zadarma VoiceDesk" \\
        --outbound-address=pbx.zadarma.com \\
        --outbound-username=123456-100 \\
        --outbound-password=secret

    # List existing numbers
    python -m agent.register_sip_number --list

    # Delete a number
    python -m agent.register_sip_number --delete=abc123
        """,
    )

    parser.add_argument(
        "--phone",
        default=settings.sip_phone_number,
        help="Phone number in E.164 format (default: SIP_PHONE_NUMBER env var)",
    )
    parser.add_argument(
        "--label",
        default=settings.sip_phone_label or "VoiceDesk SIP",
        help="Label for the phone number (default: SIP_PHONE_LABEL env var)",
    )
    parser.add_argument(
        "--agent-id",
        default=settings.elevenlabs_agent_id or None,
        help="Agent ID to assign (default: ELEVENLABS_AGENT_ID env var)",
    )
    parser.add_argument(
        "--allowed-ips",
        default=settings.sip_inbound_allowed_ips or None,
        help="Comma-separated CIDR blocks (default: SIP_INBOUND_ALLOWED_IPS env var)",
    )
    parser.add_argument(
        "--outbound-address",
        default="pbx.zadarma.com" if settings.zadarma_pbx_extension else None,
        help="SIP server for outbound calls (default: pbx.zadarma.com if Zadarma configured)",
    )
    parser.add_argument(
        "--outbound-username",
        default=settings.zadarma_pbx_extension or None,
        help="Outbound SIP username (default: ZADARMA_PBX_EXTENSION env var)",
    )
    parser.add_argument(
        "--outbound-password",
        default=settings.zadarma_pbx_password or None,
        help="Outbound SIP password (default: ZADARMA_PBX_PASSWORD env var)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List existing phone numbers instead of registering",
    )
    parser.add_argument(
        "--delete",
        metavar="ID",
        help="Delete a phone number by ID",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the payload without making the API call",
    )

    return parser.parse_args()


async def main() -> int:
    """Main entry point."""
    args = parse_args()

    if not settings.elevenlabs_api_key:
        logger.error("missing_api_key", message="ELEVENLABS_API_KEY is required")
        print("Error: ELEVENLABS_API_KEY environment variable is required", file=sys.stderr)
        return 1

    try:
        if args.list:
            numbers = await get_phone_numbers()
            if not numbers:
                print("No phone numbers registered.")
            else:
                print(f"{'ID':<30} {'Number':<20} {'Label':<30}")
                print("-" * 80)
                for num in numbers:
                    print(
                        f"{num.get('phone_number_id', 'N/A'):<30} "
                        f"{num.get('phone_number', 'N/A'):<20} "
                        f"{num.get('label', 'N/A'):<30}"
                    )
            return 0

        if args.delete:
            await delete_phone_number(args.delete)
            print(f"Deleted phone number: {args.delete}")
            return 0

        if not args.phone:
            logger.error("missing_phone", message="Phone number is required")
            print("Error: --phone or SIP_PHONE_NUMBER is required", file=sys.stderr)
            return 1

        allowed_ips = None
        if args.allowed_ips:
            allowed_ips = [ip.strip() for ip in args.allowed_ips.split(",")]

        if args.dry_run:
            import json

            payload = build_sip_trunk_payload(
                phone_number=args.phone,
                label=args.label,
                agent_id=args.agent_id,
                allowed_ips=allowed_ips,
                outbound_address=args.outbound_address,
                outbound_username=args.outbound_username,
                outbound_password="[REDACTED]" if args.outbound_password else None,
            )
            print("Dry run - would send:")
            print(json.dumps(payload, indent=2))
            return 0

        result = await register_sip_number(
            phone_number=args.phone,
            label=args.label,
            agent_id=args.agent_id,
            allowed_ips=allowed_ips,
            outbound_address=args.outbound_address,
            outbound_username=args.outbound_username,
            outbound_password=args.outbound_password,
        )

        print("Successfully registered phone number!")
        print(f"  Phone Number ID: {result.get('phone_number_id')}")
        print(f"  Number: {args.phone}")
        print(f"  Label: {args.label}")
        if args.agent_id:
            print(f"  Assigned to Agent: {args.agent_id}")

        print("\nNext steps:")
        print("  1. Configure call forwarding in your SIP provider (e.g., Zadarma)")
        print(f"  2. Forward calls to: {args.phone}@sip.rtc.elevenlabs.io:5060;transport=tcp")
        print("  3. Test by calling your phone number")

        return 0

    except httpx.HTTPStatusError as e:
        logger.error(
            "api_error",
            status_code=e.response.status_code,
            response=e.response.text,
        )
        print(f"API Error ({e.response.status_code}): {e.response.text}", file=sys.stderr)
        return 1
    except Exception as e:
        logger.exception("unexpected_error")
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    import asyncio

    sys.exit(asyncio.run(main()))
