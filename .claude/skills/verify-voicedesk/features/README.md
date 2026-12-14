# VoiceDesk verification map

This directory is the maintained source for verifying the user-facing behavior of VoiceDesk. Read this index before driving the app, then use the matching feature file as the recipe. The harness is described in [`../SKILL.md`](../SKILL.md).

## Baseline preconditions

- Launch with `.claude/skills/verify-voicedesk/verify.sh up` and wait for the `[up] READY` line. The instance is at `http://127.0.0.1:8010`.
- Set `V=.claude/skills/verify-voicedesk/verify.sh` in the shell. Every recipe uses `$V`.
- Run `$V doctor` and require `doctor: HEALTHY`.
- The seed provides 4 customers, 5 services, 3 staff and 3 bookings. Seeded customer John Smith has phone `+442079460001`; Emily Johnson has `+447700900456` and no bookings.
- Never drive an instance that `$V doctor` does not report as started by this harness. The dev stack on port 8000 is off limits.

## Driving conventions

- Start every recipe from the baseline state unless its preconditions say otherwise.
- IDs are new UUIDs on every launch. Look them up with `$V get` or `$V sql`; never paste one from an earlier run.
- Treat every command as literal. Keep quoted values, headers and flags unchanged.
- Tool and admin requests go through `$V api`, which adds the test `X-API-Key`. Use `--no-key` only to prove that auth is enforced.
- Webhooks go through `$V webhook`, which signs the file it sends.
- `$V sql` is read-only and is for looking, never for setting up state.
- In query strings write `+` as `%2B`.
- Undo bookings you create by cancelling them through the API. Customers and call logs cannot be deleted, so use a phone number or conversation ID not used earlier in the run.

## Proof and skip reporting

- Capture the user action and the resulting state, not only the response to the action.
- API proof is the evidence file written by `$V api`: request, status and full body.
- Mutation proof includes a second read through a different endpoint and a `$V sql` row check.
- Webhook proof includes the webhook response, the `call_logs` row, and the same call seen through `/admin/calls`.
- Record the feature ID and entry point used with every artifact; `-l <feature-id>` puts it in the file name.
- Report an unreachable path with the attempted command and the unmet precondition.
- Do not report a skipped entry point as verified through a different path.
- Real phone calls, speech, agent tool selection and SIP transfer are outside this harness. Report them as not verified.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior. It then uses exactly four H2 sections in this order.

1. `Sub-features` lists short IDs with one line for each behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with verify.sh` starts with `Preconditions:` and uses labeled bullets that pair each user action with an exact command and observable result.
4. `Gotchas` lists traps that can waste or invalidate a verification run.

Keep implementation details out of the map. Name only user paths, stable handles, required state, commands, and observable proof.

## Features

- [Identify a caller](./identify-caller.md) covers customer lookup by phone, registering a new caller, duplicates, and API-key enforcement.
- [Book an appointment](./book-appointment.md) covers availability, booking creation, idempotent retries, and double-booking refusal.
- [Change an appointment](./change-appointment.md) covers reading, rescheduling and cancelling a booking, and caller-phone ownership checks.
- [Record a finished call](./record-call.md) covers the signed post-call webhook, replay and signature refusal, customer linking, and outcome detection.
- [Review calls as staff](./review-calls.md) covers the admin call list, filters, call detail, transcript, and statistics.

## Not yet mapped

- `POST /handoff` (logs a transfer request; observable only in the API logs via `$V logs handoff_requested`).
- `POST /webhooks/elevenlabs/audio` and `/webhooks/elevenlabs/failure` (acknowledge and log only).
- The optional Twilio voice route and the `agent/` scripts that sync the agent to ElevenLabs (need live credentials).
- `evals/runner.py` scenario evaluations.
