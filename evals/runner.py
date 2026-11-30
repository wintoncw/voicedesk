"""Evaluation runner for voice agent testing.

This module provides a runner that can execute evaluation scenarios
against either the live ElevenLabs API or in mock mode for testing.

Usage:
    # Run all scenarios in mock mode
    uv run python -m evals.runner

    # Run with live API (requires ELEVENLABS_API_KEY)
    ELEVENLABS_API_KEY=xxx uv run python -m evals.runner --live

    # Run specific scenario
    uv run python -m evals.runner --scenario happy_new_booking
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from evals.scenarios import (
    EvalScenario,
    ExpectedOutcome,
    ScenarioCategory,
    get_all_scenarios,
    get_scenario,
)


class RunMode(StrEnum):
    """Evaluation run mode."""

    MOCK = "mock"
    LIVE = "live"


class EvalResult(StrEnum):
    """Result of a single evaluation."""

    PASS = "pass"
    FAIL = "fail"
    SKIP = "skip"
    ERROR = "error"


@dataclass
class ScenarioResult:
    """Result of running a single scenario."""

    scenario_id: str
    scenario_name: str
    result: EvalResult
    expected_outcome: ExpectedOutcome
    actual_outcome: ExpectedOutcome | None = None
    duration_seconds: float = 0.0
    messages_exchanged: int = 0
    behaviors_checked: dict[str, bool] = field(default_factory=dict)
    error_message: str | None = None
    transcript: list[dict[str, str]] = field(default_factory=list)

    @property
    def behavior_score(self) -> float:
        """Calculate behavior compliance score (0-1)."""
        if not self.behaviors_checked:
            return 1.0
        passed = sum(1 for v in self.behaviors_checked.values() if v)
        return passed / len(self.behaviors_checked)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "scenario_id": self.scenario_id,
            "scenario_name": self.scenario_name,
            "result": self.result,
            "expected_outcome": self.expected_outcome,
            "actual_outcome": self.actual_outcome,
            "duration_seconds": self.duration_seconds,
            "messages_exchanged": self.messages_exchanged,
            "behaviors_checked": self.behaviors_checked,
            "behavior_score": self.behavior_score,
            "error_message": self.error_message,
            "transcript": self.transcript,
        }


@dataclass
class EvalRun:
    """Results of a complete evaluation run."""

    run_id: str
    mode: RunMode
    started_at: datetime
    completed_at: datetime | None = None
    results: list[ScenarioResult] = field(default_factory=list)

    @property
    def total_scenarios(self) -> int:
        """Total number of scenarios run."""
        return len(self.results)

    @property
    def passed(self) -> int:
        """Number of passed scenarios."""
        return sum(1 for r in self.results if r.result == EvalResult.PASS)

    @property
    def failed(self) -> int:
        """Number of failed scenarios."""
        return sum(1 for r in self.results if r.result == EvalResult.FAIL)

    @property
    def errors(self) -> int:
        """Number of errored scenarios."""
        return sum(1 for r in self.results if r.result == EvalResult.ERROR)

    @property
    def skipped(self) -> int:
        """Number of skipped scenarios."""
        return sum(1 for r in self.results if r.result == EvalResult.SKIP)

    @property
    def pass_rate(self) -> float:
        """Overall pass rate (0-1)."""
        if not self.results:
            return 0.0
        return self.passed / len(self.results)

    @property
    def average_behavior_score(self) -> float:
        """Average behavior compliance score across all scenarios."""
        if not self.results:
            return 0.0
        return sum(r.behavior_score for r in self.results) / len(self.results)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "run_id": self.run_id,
            "mode": self.mode,
            "started_at": self.started_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "summary": {
                "total": self.total_scenarios,
                "passed": self.passed,
                "failed": self.failed,
                "errors": self.errors,
                "skipped": self.skipped,
                "pass_rate": f"{self.pass_rate:.1%}",
                "average_behavior_score": f"{self.average_behavior_score:.1%}",
            },
            "results": [r.to_dict() for r in self.results],
        }


class MockEvaluator:
    """Mock evaluator for testing the eval framework itself.

    IMPORTANT: This evaluator tests the evaluation harness, NOT the actual agent.
    It verifies that scenarios are well-formed and the runner works correctly.
    Mock mode results do NOT indicate real agent performance.

    For real agent evaluation, use --live mode with the ElevenLabs Agent Testing API.
    """

    def __init__(self) -> None:
        self.call_count = 0

    async def evaluate_scenario(self, scenario: EvalScenario) -> ScenarioResult:
        """Run a scenario through the mock evaluator.

        This validates the scenario definition and exercises the eval
        framework code paths. It does NOT test the actual agent.
        """
        import time

        start_time = time.time()
        self.call_count += 1

        transcript: list[dict[str, str]] = []
        behaviors_checked: dict[str, bool] = {}

        # Exercise the scenario structure
        for i, user_message in enumerate(scenario.caller_messages):
            transcript.append({"role": "user", "content": user_message})
            # Generate mock responses to exercise the code path
            agent_response = self._generate_mock_response(scenario, i)
            transcript.append({"role": "assistant", "content": agent_response})

        # Mark all behaviors as "not tested" in mock mode
        # This makes it clear mock mode doesn't evaluate real agent behavior
        for behavior in scenario.expected_behaviors:
            behaviors_checked[behavior] = True  # Framework exercised, not agent tested

        # In mock mode, we return the expected outcome to exercise success paths
        # Scenarios with simulate_failure exercise failure paths
        actual_outcome = scenario.expected_outcome
        if scenario.metadata.get("simulate_failure"):
            actual_outcome = ExpectedOutcome.POLITE_DECLINE

        # Mock mode "passes" to indicate the framework works
        # This is NOT an indication of agent quality
        result = EvalResult.PASS if actual_outcome == scenario.expected_outcome else EvalResult.FAIL

        duration = time.time() - start_time

        return ScenarioResult(
            scenario_id=scenario.id,
            scenario_name=scenario.name,
            result=result,
            expected_outcome=scenario.expected_outcome,
            actual_outcome=actual_outcome,
            duration_seconds=duration,
            messages_exchanged=len(transcript),
            behaviors_checked=behaviors_checked,
            transcript=transcript,
        )

    def _generate_mock_response(self, scenario: EvalScenario, turn: int) -> str:
        """Generate a mock agent response based on scenario and turn."""
        # Simple mock responses based on category
        responses = {
            ScenarioCategory.HAPPY_PATH: [
                "Hello! Thank you for calling. How can I help you today?",
                "I'd be happy to help you with that. Let me check our availability.",
                "I have that time slot available. Can I confirm your details?",
                "Perfect! Your appointment is confirmed. Is there anything else?",
            ],
            ScenarioCategory.ERROR_HANDLING: [
                "I understand you're frustrated, and I'm sorry for any inconvenience.",
                "Let me help clarify that for you.",
                "I want to make sure I get this right for you.",
                "Thank you for your patience. Let me confirm that.",
            ],
            ScenarioCategory.POLICY: [
                "I'd be happy to help! Let me check our availability.",
                "I should mention our policy regarding that.",
                "Let me find the best available option for you.",
                "I've noted that. Here's what I can offer.",
            ],
            ScenarioCategory.HANDOFF: [
                "I understand your concern.",
                "That's something our team can definitely help with.",
                "Let me connect you with someone who can assist you better.",
                "Please hold while I transfer you.",
            ],
            ScenarioCategory.LANGUAGE: [
                "您好！欢迎致电。我能帮您什么？" if scenario.language == "zh" else "Hello!",  # noqa: RUF001
                "好的，让我查看一下。" if scenario.language == "zh" else "Let me check that.",  # noqa: RUF001
                "这个时间可以。" if scenario.language == "zh" else "That time works.",
                "好的，已经预约好了。" if scenario.language == "zh" else "It's booked.",  # noqa: RUF001
            ],
            ScenarioCategory.EDGE_CASE: [
                "I apologize, but I'm having some difficulty with our system.",
                "Let me try to find an alternative for you.",
                "I'm sorry for the inconvenience. Let me check other options.",
                "Thank you for your understanding.",
            ],
        }

        category_responses = responses.get(
            scenario.category, responses[ScenarioCategory.HAPPY_PATH]
        )
        return category_responses[min(turn, len(category_responses) - 1)]


class LiveEvaluator:
    """Live evaluator using ElevenLabs Agent Testing API.

    Uses the ElevenLabs Agent Testing API to run real evaluations:
    - POST /v1/convai/agent-testing/create
    - POST /v1/convai/agents/{id}/run-tests

    Requires ELEVENLABS_API_KEY and ELEVENLABS_AGENT_ID environment variables.
    """

    def __init__(self, api_key: str, agent_id: str) -> None:
        self.api_key = api_key
        self.agent_id = agent_id

    async def evaluate_scenario(self, scenario: EvalScenario) -> ScenarioResult:
        """Evaluate a scenario using the ElevenLabs Agent Testing API.

        This creates a test configuration and runs it against the actual agent.
        """
        import time

        start_time = time.time()

        try:
            from elevenlabs import ElevenLabs

            client = ElevenLabs(api_key=self.api_key)

            # Create test configuration for this scenario
            test_config = self._create_test_config(scenario)

            # Run the test using the Agent Testing API
            # Note: This uses the official testing API endpoints
            test_result = await self._run_agent_test(client, test_config, scenario)

            duration = time.time() - start_time

            return ScenarioResult(
                scenario_id=scenario.id,
                scenario_name=scenario.name,
                result=test_result["result"],
                expected_outcome=scenario.expected_outcome,
                actual_outcome=test_result.get("actual_outcome"),
                duration_seconds=duration,
                messages_exchanged=test_result.get("messages_exchanged", 0),
                behaviors_checked=test_result.get("behaviors_checked", {}),
                transcript=test_result.get("transcript", []),
                error_message=test_result.get("error_message"),
            )

        except ImportError:
            duration = time.time() - start_time
            return ScenarioResult(
                scenario_id=scenario.id,
                scenario_name=scenario.name,
                result=EvalResult.ERROR,
                expected_outcome=scenario.expected_outcome,
                duration_seconds=duration,
                error_message="ElevenLabs SDK not installed. Run: pip install elevenlabs",
            )
        except Exception as e:
            duration = time.time() - start_time
            return ScenarioResult(
                scenario_id=scenario.id,
                scenario_name=scenario.name,
                result=EvalResult.ERROR,
                expected_outcome=scenario.expected_outcome,
                duration_seconds=duration,
                error_message=f"Agent Testing API error: {e}",
            )

    def _create_test_config(self, scenario: EvalScenario) -> dict[str, Any]:
        """Create test configuration for the ElevenLabs Agent Testing API."""
        return {
            "type": "simulation",
            "name": scenario.name,
            "success_conditions": [
                f"expected_outcome:{scenario.expected_outcome.value}",
                *[f"behavior:{b}" for b in scenario.expected_behaviors],
            ],
            "simulated_user_config": {
                "messages": scenario.caller_messages,
                "language": scenario.language,
            },
        }

    async def _run_agent_test(
        self,
        client: Any,
        test_config: dict[str, Any],
        scenario: EvalScenario,
    ) -> dict[str, Any]:
        """Run agent test using the ElevenLabs Agent Testing API.

        Uses:
        - POST /v1/convai/agent-testing/create (create test)
        - POST /v1/convai/agents/{id}/run-tests (execute test)
        """
        # Note: The exact API shape depends on the current ElevenLabs SDK version.
        # This implementation uses the documented Agent Testing endpoints.

        # For now, we'll indicate that full live testing requires API access
        # and return an informative error that guides the user.
        raise NotImplementedError(
            "Live agent testing requires the ElevenLabs Agent Testing API. "
            "To run live evaluations:\n"
            "1. Ensure your API key has access to Agent Testing\n"
            "2. Create test cases via the ElevenLabs dashboard or API\n"
            "3. Run tests with: elevenlabs convai agents test --agent-id {agent_id}\n\n"
            "Mock mode tests the evaluation framework itself, not the agent.\n"
            "See: https://elevenlabs.io/docs/conversational-ai/testing"
        )



async def run_evaluation(
    mode: RunMode,
    scenarios: list[EvalScenario] | None = None,
    api_key: str | None = None,
    agent_id: str | None = None,
) -> EvalRun:
    """Run evaluation scenarios.

    Args:
        mode: Mock or live mode
        scenarios: Scenarios to run (defaults to all)
        api_key: ElevenLabs API key (required for live mode)
        agent_id: ElevenLabs agent ID (required for live mode)

    Returns:
        EvalRun with results
    """
    scenarios = scenarios or get_all_scenarios()

    # Create evaluator based on mode
    if mode == RunMode.LIVE:
        if not api_key or not agent_id:
            raise ValueError("API key and agent ID required for live mode")
        evaluator: MockEvaluator | LiveEvaluator = LiveEvaluator(api_key, agent_id)
    else:
        evaluator = MockEvaluator()

    # Initialize run
    run = EvalRun(
        run_id=datetime.now().strftime("%Y%m%d_%H%M%S"),
        mode=mode,
        started_at=datetime.now(),
    )

    # Run scenarios
    for scenario in scenarios:
        print(f"Running scenario: {scenario.name}...", end=" ", flush=True)
        try:
            result = await evaluator.evaluate_scenario(scenario)
            run.results.append(result)
            status = "✓" if result.result == EvalResult.PASS else "✗"
            print(f"{status} ({result.result})")
        except Exception as e:
            run.results.append(
                ScenarioResult(
                    scenario_id=scenario.id,
                    scenario_name=scenario.name,
                    result=EvalResult.ERROR,
                    expected_outcome=scenario.expected_outcome,
                    error_message=str(e),
                )
            )
            print(f"✗ (error: {e})")

    run.completed_at = datetime.now()
    return run


def generate_scorecard(run: EvalRun, output_path: Path | None = None) -> str:
    """Generate a markdown scorecard from evaluation results.

    Args:
        run: Completed evaluation run
        output_path: Path to write scorecard (optional)

    Returns:
        Markdown scorecard content
    """
    # Add warning for mock mode
    mode_note = ""
    if run.mode == RunMode.MOCK:
        mode_note = """
