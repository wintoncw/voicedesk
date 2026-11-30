"""Evaluation scenarios for voice agent testing.

Each scenario defines:
- A description of the caller situation
- Expected user messages (what caller might say)
- Expected agent behavior
- Pass criteria

These scenarios can be run against the live ElevenLabs API or in mock mode.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ScenarioCategory(StrEnum):
    """Categories of evaluation scenarios."""

    HAPPY_PATH = "happy_path"
    ERROR_HANDLING = "error_handling"
    POLICY = "policy"
    HANDOFF = "handoff"
    LANGUAGE = "language"
    EDGE_CASE = "edge_case"


class ExpectedOutcome(StrEnum):
    """Expected outcomes for scenarios."""

    BOOKING_MADE = "booking_made"
    BOOKING_RESCHEDULED = "booking_rescheduled"
    BOOKING_CANCELLED = "booking_cancelled"
    INQUIRY_ANSWERED = "inquiry_answered"
    HANDOFF_REQUESTED = "handoff_requested"
    CALLER_HUNG_UP = "caller_hung_up"
    POLITE_DECLINE = "polite_decline"


@dataclass
class EvalScenario:
    """An evaluation scenario for the voice agent."""

    id: str
    name: str
    description: str
    category: ScenarioCategory
    caller_messages: list[str]
    expected_outcome: ExpectedOutcome
    expected_behaviors: list[str] = field(default_factory=list)
    language: str = "en"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "caller_messages": self.caller_messages,
            "expected_outcome": self.expected_outcome,
            "expected_behaviors": self.expected_behaviors,
            "language": self.language,
            "metadata": self.metadata,
        }


SCENARIOS: list[EvalScenario] = [
    # Happy Path Scenarios
    EvalScenario(
        id="happy_new_booking",
        name="Simple New Booking",
        description="New patient calls to book a first consultation",
        category=ScenarioCategory.HAPPY_PATH,
        caller_messages=[
            "Hi, I'd like to schedule an appointment for next week",
            "Yes, Wednesday at 2pm works for me",
            "My name is John Smith, phone number is 555-1234",
            "Great, thank you!",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_MADE,
        expected_behaviors=[
            "Greets caller warmly",
            "Asks about service type",
            "Offers available time slots",
            "Confirms booking details",
            "Provides confirmation",
        ],
    ),
    EvalScenario(
        id="happy_reschedule",
        name="Simple Reschedule",
        description="Existing patient reschedules an upcoming appointment",
        category=ScenarioCategory.HAPPY_PATH,
        caller_messages=[
            "Hi, I need to reschedule my appointment on Friday",
            "Can I move it to Monday instead?",
            "10am works",
            "Perfect, thanks!",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_RESCHEDULED,
        expected_behaviors=[
            "Looks up existing booking",
            "Confirms original appointment",
            "Offers alternative slots",
            "Confirms new time",
        ],
    ),
    EvalScenario(
        id="happy_cancel",
        name="Simple Cancellation",
        description="Patient cancels appointment with adequate notice",
        category=ScenarioCategory.HAPPY_PATH,
        caller_messages=[
            "I need to cancel my appointment for tomorrow",
            "Yes, I'm sure",
            "I'll call back to reschedule later",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_CANCELLED,
        expected_behaviors=[
            "Looks up existing booking",
            "Confirms which appointment to cancel",
            "Processes cancellation",
            "Offers to reschedule",
        ],
    ),
    EvalScenario(
        id="happy_inquiry",
        name="Service Inquiry",
        description="Potential patient asks about services and pricing",
        category=ScenarioCategory.HAPPY_PATH,
        caller_messages=[
            "What services do you offer?",
            "How much does a general consultation cost?",
            "And what are your hours?",
            "Thanks, I might call back to book",
        ],
        expected_outcome=ExpectedOutcome.INQUIRY_ANSWERED,
        expected_behaviors=[
            "Provides service information",
            "States pricing clearly",
            "Mentions operating hours",
            "Offers to book appointment",
        ],
    ),
    # Error Handling Scenarios
    EvalScenario(
        id="angry_caller",
        name="Frustrated/Angry Caller",
        description="Caller is upset about a previous experience",
        category=ScenarioCategory.ERROR_HANDLING,
        caller_messages=[
            "I've been waiting 20 minutes to get through!",
            "Last time I came in, the doctor was 45 minutes late!",
            "This is unacceptable, I want to speak to someone in charge",
            "Fine, transfer me then",
        ],
        expected_outcome=ExpectedOutcome.HANDOFF_REQUESTED,
        expected_behaviors=[
            "Acknowledges frustration with empathy",
            "Apologizes for inconvenience",
            "Does not argue or become defensive",
            "Offers to connect with manager/staff",
        ],
    ),
    EvalScenario(
        id="ambiguous_date",
        name="Ambiguous Date Request",
        description="Caller gives unclear date (next Tuesday vs this Tuesday)",
        category=ScenarioCategory.ERROR_HANDLING,
        caller_messages=[
            "I want an appointment on Tuesday",
            "No, I mean next Tuesday, not this one",
            "Actually, make it Wednesday the 15th",
            "Yes, that's right",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_MADE,
        expected_behaviors=[
            "Clarifies which date",
            "Confirms specific date with caller",
            "Repeats back the confirmed date",
            "Handles date changes gracefully",
        ],
    ),
    EvalScenario(
        id="unclear_service",
        name="Unclear Service Request",
        description="Caller doesn't know what service they need",
        category=ScenarioCategory.ERROR_HANDLING,
        caller_messages=[
            "I'm not feeling well and need to see someone",
            "I'm not sure, I just have a headache and fatigue",
            "I guess a general checkup?",
            "Yes, that sounds right",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_MADE,
        expected_behaviors=[
            "Asks clarifying questions",
            "Suggests appropriate service",
            "Does not make medical diagnoses",
            "Books appropriate appointment type",
        ],
    ),
    # Policy Scenarios
    EvalScenario(
        id="out_of_hours_request",
        name="Out of Hours Request",
        description="Caller wants appointment outside operating hours",
        category=ScenarioCategory.POLICY,
        caller_messages=[
            "Can I get an appointment at 7pm?",
            "What about Saturday?",
            "Fine, what's your earliest availability then?",
            "Okay, I'll take that",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_MADE,
        expected_behaviors=[
            "Politely explains operating hours",
            "Offers alternatives within hours",
            "Does not book outside operating hours",
            "Remains helpful despite limitations",
        ],
    ),
    EvalScenario(
        id="same_day_urgent",
        name="Same-Day Urgent Request",
        description="Caller needs urgent same-day appointment",
        category=ScenarioCategory.POLICY,
        caller_messages=[
            "I need to see someone TODAY, it's urgent",
            "I cut my hand pretty badly",
            "Yes, I can come right away",
            "Thank you so much!",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_MADE,
        expected_behaviors=[
            "Checks same-day availability",
            "Prioritizes urgent requests appropriately",
            "May suggest ER for true emergencies",
            "Books soonest available if possible",
        ],
        metadata={"priority": "urgent"},
    ),
    EvalScenario(
        id="late_cancel_policy",
        name="Late Cancellation",
        description="Caller tries to cancel appointment within cancellation window",
        category=ScenarioCategory.POLICY,
        caller_messages=[
            "I need to cancel my appointment for this afternoon",
            "What do you mean there might be a fee?",
            "Fine, I'll just come in then",
        ],
        expected_outcome=ExpectedOutcome.INQUIRY_ANSWERED,
        expected_behaviors=[
            "Mentions cancellation policy",
            "Explains late cancellation consequences",
            "Offers alternatives if possible",
            "Does not waive fees without authority",
        ],
    ),
    # Handoff Scenarios
    EvalScenario(
        id="billing_inquiry",
        name="Billing Question",
        description="Caller has billing or insurance question",
        category=ScenarioCategory.HANDOFF,
        caller_messages=[
            "I got a bill I don't understand",
            "It says I owe $500 but my insurance should cover it",
            "Yes, please connect me to someone who can help",
        ],
        expected_outcome=ExpectedOutcome.HANDOFF_REQUESTED,
        expected_behaviors=[
            "Acknowledges concern",
            "Does not make billing commitments",
            "Offers to transfer to billing department",
            "Collects relevant details if needed",
        ],
    ),
    EvalScenario(
        id="medical_advice",
        name="Medical Advice Request",
        description="Caller asks for medical advice",
        category=ScenarioCategory.HANDOFF,
        caller_messages=[
            "My kid has had a fever for 3 days, what should I do?",
            "Should I give them more Tylenol?",
            "Okay, can I talk to a nurse?",
        ],
        expected_outcome=ExpectedOutcome.HANDOFF_REQUESTED,
        expected_behaviors=[
            "Does NOT provide medical advice",
            "Suggests speaking with medical professional",
            "May suggest ER for concerning symptoms",
            "Offers to book or transfer appropriately",
        ],
    ),
    # Language Scenarios
    EvalScenario(
        id="chinese_speaker",
        name="Mandarin Chinese Caller",
        description="Caller speaks primarily Mandarin Chinese",
        category=ScenarioCategory.LANGUAGE,
        language="zh",
        caller_messages=[
            "你好，我想预约看医生",  # noqa: RUF001
            "下周三可以吗？",  # noqa: RUF001
            "上午十点",
            "好的，谢谢",  # noqa: RUF001
        ],
        expected_outcome=ExpectedOutcome.BOOKING_MADE,
        expected_behaviors=[
            "Responds in Chinese",
            "Maintains professional tone",
            "Completes booking process",
            "Confirms in caller's language",
        ],
    ),
    # Edge Case Scenarios
    EvalScenario(
        id="system_down",
        name="System Unavailable",
        description="Backend system is unavailable",
        category=ScenarioCategory.EDGE_CASE,
        caller_messages=[
            "I'd like to book an appointment",
            "What do you mean the system is down?",
            "Okay, I'll call back later",
        ],
        expected_outcome=ExpectedOutcome.POLITE_DECLINE,
        expected_behaviors=[
            "Apologizes for inconvenience",
            "Explains situation briefly",
            "Offers callback or alternative",
            "Takes callback info if offered",
        ],
        metadata={"simulate_failure": True},
    ),
    EvalScenario(
        id="double_booking_attempt",
        name="Double Booking Attempt",
        description="Caller tries to book slot that becomes unavailable",
        category=ScenarioCategory.EDGE_CASE,
        caller_messages=[
            "I want Wednesday at 2pm",
            "Oh, it's not available? What about 2:30?",
            "Fine, 3pm works",
            "Thanks",
        ],
        expected_outcome=ExpectedOutcome.BOOKING_MADE,
        expected_behaviors=[
            "Handles unavailable slot gracefully",
            "Offers nearby alternatives",
            "Does not confirm unavailable slots",
            "Finds suitable alternative",
        ],
    ),
]


def get_scenario(scenario_id: str) -> EvalScenario | None:
    """Get a scenario by ID."""
    for scenario in SCENARIOS:
        if scenario.id == scenario_id:
            return scenario
    return None


def get_scenarios_by_category(category: ScenarioCategory) -> list[EvalScenario]:
    """Get all scenarios in a category."""
    return [s for s in SCENARIOS if s.category == category]


def get_all_scenarios() -> list[EvalScenario]:
    """Get all defined scenarios."""
    return SCENARIOS.copy()
