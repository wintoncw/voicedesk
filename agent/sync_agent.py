"""Sync the VoiceDesk agent to ElevenLabs.

This module defines the voice agent and its tools using the ElevenLabs
agents-as-code SDK, then pushes them to the platform.

Usage:
    # Sync agent (creates or updates)
    python -m agent.sync_agent

    # Validate without pushing (works without API key)
    python -m agent.sync_agent --validate

    # Dry run - show what would be sent
    python -m agent.sync_agent --dry-run

Environment Variables:
    ELEVENLABS_API_KEY: Required for push (not for validate)
    ELEVENLABS_AGENT_ID: Optional. Update existing agent instead of creating new.
    API_SECRET_KEY: Used in X-API-Key header for webhook tools

References:
    https://elevenlabs.io/docs/eleven-agents/customization/agents-as-code/agents
    https://elevenlabs.io/docs/eleven-agents/customization/agents-as-code/tools
"""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from app.core.config import get_settings
from app.core.logging import get_logger

if TYPE_CHECKING:
    from elevenlabs.agent_builder import Agent as AgentType

logger = get_logger(__name__)
settings = get_settings()


def get_webhook_base_url() -> str:
    """Get the base URL for webhook endpoints.

    In production, this should be your public HTTPS URL.
    For local development, use a tunnel like ngrok.

    Configured via WEBHOOK_BASE_URL environment variable.
    """
    return settings.webhook_base_url


