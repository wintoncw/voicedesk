# Record a finished call

When a phone call ends, ElevenLabs posts a signed summary of it to VoiceDesk. VoiceDesk checks the signature, stores the transcript and summary once, links the call to the customer when the caller's number is known, and works out what the call achieved.

## Sub-features

- `call-record` stores a signed post-call event as one call log.
- `call-link` links the call to the customer whose phone matches the caller.
- `call-outcome` derives the outcome from the tools the agent used during the call.
- `call-replay` acknowledges a repeated event without storing it twice.
- `call-signature` refuses an event with a missing, wrong or stale signature.
- `call-other-events` acknowledges audio and failure events without storing a call.

## How to get to it (user POV)

- ElevenLabs posts `post_call_transcription` events to `POST /webhooks/elevenlabs/post-call`.
- ElevenLabs posts `post_call_audio` events to `POST /webhooks/elevenlabs/audio`.
- ElevenLabs posts `call_initiation_failure` events to `POST /webhooks/elevenlabs/failure`.

## Driving it with verify.sh

Preconditions:

- `$V doctor` reports `doctor: HEALTHY` (its `webhook-secret` line confirms the signing secret is configured).
- No call log exists for `conv_verify_001` or `conv_verify_002`. Check with `$V sql "select count(*) from call_logs where elevenlabs_conversation_id like 'conv_verify_%'"`, which prints `0`.

- **Build the event.** Run `P=$($V payload post-call conv_verify_001 +442079460001 create_booking)`. `$P` is the path of a JSON file in the evidence directory describing a 95-second call from John Smith's number in which the agent used the `create_booking` tool.
- **Deliver it signed.** Run `$V webhook -l call-record /webhooks/elevenlabs/post-call "$P"`, then `CALL=$($V get call_log_id)`. It prints `HTTP 200` and `{"status":"processed","call_log_id":"<uuid>"}`.
- **Confirm the stored call.** Run `$V sql "select outcome, caller_phone, customer_id is not null, duration_seconds from call_logs where elevenlabs_conversation_id='conv_verify_001'"`. It prints `booking_made | +442079460001 | t | 95`. The `t` is the customer link.
- **Confirm staff can see it.** Run `$V api -l call-link --expect 200 GET "/admin/calls/$CALL"`. The body has `"conversation_id":"conv_verify_001"`, `"outcome":"booking_made"` and `customer.name` equal to `John Smith`.
- **Deliver it again.** Run `$V webhook -l call-replay /webhooks/elevenlabs/post-call "$P"`. It prints `HTTP 200` and `{"status":"already_processed"}`, and `$V sql "select count(*) from call_logs where elevenlabs_conversation_id='conv_verify_001'"` prints `1`.
- **Deliver with a wrong signature.** Run `$V webhook -l call-signature --bad-sig /webhooks/elevenlabs/post-call "$P"`. It prints `HTTP 401`; `$V get detail.error` prints `invalid_signature`.
- **Deliver with no signature.** Run `$V webhook --no-sig /webhooks/elevenlabs/post-call "$P"`. It prints `HTTP 401`; `$V get detail.error` prints `missing_signature`.
- **Deliver with an hour-old timestamp.** Run `$V webhook --stale /webhooks/elevenlabs/post-call "$P"`. It prints `HTTP 401`; `$V get detail.message` mentions the tolerance zone.
- **Record a call from an unknown number.** Run `P2=$($V payload post-call conv_verify_002 +447700900999 cancel_booking)` and `$V webhook -l call-outcome /webhooks/elevenlabs/post-call "$P2"`. It prints `HTTP 200` with `"status":"processed"`, and `$V sql "select outcome, customer_id is null from call_logs where elevenlabs_conversation_id='conv_verify_002'"` prints `booking_cancelled | t`.
- **Record a call with no tool use.** Run `P3=$($V payload post-call conv_verify_003 +442079460002)` and `$V webhook /webhooks/elevenlabs/post-call "$P3"`. `$V sql "select outcome from call_logs where elevenlabs_conversation_id='conv_verify_003'"` prints `inquiry_answered`.
- **Send the event to the wrong endpoint.** Run `$V webhook -l call-other-events /webhooks/elevenlabs/audio "$P"`. It prints `HTTP 200` and `"status":"ignored"`, and the count of call logs does not change.

## Gotchas

- Call logs cannot be deleted and are keyed by conversation ID. A conversation ID used earlier in the same instance returns `already_processed` and proves nothing new. Use a fresh ID or relaunch.
- A signature covers the exact bytes of the body. Always send the file `payload` wrote; reformatting the JSON makes a correctly signed request fail.
- Signature failures return `401`. A `500` with `webhook_not_configured` means the instance has no signing secret; run `$V doctor`.
- The webhook answers `200` even for events it ignores. Prove storage with the `call_logs` row and the admin view, never with the status code.
- Outcome detection looks at tool names in this order: any name containing `cancel`, then `reschedule`, then `handoff` or `transfer`, then exactly `create_booking`. A tool named `create_booking_v2` gives `inquiry_answered`.
- These payloads are built by the harness in ElevenLabs' documented shape. They are not captures of real calls, so they do not prove compatibility with a field ElevenLabs adds or renames.
