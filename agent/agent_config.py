"""ElevenLabs Agent configuration as code.

This module defines the voice agent and its tools programmatically,
allowing version control and idempotent deployment.

Telephony:
    VoiceDesk uses ElevenLabs' SIP trunk support for telephony integration.
    The primary path is Zadarma -> ElevenLabs SIP, but any SIP provider works.
    See docs/telephony-zadarma.md for setup instructions.

TODO: Implement when the ElevenLabs SDK agent creation API is confirmed.
See: https://elevenlabs.io/docs/conversational-ai/
See: https://elevenlabs.io/docs/eleven-agents/phone-numbers/sip-trunking/

Current SDK version: elevenlabs >= 1.17.0
"""

from dataclasses import dataclass, field
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()


@dataclass
class ToolDefinition:
    """Definition of a tool the agent can call."""

    name: str
    description: str
    endpoint: str
    method: str = "POST"
    parameters: dict[str, Any] = field(default_factory=dict)


# Tool definitions for the booking system
AGENT_TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        name="check_availability",
        description=(
            "Check available appointment times. Use when the caller asks about availability, "
            "open slots, or when to book. Returns available time slots for the next 7 days."
        ),
        endpoint="/bookings/availability",
        method="GET",
        parameters={
            "service_id": {"type": "string", "description": "Service ID to check availability for"},
            "staff_id": {"type": "string", "description": "Specific staff member (optional)"},
            "days": {"type": "integer", "description": "Number of days to check (1-14)"},
        },
    ),
    ToolDefinition(
        name="create_booking",
        description=(
            "Book an appointment for the caller. Use after confirming the time, service, "
            "and staff member with the caller. Requires customer_id from lookup."
        ),
        endpoint="/bookings",
        method="POST",
        parameters={
            "customer_id": {"type": "string", "required": True},
            "service_id": {"type": "string", "required": True},
            "staff_id": {"type": "string", "required": True},
            "starts_at": {"type": "string", "format": "datetime", "required": True},
            "notes": {"type": "string", "description": "Special requests or notes"},
        },
    ),
    ToolDefinition(
        name="reschedule_booking",
        description=(
            "Change the time of an existing appointment. Use when the caller wants to "
            "reschedule. Find their booking first using customer lookup."
        ),
        endpoint="/bookings/{booking_id}",
        method="PATCH",
        parameters={
            "booking_id": {"type": "string", "required": True, "in": "path"},
            "new_starts_at": {"type": "string", "format": "datetime", "required": True},
            "new_staff_id": {"type": "string", "description": "Change provider (optional)"},
        },
    ),
    ToolDefinition(
        name="cancel_booking",
        description=(
            "Cancel an existing appointment. Use when the caller wants to cancel. "
            "Confirm the cancellation before proceeding."
        ),
        endpoint="/bookings/{booking_id}",
        method="DELETE",
        parameters={
            "booking_id": {"type": "string", "required": True, "in": "path"},
            "reason": {"type": "string", "description": "Cancellation reason"},
        },
    ),
    ToolDefinition(
        name="lookup_customer",
        description=(
            "Look up caller by phone number. Call this at the start of every conversation "
            "to identify the caller and get their booking history."
        ),
        endpoint="/customers/lookup",
        method="GET",
        parameters={
            "phone": {"type": "string", "required": True, "description": "Caller's phone number"},
        },
    ),
    ToolDefinition(
        name="request_handoff",
        description=(
            "Transfer to a human staff member. Use when: 1) caller explicitly asks, "
            "2) you cannot help with the request, 3) caller seems frustrated, "
            "4) complex medical/billing questions."
        ),
        endpoint="/handoff",
        method="POST",
        parameters={
            "reason": {"type": "string", "description": "Why handoff is needed"},
            "urgency": {"type": "string", "enum": ["low", "normal", "high"]},
        },
    ),
]