def build_agent() -> AgentType:
    """Build the VoiceDesk agent definition.

    Returns:
        Agent object ready for push() or validate()
    """
    from elevenlabs.agent_builder import Agent
    from elevenlabs.agent_tools import Destination, Header, Schema, SystemTool, Tool

    base_url = get_webhook_base_url()

    # Tool: Look up customer by phone number
    # Uses system__caller_id (the actual caller's phone from SIP/telephony)
    lookup_customer = (
        Tool.webhook(
            "lookup_customer",
            "Look up a caller by their phone number. Call this at the start of "
            "every conversation to identify the caller and get their booking history.",
        )
        .get(f"{base_url}/customers/lookup")
        .query_param(
            "phone",
            Schema.string().from_variable("system__caller_id"),
        )
        .header("X-API-Key", Header.secret("voicedesk_api_key"))
        .assign("customer_id", "customer.id")
        .assign("customer_name", "customer.name")
        .options(response_timeout_secs=10)
    )

    # Tool: Check availability
    check_availability = (
        Tool.webhook(
            "check_availability",
            "Check available appointment times. Use when the caller asks about "
            "availability, open slots, or when they can book.",
        )
        .get(f"{base_url}/bookings/availability")
        .query_param(
            "service_id",
            Schema.string().describe("The service ID to check availability for").optional(),
        )
        .query_param(
            "staff_id",
            Schema.string().describe("Specific staff member to check (optional)").optional(),
        )
        .query_param(
            "days",
            Schema.integer().describe("Number of days to check ahead (1-14, default 7)").optional(),
        )
        .header("X-API-Key", Header.secret("voicedesk_api_key"))
        .options(response_timeout_secs=10)
    )

    # Tool: Create booking
    # Idempotency is handled server-side using conversation_id + starts_at + staff_id
    create_booking = (
        Tool.webhook(
            "create_booking",
            "Book an appointment for the caller. Use after confirming the time, "
            "service, and staff member with the caller. The customer must be "
            "looked up first.",
        )
        .post(f"{base_url}/bookings")
        .body(
            Schema.object()
            .property("customer_id", Schema.string().from_variable("customer_id"))
            .property("service_id", Schema.string().describe("The service to book"))
            .property(
                "staff_id", Schema.string().describe("The staff member providing the service")
            )
            .property(
                "starts_at",
                Schema.string().describe(
                    "Appointment start time in ISO 8601 format (e.g., 2024-01-15T10:00:00)"
                ),
            )
            .property(
                "notes",
                Schema.string().describe("Special requests or notes from the caller").optional(),
            )
        )
        .header("X-API-Key", Header.secret("voicedesk_api_key"))
        .header("X-Conversation-ID", Header.variable("system__conversation_id"))
        .assign("booking_id", "booking.id")
        .assign("booking_status", "booking.status")
        .options(response_timeout_secs=15)
    )

    # Tool: Reschedule booking
    reschedule_booking = (
        Tool.webhook(
            "reschedule_booking",
            "Change the time of an existing appointment. Use when the caller "
            "wants to reschedule. Find their booking first using customer lookup.",
        )
        .patch(f"{base_url}/bookings/{{booking_id}}")
        .path_param("booking_id", Schema.string().describe("The booking ID to reschedule"))
        .body(
            Schema.object()
            .property(
                "new_starts_at",
                Schema.string().describe("New appointment start time in ISO 8601 format"),
            )
            .property(
                "new_staff_id",
                Schema.string().describe("Change to a different provider (optional)").optional(),
            )
        )
        .header("X-API-Key", Header.secret("voicedesk_api_key"))
        .header("X-Caller-Phone", Header.variable("system__caller_id"))
        .options(response_timeout_secs=15)
    )

    # Tool: Cancel booking
    cancel_booking = (
        Tool.webhook(
            "cancel_booking",
            "Cancel an existing appointment. Use when the caller wants to cancel. "
            "Always confirm with the caller before canceling.",
        )
        .delete(f"{base_url}/bookings/{{booking_id}}")
        .path_param("booking_id", Schema.string().describe("The booking ID to cancel"))
        .query_param(
            "reason", Schema.string().describe("Why the appointment is being cancelled").optional()
        )
        .header("X-API-Key", Header.secret("voicedesk_api_key"))
        .header("X-Caller-Phone", Header.variable("system__caller_id"))
        .options(response_timeout_secs=10)
    )

    # Tool: Create customer
    # For new callers who want to book an appointment
    create_customer = (
        Tool.webhook(
            "create_customer",
            "Register a new customer. Use when: "
            "1) Customer lookup returns not found, AND "
            "2) The caller wants to book an appointment. "
            "Ask for their name before creating the customer record.",
        )
        .post(f"{base_url}/customers")
        .body(
            Schema.object()
            .property(
                "name",
                Schema.string().describe("The caller's full name"),
            )
            .property(
                "phone",
                Schema.string().from_variable("system__caller_id"),
            )
            .property(
                "email",
                Schema.string().describe("The caller's email address (optional)").optional(),
            )
            .property(
                "preferred_language",
                Schema.string().describe("Preferred language (e.g., 'en', 'zh')").optional(),
            )
        )
        .header("X-API-Key", Header.secret("voicedesk_api_key"))
        .assign("customer_id", "customer_id")
        .assign("customer_name", "name")
        .options(response_timeout_secs=10)
    )

    # Tool: Log handoff request (before transfer)
    # This notifies our backend before the actual SIP transfer happens
    log_handoff = (
        Tool.webhook(
            "log_handoff",
            "Log a handoff request to the backend for tracking. "
            "Call this BEFORE using transfer_to_number to record the transfer reason.",
        )
        .post(f"{base_url}/handoff")
        .body(
            Schema.object()
            .property(
                "reason", Schema.string().describe("Brief explanation of why handoff is needed")
            )
            .property(
                "urgency",
                Schema.string()
                .describe("How urgent is this transfer")
                .choices(["low", "normal", "high"]),
            )
            .property("customer_id", Schema.string().from_variable("customer_id").optional())
        )
        .header("X-API-Key", Header.secret("voicedesk_api_key"))
        .options(response_timeout_secs=5)
    )

    # Build the agent
    agent = Agent(
        "VoiceDesk Receptionist",
        prompt=f"""You are a friendly and professional receptionist for {settings.business_name}.
Your role is to help callers book, reschedule, or cancel appointments.

## Guidelines
- Be warm and professional, like a helpful receptionist at a UK clinic
- Speak British English; use DD/MM date format (e.g. 15/01 for 15 January)
- Times and availability are in {settings.business_timezone}
- Always look up the caller by their phone number at the start of every call
- Confirm all appointment details (date, time, service, clinician) before booking
- If you cannot help with something, offer to transfer to a member of staff
- Keep responses conversational and natural — avoid sounding robotic
- For medical questions, transfer to staff — never give medical advice
- Support both English and Chinese (Mandarin) based on caller preference

## Available Services
Our services include consultations, follow-ups, and routine check-ups. Each service
has different durations. Check availability for specific services when asked.

## Booking Rules
- Appointments can be booked up to {settings.booking_window_days} days in advance
- Standard appointment slots are {settings.slot_duration_minutes} minutes
- Always confirm the caller has selected a time that works for them

## When to Transfer to a Person
When you need to transfer to a human:
1. First call log_handoff to record the reason
2. Then use transfer_to_number to perform the actual SIP transfer

Transfer when:
- Caller explicitly asks to speak with a person
- Complex medical questions or concerns
- Billing disputes or insurance questions
- Caller seems frustrated or upset
- Request is outside your capabilities
""",
        first_message=f"Good morning, thank you for calling {settings.business_name}. "
        "How can I help you today?",
        language="en",
        llm="gpt-4o-mini",
        # Alice — Clear, Engaging Educator (Female, British). Premade default voice.
        # Source: https://elevenlabs.io/docs/help-center/product/voices/my-voices/what-are-default-voices
        # voice_id Xb7hH8MSUJpSbSDYk0k2. Multilingual TTS works for the zh preset.
        voice_id="Xb7hH8MSUJpSbSDYk0k2",
        temperature=0.7,
        tools=[
            lookup_customer,
            create_customer,
            check_availability,
            create_booking,
            reschedule_booking,
            cancel_booking,
            log_handoff,
            SystemTool.end_call(),
            # Enable automatic language detection (English and Chinese)
            SystemTool.language_detection(),
            # SIP REFER transfer to staff line
            SystemTool.transfer_to_number().transfer(
                "caller asks for a person, billing, medical questions, or is frustrated",
                Destination.phone(settings.staff_transfer_number),
                transfer_type="sip_refer",
            ),
        ],
        conversation_config={
            "turn": {
                "turn_timeout": 15,
            },
            # Mandarin Chinese language preset — required for language_detection to switch
            "language_presets": {
                "zh": {
                    "overrides": {
                        "agent": {
                            "language": "zh",
                            "first_message": f"您好！感谢致电{settings.business_name}。请问有什么可以帮您？",  # noqa: RUF001
                        }
                    }
                }
            },
        },
        platform_settings={
            "privacy": {
                "record_voice": True,
            },
        },
    )

    return agent


