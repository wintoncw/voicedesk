# VoiceDesk

Voice AI receptionist built on [ElevenLabs Conversational AI](https://elevenlabs.io/conversational-ai), designed for service businesses like clinics and salons.

A caller rings your phone number (via Zadarma SIP or Twilio), which routes to an ElevenLabs AI agent. The agent can check availability, book appointments, reschedule or cancel existing bookings, answer FAQs from a knowledge base, and hand off to human staff when needed.

## Problem

Medical offices, salons, and service businesses spend significant staff time on phone calls for routine tasks:
- Booking, rescheduling, and canceling appointments
- Answering common questions (hours, services, pricing)
- Looking up customer information

This project demonstrates a voice AI receptionist that handles these calls 24/7, reducing staff workload while maintaining a natural, helpful phone experience.

## Architecture

```mermaid
flowchart TB
    subgraph External["External Services"]
        Caller[📞 Caller]
        SIP[Zadarma SIP / PBX]
        ElevenLabs[ElevenLabs Agents<br/>SIP Trunk]
        KB[Knowledge Base<br/>RAG]
    end

    subgraph VoiceDesk["VoiceDesk API"]
        API[FastAPI<br/>+ Middleware]
        BookingService[Booking Service]
        CustomerService[Customer Service]
        WebhookHandler[Webhook Handler]
        AdminAPI[Admin API]
        DB[(PostgreSQL)]
    end

    Caller -->|Calls +1-XXX-XXX-XXXX| SIP
    SIP -->|SIP INVITE to<br/>sip.rtc.elevenlabs.io| ElevenLabs
    ElevenLabs -->|Tool webhooks| API
    ElevenLabs -->|Post-call webhook| WebhookHandler
    ElevenLabs -.->|FAQ queries| KB

    API --> BookingService
    API --> CustomerService
    WebhookHandler --> DB
    AdminAPI --> DB
    BookingService --> DB
    CustomerService --> DB

    subgraph Tools["Agent Tools"]
        T1[check_availability]
        T2[create_booking]
        T3[reschedule_booking]
        T4[cancel_booking]
        T5[lookup_customer]
        T6[create_customer]
        T7[log_handoff]
        T8[transfer_to_number]
    end

    ElevenLabs -.->|Calls| Tools
    Tools -.->|Via| API
```

### Telephony Flow

1. **Caller** dials your Zadarma virtual number
2. **Zadarma PBX** forwards the call via SIP to ElevenLabs (`+NUMBER@sip.rtc.elevenlabs.io`)
3. **ElevenLabs** handles speech-to-text, LLM reasoning, and text-to-speech
4. **VoiceDesk API** processes tool calls (booking, lookup, etc.) via webhooks
5. **Post-call webhook** delivers conversation transcript for CRM write-back

See [docs/telephony-zadarma.md](docs/telephony-zadarma.md) for Zadarma setup, or [docs/telephony-twilio.md](docs/telephony-twilio.md) for Twilio as an alternative.

## Features

- **Booking Management**: Check availability, create, reschedule, and cancel appointments
- **Customer Lookup**: Identify callers by phone number and retrieve their history
- **Knowledge Base**: RAG-powered FAQ responses using ElevenLabs Knowledge Base
- **Multi-language**: Supports English and Mandarin Chinese with auto-detection
- **Idempotent Operations**: Safe retry handling with idempotency keys
- **Double-Booking Prevention**: PostgreSQL exclusion constraint prevents conflicts
- **Structured Errors**: JSON responses include "spoken" text for natural agent responses
- **HMAC Webhooks**: Secure post-call data ingestion with SDK signature verification
- **Human Handoff**: SIP REFER transfer to staff when AI can't help or caller requests it
- **Reliability Utilities**: Retry decorators, timeout wrappers, latency tracking (see `app/core/reliability.py`)
- **Observability**: Structured JSON logging; optional OpenTelemetry tracing (enable via OTEL_EXPORTER_OTLP_ENDPOINT)
- **Admin API**: JSON endpoints for call logs, stats, and outcomes

## Module Map

```
voicedesk/
├── app/                          # FastAPI Application
│   ├── api/                      # HTTP Endpoints
│   │   ├── bookings.py           # Booking CRUD (GET/POST/PATCH/DELETE)
│   │   ├── customers.py          # Customer lookup + create
│   │   ├── handoff.py            # Log handoff request (SIP REFER is agent-side)
│   │   ├── health.py             # /healthz endpoint
│   │   ├── admin.py              # Admin API (separate ADMIN_API_KEY)
│   │   ├── webhooks.py           # ElevenLabs post-call webhooks
│   │   ├── router.py             # Route aggregation
│   │   └── schemas.py            # Pydantic request/response models
│   │
│   ├── core/                     # Cross-Cutting Concerns
│   │   ├── config.py             # Pydantic Settings from env vars
│   │   ├── database.py           # SQLAlchemy async engine + session
│   │   ├── exceptions.py         # Structured errors with spoken messages
│   │   ├── logging.py            # structlog JSON logging
│   │   ├── masking.py            # Phone/email masking for logs
│   │   ├── security.py           # API key + HMAC verification
│   │   ├── middleware.py         # Latency logging + request IDs
│   │   ├── reliability.py        # Retry decorators + timeouts
│   │   ├── rate_limit.py         # Sliding window rate limiter
│   │   ├── telemetry.py          # OpenTelemetry setup (optional)
│   │   └── twilio_validation.py  # Twilio signature validation (optional)
│   │
│   ├── models/                   # SQLAlchemy ORM Models
│   │   ├── booking.py            # Booking with exclusion constraint
│   │   ├── call_log.py           # Call transcripts and outcomes
│   │   ├── customer.py           # Customer profiles
│   │   ├── service.py            # Services offered
│   │   └── staff.py              # Staff/providers
│   │
│   ├── services/                 # Business Logic Layer
│   │   ├── booking_service.py    # Availability, create, reschedule, cancel
│   │   └── customer_service.py   # Lookup, summary, phone normalization
│   │
│   └── main.py                   # App factory + exception handlers
│
├── agent/                        # ElevenLabs Agent Configuration
│   ├── sync_agent.py             # Agent-as-code definition (SDK)
│   ├── knowledge_base.py         # KB document management CLI
│   └── register_sip_number.py    # SIP trunk phone number registration
│
├── evals/                        # Evaluation Framework
│   ├── scenarios.py              # 15 test scenarios
│   └── runner.py                 # Mock evaluation runner (framework self-test)
│
├── tests/                        # Test Suite
│   ├── unit/                     # Unit tests (require database)
│   │   ├── test_booking_service.py
│   │   ├── test_customer_service.py
│   │   ├── test_api_bookings.py
│   │   ├── test_api_customers.py
│   │   ├── test_auth.py
│   │   ├── test_config.py
│   │   ├── test_masking.py
│   │   └── test_webhooks.py
│   ├── integration/              # Per-request session API tests
│   │   └── test_booking_flow.py  # New caller → create → book; ownership
│   ├── chaos/                    # Reliability tests
│   │   └── test_reliability.py   # Retry, concurrent booking race tests
│   └── conftest.py               # pytest fixtures
│
├── alembic/                      # Database Migrations
│   └── versions/
│       ├── 001_initial_schema.py
│       └── 002_add_elevenlabs_agent_id.py
│
├── docs/                         # Documentation
│   ├── telephony-zadarma.md      # Zadarma SIP setup guide
│   ├── telephony-twilio.md       # Twilio alternative setup
│   ├── knowledge-base/           # FAQ content for RAG
│   │   └── clinic-faq.md
│   └── demo-script.md            # 2-minute demo walkthrough
│
├── scripts/
│   └── seed.py                   # Sample data for development
│
├── .github/workflows/
│   ├── ci.yml                    # Lint, typecheck, test, security
│   └── evals.yml                 # Nightly evaluation runs
│
├── fly.toml                      # Fly.io deployment config
├── Dockerfile                    # Multi-stage container build
├── docker-compose.yml            # Local development stack
├── pyproject.toml                # Dependencies + tool config
├── Makefile                      # Developer commands
└── .env.example                  # Configuration template
```

## Quick Start

### Prerequisites

- Python 3.12+
- PostgreSQL 16+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Docker (optional, for containerized setup)

### Option 1: Docker Compose (Recommended)

```bash
git clone https://github.com/wintoncw/voicedesk.git
cd voicedesk

# Start services
docker compose up -d

# Run migrations
docker compose exec api alembic upgrade head

# Seed sample data
docker compose exec api python scripts/seed.py

# Check health
curl http://localhost:8000/healthz
```

The Compose Postgres is exposed on host port **5433** (not 5432), so it can run alongside a Postgres already installed on your machine. To connect from your host (psql, a GUI, or `make migrate`), use `localhost:5433` and set `POSTGRES_PORT=5433` in `.env`. Inside Compose, the API still reaches it at `postgres:5432`.

### Option 2: Local Development

```bash
git clone https://github.com/wintoncw/voicedesk.git
cd voicedesk

# Install dependencies (including dev)
uv sync --all-extras

# Configure environment
cp .env.example .env
# Edit .env with your database credentials

# Create database and run migrations
createdb voicedesk
make migrate

# Seed sample data
make seed

# Start development server
make dev
```

The API will be available at `http://localhost:8000`. Interactive docs at `/docs` (development only).

## Configuration

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_ENV` | Environment (development/staging/production) | `development` |
| `DEBUG` | Enable debug mode | `false` |
| `LOG_LEVEL` | Logging level | `INFO` |
| `POSTGRES_HOST` | PostgreSQL host | `localhost` |
| `POSTGRES_PORT` | PostgreSQL port (use `5433` for the Docker Compose database) | `5432` |
| `POSTGRES_USER` | Database user | `voicedesk` |
| `POSTGRES_PASSWORD` | Database password | (required) |
| `POSTGRES_DB` | Database name | `voicedesk` |
| `API_SECRET_KEY` | Secret for tool API authentication | (required) |
| `ADMIN_API_KEY` | Separate key for `/admin/*` (falls back to `API_SECRET_KEY`) | |
| `ELEVENLABS_API_KEY` | ElevenLabs API key | |
| `ELEVENLABS_AGENT_ID` | ElevenLabs agent ID | |
| `ELEVENLABS_WEBHOOK_SECRET` | Secret for webhook HMAC | |
| `SIP_PHONE_NUMBER` | Phone number in E.164 format | |
| `STAFF_TRANSFER_NUMBER` | Staff line for SIP REFER (real number required outside development) | `+15551234567` (dev only) |
| `DEFAULT_PHONE_REGION` | ISO region for parsing local phone numbers | `GB` |
| `ZADARMA_PBX_EXTENSION` | Zadarma PBX extension | |
| `TWILIO_ACCOUNT_SID` | Twilio SID (optional) | |
| `TWILIO_AUTH_TOKEN` | Twilio auth token (optional) | |
| `BUSINESS_NAME` | Name for voice prompts | `VoiceDesk Demo Clinic` |
| `BUSINESS_TIMEZONE` | Timezone for scheduling | `Europe/London` |
| `SLOT_DURATION_MINUTES` | Default slot duration | `30` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OpenTelemetry collector | (disabled) |

## API Endpoints

### Tool Endpoints (require `X-API-Key` header)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/bookings/availability` | Check available time slots |
| `POST` | `/bookings` | Create a booking (supports `Idempotency-Key` / `X-Conversation-ID`) |
| `GET` | `/bookings/{id}` | Get booking details |
| `PATCH` | `/bookings/{id}` | Reschedule (requires `X-Caller-Phone` matching owner) |
| `DELETE` | `/bookings/{id}` | Cancel (requires `X-Caller-Phone` matching owner) |
| `GET` | `/customers/lookup?phone=` | Look up customer by phone |
| `POST` | `/customers` | Create a new customer |
| `POST` | `/handoff` | Log a handoff request (SIP REFER is done by the agent tool) |

### Admin Endpoints (require `X-API-Key` header)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/admin/calls` | List calls with pagination/filters |
| `GET` | `/admin/calls/{id}` | Get call details with transcript |
| `GET` | `/admin/calls/{id}/transcript` | Get transcript only |
| `GET` | `/admin/stats` | Aggregate statistics |
| `GET` | `/admin/outcomes` | List possible outcomes |

### Webhook Endpoints (require HMAC signature)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/webhooks/elevenlabs/post-call` | Receive post-call data |
| `POST` | `/webhooks/elevenlabs/audio` | Receive call audio |
| `POST` | `/webhooks/elevenlabs/failure` | Receive failure notifications |

### Health Check

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/healthz` | Health check (no auth) |

## Evaluations

The project includes 15 evaluation scenarios testing various caller situations:

| Category | Scenarios |
|----------|-----------|
| Happy Path | New booking, reschedule, cancel, inquiry |
| Error Handling | Angry caller, ambiguous date, unclear service |
| Policy | Out-of-hours, same-day urgent, late cancel |
| Handoff | Billing question, medical advice |
| Language | Mandarin Chinese caller |
| Edge Cases | System down, double booking attempt |

Run evaluations:

```bash
# Run all scenarios (mock mode - tests the eval framework)
uv run python -m evals.runner

# Specific scenario
uv run python -m evals.runner --scenario angry_caller
```

Mock mode tests the evaluation framework itself, NOT the actual agent. For live agent testing, use the ElevenLabs Agent Testing UI or CLI.

Nightly evaluation framework tests run via GitHub Actions (see `.github/workflows/evals.yml`).

## Development

```bash
make install      # Install all dependencies
make dev          # Start dev server
make test         # Run tests
make lint         # Run ruff linter
make typecheck    # Run mypy
make format       # Format code
make ci           # Full CI pipeline
```

## Deployment

### Fly.io

```bash
# Install Fly CLI
curl -L https://fly.io/install.sh | sh

# Launch (primary_region is lhr in fly.toml)
fly launch

# Required secrets (API_SECRET_KEY must be ≥32 characters; STAFF_TRANSFER_NUMBER
# must be a real E.164 number, not a +1555 placeholder)
fly secrets set \
  POSTGRES_HOST=... \
  POSTGRES_USER=... \
  POSTGRES_PASSWORD=... \
  POSTGRES_DB=... \
  API_SECRET_KEY="$(openssl rand -hex 32)" \
  STAFF_TRANSFER_NUMBER=+44... \
  ELEVENLABS_API_KEY=... \
  ELEVENLABS_WEBHOOK_SECRET=... \
  WEBHOOK_BASE_URL=https://your-app.fly.dev

fly deploy

# Run migrations against the production database
fly ssh console -C "alembic upgrade head"
```

### Environment Checklist

- [ ] Set all required env vars in production (including `WEBHOOK_BASE_URL`)
- [ ] `API_SECRET_KEY` is at least 32 characters
- [ ] `STAFF_TRANSFER_NUMBER` is a real staff line (not `+1555…`)
- [ ] Configure `ELEVENLABS_WEBHOOK_SECRET` for HMAC
- [ ] Run `alembic upgrade head` after deploy
- [ ] Set up PostgreSQL with proper credentials
- [ ] Enable HTTPS (automatic on Fly.io)
- [ ] Configure rate limits for production traffic

## Trade-offs & Design Decisions

### Why PostgreSQL Exclusion Constraint for Double-Booking?

Application-level checks have race conditions. PostgreSQL's `EXCLUDE USING gist` constraint provides atomic, database-level enforcement of non-overlapping time ranges per staff member.

### Why Reliability Utilities Not Wired In?

The `app/core/reliability.py` module provides retry decorators, timeout wrappers, and latency tracking. These are ready to wire into external service calls (ElevenLabs, etc.) but are not enabled by default to keep the codebase simple for review. For production, wrap external calls with `@with_retry` and use `RateLimiter` on high-traffic endpoints.

### Why Optional Twilio?

The primary path uses ElevenLabs' native SIP trunk with Zadarma. Twilio is kept as an optional dependency for teams already using it, but is not required.

### Why Mock Mode for Evaluations?

The evaluation runner tests the framework itself (scenario parsing, scorecard generation) without requiring API keys. For testing actual agent behavior, use the ElevenLabs Agent Testing UI or CLI directly.

### Why Structured Errors with "spoken" Field?

Voice agents can't show JSON to callers. Each error includes a human-friendly "spoken" message for the agent to read aloud, maintaining a good user experience even during errors.

### Limitations

- Cancel/reschedule require `X-Caller-Phone` matching the booking owner; GET by booking ID still only needs the tool API key (acceptable for a demo).
- Rate limiting and retry utilities exist but are not wired into routes by default.
- Eval runner mock mode tests the framework only; live agent tests use `elevenlabs agents test <agent_id>`.

## How I'd Roll This Out for a Customer

1. **Discovery Call**: Understand their current phone workflow, peak hours, common caller requests, and integration needs (calendar, CRM).

2. **Pilot Setup** (1-2 days):
   - Deploy VoiceDesk instance
   - Configure phone number routing
   - Seed their services, staff, and hours
   - Upload FAQ content to Knowledge Base

3. **Testing** (1 week):
   - Internal testing with staff
   - Run evaluation scenarios
   - Tune agent prompts for their terminology

4. **Soft Launch** (2 weeks):
   - Route overflow calls to AI
   - Monitor transcripts via Admin API
   - Gather feedback and iterate

5. **Full Rollout**:
   - Gradually increase AI-handled call percentage
   - Set up alerts on handoff rate and errors
   - Weekly review of outcomes and missed intents

6. **Ongoing**:
   - Monthly review of evaluation scores
   - Knowledge base updates for new questions
   - Feature expansion (outbound reminders, waitlist)

## License

MIT License - see [LICENSE](LICENSE) for details.
