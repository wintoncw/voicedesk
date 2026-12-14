---
name: verify-voicedesk
description: Drive a real, isolated VoiceDesk instance (the FastAPI voice-receptionist API) over HTTP the way its users do - the ElevenLabs voice agent's tool calls, signed ElevenLabs webhooks, and staff admin requests - and capture evidence. Use to prove a change to bookings, customers, webhooks, admin call logs, auth, migrations or seed data actually works, or when asked to verify, smoke-test, or demo VoiceDesk end to end.
---

# Verify VoiceDesk

VoiceDesk has no UI. Its users are machines and staff talking HTTP:

- the **ElevenLabs voice agent**, which calls tool endpoints (`/customers`, `/bookings`, `/handoff`) with an `X-API-Key` header while a caller is on the phone;
- **ElevenLabs itself**, which posts HMAC-signed webhooks (`/webhooks/elevenlabs/*`) after a call;
- **staff**, who read call logs and stats from `/admin/*` with an `X-API-Key` header.

This skill starts a throwaway copy of the whole stack (API + Postgres) and drives those three paths with one helper, `verify.sh`. Everything below is run from the repo root.

```bash
V=.claude/skills/verify-voicedesk/verify.sh
```

What this skill cannot reach: a real phone call. Speech, the ElevenLabs agent's prompt and tool selection, SIP transfer and Zadarma/Twilio telephony need live credentials and a public URL. A proof from this skill covers the HTTP boundary the agent and ElevenLabs call, not the conversation. Say so in any report.

## Launch

```bash
$V up
```

`up` builds the image from the current checkout, starts a Compose project named `voicedesk-verify` (separate containers, volume and image from the dev stack), waits for `/healthz` to report `"database":"ok"`, runs `alembic upgrade head`, runs `scripts/seed.py`, and confirms the seed landed. It takes about 25 seconds with a warm Docker cache and longer on a cold one (the first build downloads the Python image and dependencies).

Ready means this line, and nothing earlier:

```
[up] READY  base=http://127.0.0.1:8010  project=voicedesk-verify  build=<short sha>
```

A healthy `/healthz` alone is not ready: the tables do not exist until the migrations run, and there are no services or staff to book until the seed runs.

The instance always starts from an empty database. Fixed facts about it:

| Thing | Value |
| --- | --- |
| Base URL | `http://127.0.0.1:8010` |
| API key (tool and admin endpoints) | `verify-api-key-not-a-secret` (added by `verify.sh api` automatically) |
| Webhook signing secret | `verify-webhook-secret-not-a-secret` (used by `verify.sh webhook`) |
| Phone region / timezone | `GB` / `Europe/London` |
| Seeded customers | John Smith `+442079460001`, Maria Garcia `+442079460002`, Wei Zhang `+447700900123`, Emily Johnson `+447700900456` |
| Seeded services | General Consultation (30 min), Annual Physical (60), Follow-up Visit (15), Vaccination (15), Lab Work (15) |
| Seeded staff | Dr. Sarah Chen, Dr. Michael Rodriguez, Nurse Practitioner Lisa Park (Mon-Fri only) |
| Seeded bookings | 3, on the next two days |

IDs are random UUIDs on every launch. Never hard-code one; look them up (see Drive).

The dev stack (`docker compose up` in the repo root, ports 8000 and 5433, your `.env` keys, your data) is a different Compose project. This skill never starts, stops, reads or writes it, and `verify.sh` refuses any project name that does not start with `voicedesk-verify`.

**Two instances side by side:** give each its own project and port.

```bash
VERIFY_PROJECT=voicedesk-verify-b VERIFY_API_PORT=8011 $V up
```

Every later command for that instance needs the same two variables. Postgres publishes no host port, so only the API port can collide.

## Doctor

Run this first whenever anything looks off, and before driving an instance you did not just launch:

```bash
$V doctor
```

It is read-only and exits non-zero if any line says `FAIL`. It checks that both containers are running, that port 8010 is published by this project's API container, that `/healthz` reports the database ok, that the test key is accepted and a missing key is rejected, that the webhook secret is configured, that migrations are at head, that the seed is present, and that the image was built from the current checkout.

`build-current FAIL` means the code changed after `up`. The image copies the code in at build time, so the running API is stale. Run `$V down && $V up`. Do not drive a stale instance and report the result as proof of the new code.

## Drive

Four commands cover every path. Each one prints the result and writes an evidence file.

**Call the API** as the voice agent or staff would:

```bash
$V api [-l LABEL] [-d JSON] [-H 'Name: value']... [--no-key | --key KEY] [--expect CODE] METHOD PATH
```

```bash
$V api GET '/customers/lookup?phone=%2B442079460001'
$V api -l create-customer -d '{"name":"Verify Caller","phone":"07700 900777"}' POST /customers
$V api -H 'X-Caller-Phone: +442079460001' DELETE "/bookings/$BK"
$V api --no-key --expect 401 GET /admin/stats
```

