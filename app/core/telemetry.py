"""OpenTelemetry instrumentation for observability.

This module provides automatic tracing and metrics for the voice agent API.
Telemetry is optional and only enabled when OTEL_EXPORTER_OTLP_ENDPOINT is set.

Usage:
    # In app startup
    from app.core.telemetry import setup_telemetry
    setup_telemetry(app)

Environment Variables:
    OTEL_EXPORTER_OTLP_ENDPOINT: OTLP collector endpoint (e.g., http://localhost:4317)
    OTEL_SERVICE_NAME: Service name for traces (defaults to voicedesk-api)
    OTEL_ENABLED: Set to "false" to disable telemetry even with endpoint set
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from app.core.logging import get_logger

if TYPE_CHECKING:
    from fastapi import FastAPI

logger = get_logger(__name__)


def is_telemetry_enabled() -> bool:
    """Check if telemetry should be enabled."""
    if os.environ.get("OTEL_ENABLED", "true").lower() == "false":
        return False
    return bool(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"))


def setup_telemetry(app: FastAPI) -> None:
    """Set up OpenTelemetry instrumentation for FastAPI.

    This configures:
    - Automatic HTTP request tracing
    - Custom span attributes for voice agent calls
    - Metrics for request latency and call outcomes

    If OTEL_EXPORTER_OTLP_ENDPOINT is not set, telemetry is disabled.
    """
    if not is_telemetry_enabled():
        logger.info("telemetry_disabled", reason="OTEL_EXPORTER_OTLP_ENDPOINT not set")
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        # Create resource with service info
        service_name = os.environ.get("OTEL_SERVICE_NAME", "voicedesk-api")
        resource = Resource.create(
            {
                "service.name": service_name,
                "service.version": "0.1.0",
            }
        )

        # Set up tracer provider
        tracer_provider = TracerProvider(resource=resource)
        trace.set_tracer_provider(tracer_provider)

        # Add OTLP exporter
        otlp_exporter = OTLPSpanExporter()
        span_processor = BatchSpanProcessor(otlp_exporter)
        tracer_provider.add_span_processor(span_processor)

        # Instrument FastAPI
        FastAPIInstrumentor.instrument_app(app)

        # Instrument HTTPX for outgoing requests
        HTTPXClientInstrumentor().instrument()

        # Instrument SQLAlchemy
        SQLAlchemyInstrumentor().instrument()

        logger.info(
            "telemetry_enabled",
            service_name=service_name,
            endpoint=os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"),
        )

    except ImportError as e:
        logger.warning("telemetry_import_failed", error=str(e))
    except Exception as e:
        logger.error("telemetry_setup_failed", error=str(e))


def get_tracer(name: str = "voicedesk") -> Any:
    """Get a tracer for custom spans.

    Usage:
        tracer = get_tracer(__name__)
        with tracer.start_as_current_span("my-operation"):
            # do work
    """
    if not is_telemetry_enabled():
        return _NoOpTracer()

    try:
        from opentelemetry import trace

        return trace.get_tracer(name)
    except ImportError:
        return _NoOpTracer()


class _NoOpTracer:
    """No-op tracer when telemetry is disabled."""

    @contextmanager
    def start_as_current_span(self, name: str, **kwargs: Any) -> Any:
        """Create a no-op span context."""
        yield _NoOpSpan()


class _NoOpSpan:
    """No-op span when telemetry is disabled."""

    def set_attribute(self, key: str, value: Any) -> None:
        """No-op set attribute."""

    def add_event(self, name: str, attributes: dict[str, Any] | None = None) -> None:
        """No-op add event."""

    def record_exception(self, exception: Exception) -> None:
        """No-op record exception."""


def add_call_attributes(
    conversation_id: str,
    agent_id: str | None = None,
    caller_phone: str | None = None,
    outcome: str | None = None,
) -> None:
    """Add voice call attributes to the current span.

    Use this in webhook handlers to enrich traces with call data.

    Args:
        conversation_id: ElevenLabs conversation ID
        agent_id: ElevenLabs agent ID
        caller_phone: Caller's phone number
        outcome: Call outcome (booking_made, handoff, etc.)
    """
    if not is_telemetry_enabled():
        return

    try:
        from opentelemetry import trace

        span = trace.get_current_span()
        span.set_attribute("voicedesk.conversation_id", conversation_id)
        if agent_id:
            span.set_attribute("voicedesk.agent_id", agent_id)
        if caller_phone:
            span.set_attribute("voicedesk.caller_phone", caller_phone)
        if outcome:
            span.set_attribute("voicedesk.call_outcome", outcome)
    except ImportError:
        pass


def record_call_metric(
    outcome: str,
    duration_seconds: float,
    language: str = "en",
) -> None:
    """Record a call completion metric.

    Args:
        outcome: Call outcome classification
        duration_seconds: Call duration in seconds
        language: Detected language
    """
    if not is_telemetry_enabled():
        return

    try:
        from opentelemetry import metrics

        meter = metrics.get_meter("voicedesk")

        # Record call completion counter
        call_counter = meter.create_counter(
            "voicedesk.calls.completed",
            unit="1",
            description="Number of completed calls",
        )
        call_counter.add(1, {"outcome": outcome, "language": language})

        # Record call duration histogram
        duration_histogram = meter.create_histogram(
            "voicedesk.calls.duration",
            unit="s",
            description="Call duration in seconds",
        )
        duration_histogram.record(duration_seconds, {"outcome": outcome})

    except ImportError:
        pass
