# VoiceDesk Demo Script

A 2-minute walkthrough demonstrating VoiceDesk's core capabilities.

## Setup Before Recording

1. Have the API running locally: `make dev`
2. Seed sample data: `make seed`
3. Have the admin dashboard open: `http://localhost:8000/docs`
4. Terminal ready for curl commands

---

## Demo Script (2 minutes)

### 0:00-0:10 - Introduction

> "VoiceDesk is a voice AI receptionist for service businesses. Let me show you how it works."

### 0:10-0:30 - Architecture Overview

> "When a caller dials your number, Zadarma routes it via SIP to ElevenLabs, which handles speech. The AI agent calls our API for booking operations and customer lookup."

*Show architecture diagram from README*

### 0:30-0:50 - Check Availability

> "First, let's check availability. The agent can ask our API what slots are open."

```bash
curl -s http://localhost:8000/bookings/availability \
  -H "X-API-Key: voicedesk-demo-key" | jq '.[:3]'
```

*Show response with available time slots*

### 0:50-1:10 - Create Booking

> "When a caller wants to book, the agent creates a booking with conflict protection."

```bash
# Pick a weekday within BOOKING_WINDOW_DAYS and opening hours.
# Use +00:00 in winter (GMT) or +01:00 in summer (BST).
# Example: next Tuesday 10:00 London time —
#   starts_at=$(date -u -d 'next Tuesday 10:00' +%Y-%m-%dT%H:%M:%S+00:00)  # GNU date
curl -s -X POST http://localhost:8000/bookings \
  -H "X-API-Key: voicedesk-demo-key" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_id": "<customer-id>",
    "service_id": "<service-id>",
    "staff_id": "<staff-id>",
    "starts_at": "<future-date>T10:00:00+00:00"
  }' | jq '.'
```

*Show created booking response*

### 1:10-1:25 - Customer Lookup

> "The agent identifies callers by phone number."

```bash
# URL-encode + as %2B in the query string
curl -s "http://localhost:8000/customers/lookup?phone=%2B442079460001" \
  -H "X-API-Key: voicedesk-demo-key" | jq '.'
```

*Show customer details with booking history*

### 1:25-1:40 - Error Handling

> "If a caller asks for an unavailable time, the agent gets a speakable error."

```bash
# Reuse the same future starts_at as the successful booking above to demo conflict
curl -s -X POST http://localhost:8000/bookings \
  -H "X-API-Key: voicedesk-demo-key" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_id": "<customer-id>",
    "service_id": "<service-id>",
    "staff_id": "<staff-id>",
    "starts_at": "<future-date>T10:00:00+00:00"
  }' | jq '.spoken'
```

*Show "spoken" error message for double-booking*

### 1:40-1:55 - Admin Dashboard

> "After calls, transcripts appear in the admin dashboard."

*Show GET /admin/stats output or Swagger UI*

```bash
curl -s http://localhost:8000/admin/stats \
  -H "X-API-Key: voicedesk-demo-key" | jq '.'
```

*Show call statistics*

### 1:55-2:00 - Wrap Up

> "VoiceDesk handles booking, lookup, and FAQ queries 24/7. It routes complex requests to humans, keeps transcripts for review, and runs evaluations nightly. Thanks for watching!"

---

## Alternative Demo Paths

### If showing evaluations (add 30 seconds)

> "The project includes 15 evaluation scenarios testing angry callers, ambiguous dates, and Chinese language support."

```bash
uv run python -m evals.runner --scenario angry_caller
```

*Show evaluation result*

### If showing Knowledge Base (add 30 seconds)

> "FAQ answers come from the Knowledge Base. Here's how to upload content."

```bash
uv run python -m agent.knowledge_base upload docs/knowledge-base/clinic-faq.md
```

*Show successful upload*

### If showing agent sync (add 30 seconds)

> "The agent definition is code, synced via the ElevenLabs SDK."

```bash
uv run python -m agent.sync_agent --dry-run
```

*Show agent configuration output*

---

## Tips for Recording

1. Use a clean terminal with large font
2. Pre-configure API key as environment variable
3. Have sample IDs ready in a text file for quick paste
4. Practice the curl commands beforehand
5. Keep jq piping consistent for pretty output