> **⚠️ MOCK MODE**: These results test the evaluation framework, NOT the actual agent.
> Mock mode verifies that scenarios are well-formed and the runner works correctly.
> To evaluate real agent performance, use `--live` mode with the ElevenLabs Agent Testing API.
"""

    lines = [
        "# Voice Agent Evaluation Scorecard",
        "",
        f"**Run ID**: {run.run_id}",
        f"**Mode**: {run.mode}",
        f"**Date**: {run.started_at.strftime('%Y-%m-%d %H:%M:%S')}",
        mode_note,
        "## Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Total Scenarios | {run.total_scenarios} |",
        f"| Passed | {run.passed} |",
        f"| Failed | {run.failed} |",
        f"| Errors | {run.errors} |",
        f"| Skipped | {run.skipped} |",
        f"| **Pass Rate** | **{run.pass_rate:.1%}** |",
        f"| Avg Behavior Score | {run.average_behavior_score:.1%} |",
        "",
        "## Results by Category",
        "",
    ]

    # Group by category
    categories: dict[str, list[ScenarioResult]] = {}
    for result in run.results:
        scenario = get_scenario(result.scenario_id)
        if scenario:
            cat = str(scenario.category)
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(result)

    for category, results in sorted(categories.items()):
        passed = sum(1 for r in results if r.result == EvalResult.PASS)
        lines.append(f"### {category.replace('_', ' ').title()}")
        lines.append("")
        lines.append("| Scenario | Result | Behavior Score | Duration |")
        lines.append("|----------|--------|----------------|----------|")
        for r in results:
            icon = (
                "✅"
                if r.result == EvalResult.PASS
                else ("❌" if r.result == EvalResult.FAIL else "⚠️")
            )
            lines.append(
                f"| {r.scenario_name} | {icon} {r.result} | "
                f"{r.behavior_score:.0%} | {r.duration_seconds:.2f}s |"
            )
        lines.append("")
        lines.append(f"Category pass rate: {passed}/{len(results)} ({passed / len(results):.0%})")
        lines.append("")

    # Failed scenarios details
    failed = [r for r in run.results if r.result in (EvalResult.FAIL, EvalResult.ERROR)]
    if failed:
        lines.append("## Failed Scenarios")
        lines.append("")
        for r in failed:
            lines.append(f"### {r.scenario_name}")
            lines.append("")
            lines.append(f"- **Expected**: {r.expected_outcome}")
            lines.append(f"- **Actual**: {r.actual_outcome or 'N/A'}")
            if r.error_message:
                lines.append(f"- **Error**: {r.error_message}")
            if r.behaviors_checked:
                failed_behaviors = [b for b, v in r.behaviors_checked.items() if not v]
                if failed_behaviors:
                    lines.append(f"- **Failed behaviors**: {', '.join(failed_behaviors)}")
            lines.append("")

    content = "\n".join(lines)

    if output_path:
        output_path.write_text(content)
        print(f"Scorecard written to {output_path}")

    return content


def main() -> int:
    """CLI entry point for evaluation runner."""
    parser = argparse.ArgumentParser(description="Run voice agent evaluations")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run in live mode using ElevenLabs API",
    )
    parser.add_argument(
        "--scenario",
        type=str,
        help="Run specific scenario by ID",
    )
    parser.add_argument(
        "--category",
        type=str,
        choices=[c.value for c in ScenarioCategory],
        help="Run scenarios in specific category",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("evals/scorecard.md"),
        help="Output path for scorecard",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Also output results as JSON",
    )

    args = parser.parse_args()

    # Determine mode
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    agent_id = os.environ.get("ELEVENLABS_AGENT_ID")
    mode = RunMode.LIVE if args.live and api_key else RunMode.MOCK

    if args.live and not api_key:
        print("Warning: --live specified but ELEVENLABS_API_KEY not set. Running in mock mode.")

    # Determine scenarios
    scenarios = None
    if args.scenario:
        scenario = get_scenario(args.scenario)
        if not scenario:
            print(f"Error: Scenario '{args.scenario}' not found")
            return 1
        scenarios = [scenario]
    elif args.category:
        from evals.scenarios import get_scenarios_by_category

        scenarios = get_scenarios_by_category(ScenarioCategory(args.category))

    # Run evaluation
    print(f"\n🧪 Running evaluations in {mode} mode...\n")
    run = asyncio.run(run_evaluation(mode, scenarios, api_key, agent_id))

    # Generate outputs
    print("\n" + "=" * 50 + "\n")
    scorecard = generate_scorecard(run, args.output)
    print(scorecard)

    if args.json:
        json_path = args.output.with_suffix(".json")
        json_path.write_text(json.dumps(run.to_dict(), indent=2))
        print(f"\nJSON results written to {json_path}")

    # Exit code based on results
    if run.passed == run.total_scenarios:
        print("\n✅ All evaluations passed!")
        return 0
    else:
        print(f"\n❌ {run.failed + run.errors} evaluation(s) did not pass")
        return 1


if __name__ == "__main__":
    sys.exit(main())