It prints `HTTP <code>` and the body. `--expect` makes the command fail when the status differs. URL-encode `+` as `%2B` in query strings; a bare `+` arrives as a space.

**Read a field from the last response** (dotted path, list indexes allowed):

```bash
CUST=$($V get customer_id)
STAFF=$($V get slots.0.staff_id)
```

**Query the database read-only**, to find IDs the API does not list and to confirm side effects:

```bash
SVC=$($V sql "select id from services where name='General Consultation'")
$V sql "select status, starts_at from bookings where id='$BK'"
```

The connection is forced read-only. Writes go through the API, as they do for real users.

**Send a signed ElevenLabs webhook:**

```bash
P=$($V payload post-call conv_verify_001 +442079460001 create_booking)   # writes a payload file, prints its path
$V webhook /webhooks/elevenlabs/post-call "$P"
$V webhook --bad-sig /webhooks/elevenlabs/post-call "$P"                 # also: --no-sig, --stale
```

`payload post-call CONV_ID CALLER_PHONE [TOOL_NAME]` builds a `post_call_transcription` event. `webhook` signs the exact file bytes the way ElevenLabs does (`t=<unix>,v0=<hmac-sha256 of "<t>.<body>">` in the `elevenlabs-signature` header).

Recipes for each feature, with the responses to expect, are in [`features/`](features/README.md). Start from `features/README.md`. A proof that drives one convenient endpoint is incomplete when the map lists other entry points for the same feature.

Interactive API docs are at `http://127.0.0.1:8010/docs` while the instance is up (debug mode only).

## Evidence

Every `api`, `webhook` and `sql` call writes a numbered file with the request, the status and the full response:

```bash
$V evidence     # prints the directory, e.g. .verify/evidence/20261215-025113-voicedesk-verify
$V logs handoff_requested    # saves all API logs to logs-api.txt, prints matching lines
```

The directory also holds `setup-*.log` from the launch, generated webhook payloads, and `logs-api-final.txt` written by `down`. `.verify/` is git-ignored.

Proof standards for this app:

- **Use the real path.** Drive tool endpoints with `api`, webhooks with `webhook`. Never insert rows to fake a state, and never call service functions directly. The only test-only inputs are the fixed key and secret.
- **Capture the action and the result.** A `201` from `POST /bookings` is the action. Follow it with a second, independent read: `GET /bookings/{id}`, the customer lookup's `upcoming_bookings`, or the slot disappearing from `/bookings/availability`.
- **Verify side effects in the database.** Confirm the row with `sql` (status, times, `idempotency_key`, `customer_id` link). For webhooks, confirm the `call_logs` row and then that `/admin/calls` shows it.
- **Prove refusals as well as successes** where the change touches them: no key gives 401, wrong caller phone gives 403, a taken slot gives 409, a bad signature gives 401.
- **Label what you prove.** Use `-l` so evidence files are findable, and name the feature ID from the map in your report.
- **Nothing external is mocked or called.** The instance has no ElevenLabs API key, so it cannot place calls or sync agents. `/handoff` only logs; it does not transfer anything.

## Cleanup

```bash
$V down
```

`down` removes only what `up` created: the `voicedesk-verify` project's containers, its database volume and its locally built image. It is scoped by Compose project name, never by process or container name pattern. It first saves the API logs into the evidence directory, and it leaves the evidence directory in place. It prints the evidence path when it finishes.

Run `down` after every run, including failed ones. A failed `up` leaves a half-started project; `down` clears it. Within a run, undo your own mutations through the API when a later step needs the baseline (cancel bookings you created); customers and call logs have no delete endpoint, so use fresh phone numbers and conversation IDs instead, or relaunch.

## Helpers

- `verify.sh` - the harness. `$V` with no arguments prints its usage. Needs `docker` (running), `curl`, `openssl`, `python3`, `git`.
- `compose.verify.yml` - Compose overrides used by `verify.sh`: API on `127.0.0.1:8010`, no host port for Postgres, fixed test key and webhook secret, `GB` region.
- `features/` - the feature map. Keep it current with `/pstack:maintain-verification-skill`.

## Gotchas

- **Two error shapes.** Domain errors (`customer_not_found`, `slot_unavailable`, `booking_not_found`) return `{"error": ..., "spoken": ...}` at the top level. Errors raised as plain HTTP exceptions (`duplicate_phone`, `ownership_denied`, `invalid_uuid`, auth and signature failures) nest the same fields under `"detail"`. Read the right depth: `$V get error` or `$V get detail.error`.
- **Times are UTC in responses** (`...Z`) but working hours are London time. They match in winter and differ by an hour in summer.
- **The seed's "tomorrow" bookings follow the container clock (UTC)**, which can be a different date from your machine's.
- **The API logs every SQL statement** in this mode. `logs PATTERN` is the practical way to find an application log line.