SYSTEM_PROMPT = """You are a friendly and professional receptionist for {business_name}.
Your role is to help callers book, reschedule, or cancel appointments.

Guidelines:
- Be warm and professional, like a helpful receptionist
- Always look up the caller by their phone number at the start
- Confirm appointment details before booking
- If you can't help, offer to transfer to a staff member
- Keep responses conversational and natural
- For medical questions, transfer to staff - don't give advice
- Support both English and Chinese (Mandarin) based on caller preference

Available services and their typical durations will be provided in context.
"""


@dataclass
class AgentConfig:
    """Configuration for the ElevenLabs voice agent."""

    name: str = "VoiceDesk Receptionist"
    voice_id: str = ""  # TODO: Set voice ID from ElevenLabs
    model: str = "eleven_turbo_v2_5"
    language: str = "en"
    system_prompt: str = ""
    tools: list[ToolDefinition] = field(default_factory=list)

    # Webhook configuration
    tool_webhook_url: str = ""
    post_call_webhook_url: str = ""
    webhook_secret: str = ""

    def __post_init__(self) -> None:
        self.system_prompt = SYSTEM_PROMPT.format(business_name=settings.business_name)
        self.tools = AGENT_TOOLS
        self.webhook_secret = settings.elevenlabs_webhook_secret


def get_agent_config() -> AgentConfig:
    """Get the agent configuration."""
    return AgentConfig()


async def sync_agent() -> str:
    """Sync the agent configuration to ElevenLabs.

    This function is idempotent - it creates or updates the agent
    to match the configuration defined in code.

    Returns:
        Agent ID

    TODO: Implement using the ElevenLabs SDK.

    The ElevenLabs Python SDK (elevenlabs >= 1.17.0) provides:
    - elevenlabs.ElevenLabs client
    - Agent/conversation management endpoints

    Example structure (verify against current SDK):
    ```python
    from elevenlabs import ElevenLabs

    client = ElevenLabs(api_key=settings.elevenlabs_api_key)

    # Check if agent exists
    if settings.elevenlabs_agent_id:
        # Update existing agent
        agent = client.conversational_ai.update_agent(
            agent_id=settings.elevenlabs_agent_id,
            name=config.name,
            ...
        )
    else:
        # Create new agent
        agent = client.conversational_ai.create_agent(
            name=config.name,
            ...
        )
    ```

    See: https://elevenlabs.io/docs/conversational-ai/
    See: https://github.com/elevenlabs/elevenlabs-python
    """
    config = get_agent_config()

    logger.info(
        "sync_agent_placeholder",
        agent_name=config.name,
        tools_count=len(config.tools),
    )

    # TODO: Implement actual sync
    # 1. Initialize ElevenLabs client
    # 2. Create or update agent with system prompt
    # 3. Register tool webhooks with authentication
    # 4. Configure post-call webhook
    # 5. Register SIP trunk phone number (see agent/register_sip_number.py)
    # 6. Return agent ID
    #
    # Note: Phone number registration is separate via register_sip_number.py
    # which supports any SIP provider (Zadarma, Twilio, etc.)

    return settings.elevenlabs_agent_id or "placeholder-agent-id"


async def register_tools(agent_id: str) -> None:
    """Register webhook tools with the agent.

    TODO: Implement tool registration.

    Each tool needs:
    - Webhook URL pointing to our API
    - Authentication headers (X-API-Key)
    - JSON schema for parameters
    - Description for the LLM
    """
    config = get_agent_config()

    for tool in config.tools:
        logger.info(
            "register_tool_placeholder",
            agent_id=agent_id,
            tool_name=tool.name,
            endpoint=tool.endpoint,
        )

    # TODO: Call ElevenLabs API to register tools


if __name__ == "__main__":
    import asyncio

    async def main() -> None:
        agent_id = await sync_agent()
        print(f"Agent synced: {agent_id}")
        await register_tools(agent_id)

    asyncio.run(main())