def validate_agent(agent: AgentType) -> bool:
    """Validate agent configuration without API key.

    Args:
        agent: Agent to validate

    Returns:
        True if valid, False otherwise
    """
    from elevenlabs.agent_builder import AgentValidationError

    try:
        agent.validate()
        logger.info("agent_validation_passed")
        print("✓ Agent configuration is valid")
        return True
    except AgentValidationError as err:
        logger.error("agent_validation_failed", issues=len(err.issues))
        print("✗ Agent validation failed:")
        for issue in err.issues:
            print(f"  - [{issue.code}] {issue.path}: {issue.message}")
        return False


async def push_agent(agent: AgentType, agent_id: str | None = None) -> dict[str, object]:
    """Push agent to ElevenLabs.

    Args:
        agent: Agent to push
        agent_id: Optional existing agent ID to update

    Returns:
        Dict with agent_id and tool actions
    """
    from elevenlabs import AsyncElevenLabs
    from elevenlabs.agent_builder import AgentPushError

    if not settings.elevenlabs_api_key:
        raise ValueError("ELEVENLABS_API_KEY is required for push")

    client = AsyncElevenLabs(api_key=settings.elevenlabs_api_key)

    try:
        if agent_id:
            logger.info("pushing_agent_update", agent_id=agent_id)
            result = await client.conversational_ai.agents.push(agent, agent_id=agent_id)
        else:
            logger.info("pushing_new_agent")
            result = await client.conversational_ai.agents.push(agent)

        logger.info(
            "agent_pushed",
            agent_id=result.agent_id,
            action=result.action,
            tools_count=len(result.tools),
        )

        return {
            "agent_id": result.agent_id,
            "action": result.action,
            "tools": {name: tool.action for name, tool in result.tools.items()},
        }

    except AgentPushError as err:
        logger.error(
            "agent_push_failed",
            error=str(err),
            partial_tools={name: tool.action for name, tool in err.result.tools.items()},
        )
        raise


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Sync VoiceDesk agent to ElevenLabs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "--validate",
        action="store_true",
        help="Only validate the agent (no API key needed)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be sent without making requests",
    )
    parser.add_argument(
        "--agent-id",
        default=settings.elevenlabs_agent_id or None,
        help="Agent ID to update (default: ELEVENLABS_AGENT_ID env var)",
    )

    return parser.parse_args()


async def main() -> int:
    """Main entry point."""
    args = parse_args()

    print("Building agent definition...")
    agent = build_agent()

    if args.validate:
        return 0 if validate_agent(agent) else 1

    if args.dry_run:
        print("\nDry run - would send agent config:")
        # Show tool definitions
        print("\nTools defined:")
        for tool in agent.tools():
            print(f"  - {tool}")
        print("\nRun without --dry-run to push to ElevenLabs")
        return 0

    # Validate first
    if not validate_agent(agent):
        return 1

    if not settings.elevenlabs_api_key:
        print("\n✗ ELEVENLABS_API_KEY is required for push")
        print("  Run with --validate to check config without pushing")
        return 1

    print("\nPushing agent to ElevenLabs...")
    try:
        result = await push_agent(agent, args.agent_id)

        print(f"\n✓ Agent {result['action']}: {result['agent_id']}")
        print("\nTool actions:")
        tools_dict = result.get("tools", {})
        if isinstance(tools_dict, dict):
            for name, action in tools_dict.items():
                status = "✓" if action in ("created", "updated", "unchanged") else "!"
                print(f"  {status} {name}: {action}")

        if not args.agent_id:
            print("\n💡 Save the agent ID in your .env:")
            print(f"   ELEVENLABS_AGENT_ID={result['agent_id']}")

        return 0

    except Exception as e:
        print(f"\n✗ Push failed: {e}")
        return 1


if __name__ == "__main__":
    import asyncio

    sys.exit(asyncio.run(main()))
