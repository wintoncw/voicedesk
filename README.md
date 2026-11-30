# VoiceDesk

Voice AI receptionist built on [ElevenLabs Agents](https://elevenlabs.io/conversational-ai), designed for service businesses like clinics and salons.

A caller rings your Twilio number and reaches an AI receptionist that can check availability, book appointments, reschedule or cancel existing bookings, answer FAQs, and hand off to human staff when needed.

## Architecture

```mermaid
flowchart TB
    subgraph External["External Services"]
        Caller[📞 Caller]
        Twilio[Twilio]
        ElevenLabs[ElevenLabs Agents]
    end

    subgraph VoiceDesk["VoiceDesk API"]
        API[FastAPI]
        BookingService[Booking Service]
        CustomerService[Customer Service]
        DB[(PostgreSQL)]
    end

    Caller -->|Calls| Twilio
    Twilio -->|Routes to| ElevenLabs
    ElevenLabs -->|Tool webhooks| API
    ElevenLabs -->|Post-call webhook| API

    API --> BookingService
    API --> CustomerService
    BookingService --> DB
    CustomerService --> DB

    subgraph Tools["Agent Tools"]
        T1[check_availability]
        T2[create_booking]
        T3[reschedule_booking]
        T4[cancel_booking]
        T5[lookup_customer]
        T6[request_handoff]
    end

    ElevenLabs -.->|Calls| Tools
    Tools -.->|Via| API
```

## Features

- **Booking Management**: Check availability, create, reschedule, and cancel appointments
- **Customer Lookup**: Identify callers by phone number and retrieve their history
- **Idempotent Operations**: Safe retry handling with idempotency keys
- **Double-Booking Prevention**: Database-level exclusion constraint prevents conflicts
- **Structured Errors**: JSON responses include "spoken" text for the agent to say
- **HMAC Webhooks**: Secure post-call data ingestion with signature verification
- **Human Handoff**: Transfer to staff when needed

## Quick Start

### Prerequisites

- Python 3.12+
- PostgreSQL 16+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Docker (optional, for containerized setup)

### Option 1: Docker Compose (Recommended)

```bash
# Clone and start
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

### Option 2: Local Development

```bash
# Clone
git clone https://github.com/wintoncw/voicedesk.git
cd voicedesk

# Install dependencies
uv sync --all-extras

# Configure environment
cp .env.example .env
# Edit .env with your database credentials

# Start PostgreSQL (if not running)
# macOS: brew services start postgresql@16
# Linux: sudo systemctl start postgresql

# Create database
createdb voicedesk

# Run migrations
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
| `POSTGRES_PORT` | PostgreSQL port | `5432` |
| `POSTGRES_USER` | Database user | `voicedesk` |
| `POSTGRES_PASSWORD` | Database password | (required) |
| `POSTGRES_DB` | Database name | `voicedesk` |
| `API_SECRET_KEY` | Secret for API authentication | (required) |
| `ELEVENLABS_API_KEY` | ElevenLabs API key | |
| `ELEVENLABS_AGENT_ID` | ElevenLabs agent ID | |
| `ELEVENLABS_WEBHOOK_SECRET` | Secret for webhook HMAC | |
| `TWILIO_ACCOUNT_SID` | Twilio account SID | |
| `TWILIO_AUTH_TOKEN` | Twilio auth token | |
| `TWILIO_PHONE_NUMBER` | Twilio phone number | |
| `BUSINESS_NAME` | Name for voice prompts | `VoiceDesk Demo Clinic` |
| `BUSINESS_TIMEZONE` | Timezone for scheduling | `America/Los_Angeles` |
| `SLOT_DURATION_MINUTES` | Default slot duration | `30` |
| `BOOKING_WINDOW_DAYS` | Days ahead for booking | `14` |

## API Endpoints

### Tool Endpoints (require `X-API-Key` header)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/bookings/availability` | Check available time slots |
| `POST` | `/bookings` | Create a booking (supports `Idempotency-Key`) |
| `GET` | `/bookings/{id}` | Get booking details |
| `PATCH` | `/bookings/{id}` | Reschedule a booking |
| `DELETE` | `/bookings/{id}` | Cancel a booking |
| `GET` | `/customers/lookup?phone=` | Look up customer by phone |
| `POST` | `/handoff` | Request human handoff |

### Webhook Endpoints (require HMAC signature)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/webhooks/elevenlabs/post-call` | Receive post-call data |

### Health Check

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/healthz` | Health check (no auth) |

## Development

```bash
# Install all dependencies (including dev)
make install

# Run linters
make lint

# Run type checker
make typecheck

# Run tests
make test

# Run tests with coverage
make test-cov

# Format code
make format

# Full CI pipeline
make ci
```

## Project Structure

```
voicedesk/
├── app/                    # FastAPI application
│   ├── api/               # API endpoints
│   │   ├── bookings.py    # Booking CRUD
│   │   ├── customers.py   # Customer lookup
│   │   ├── handoff.py     # Human handoff
│   │   ├── health.py      # Health check
│   │   ├── schemas.py     # Pydantic models
│   │   └── webhooks.py    # ElevenLabs webhooks
│   ├── core/              # Core utilities
│   │   ├── config.py      # Settings
│   │   ├── database.py    # SQLAlchemy setup
│   │   ├── exceptions.py  # Structured errors
│   │   ├── logging.py     # structlog config
│   │   └── security.py    # Auth helpers
│   ├── models/            # SQLAlchemy models
│   │   ├── booking.py     # Booking with overlap constraint
│   │   ├── call_log.py    # Call transcripts
│   │   ├── customer.py    # Customer records
│   │   ├── service.py     # Services offered
│   │   └── staff.py       # Staff/providers
│   ├── services/          # Business logic
│   │   ├── booking_service.py
│   │   └── customer_service.py
│   └── main.py            # App entry point
├── agent/                  # ElevenLabs agent config
│   └── agent_config.py    # Agent definition as code
├── alembic/               # Database migrations
│   └── versions/
├── evals/                 # Evaluation scenarios (Day 7)
├── tests/                 # pytest tests
│   ├── unit/
│   └── integration/
├── scripts/               # Utility scripts
│   └── seed.py           # Sample data
├── docs/                  # Documentation
├── Dockerfile
├── docker-compose.yml
├── Makefile
└── pyproject.toml
```

## Roadmap

This project follows a 10-day build plan for the ElevenLabs FDE application:

| Day | Work | Status |
|-----|------|--------|
| 1-2 | Foundation: FastAPI, Postgres, booking API, CI | ✅ Done |
| 3 | ElevenLabs agent and tool sync | 🔲 Next |
| 4 | Twilio integration, Knowledge Base RAG, handoff | 🔲 |
| 5 | Post-call webhook with HMAC, CRM write-back | 🔲 |
| 6 | Reliability: timeouts, retries, spoken errors | 🔲 |
| 7 | 15 eval scenarios, scorecard, nightly CI | 🔲 |
| 8 | OpenTelemetry traces, admin dashboard | 🔲 |
| 9 | Deploy: secrets, Twilio signatures, rate limits | 🔲 |
| 10 | README polish, demo video, eval scorecard | 🔲 |

**Optional Week 2**: Outbound reminder calls, custom LLM integration.

## License

MIT License - see [LICENSE](LICENSE) for details.
