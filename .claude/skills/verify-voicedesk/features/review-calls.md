# Review calls as staff

Staff review what the receptionist did: a list of recent calls with outcomes and summaries, the full detail and transcript of one call, and totals by outcome.

## Sub-features

- `calls-list` lists calls newest first with paging.
- `calls-filter` narrows the list by outcome or caller phone.
- `calls-detail` shows one call with its linked customer, tool calls and transcript.
- `calls-transcript` returns only the transcript of one call.
- `calls-stats` reports totals, counts by outcome and average duration.
- `calls-outcomes` lists the possible outcome values.
- `calls-auth` rejects admin requests without the admin key.

## How to get to it (user POV)

- Staff request `GET /admin/calls` with optional `page`, `page_size`, `outcome`, `caller_phone`, `start_date`, `end_date`.
- Staff request `GET /admin/calls/{id}`.
- Staff request `GET /admin/calls/{id}/transcript`.
- Staff request `GET /admin/stats`.
- Staff request `GET /admin/outcomes`.

## Driving it with verify.sh

Preconditions:

- `$V doctor` reports `doctor: HEALTHY`.
- Call logs only exist after a post-call webhook. Run the first bullet to create two; skip it if [Record a finished call](./record-call.md) already ran in this instance and use its conversation IDs.

- **Create two calls.** Run `P=$($V payload post-call conv_review_001 +442079460001 create_booking)`, `$V webhook /webhooks/elevenlabs/post-call "$P"`, `CALL=$($V get call_log_id)`, `P2=$($V payload post-call conv_review_002 +447700900999 cancel_booking)` and `$V webhook /webhooks/elevenlabs/post-call "$P2"`. Both print `"status":"processed"`.
- **List calls.** Run `$V api -l calls-list --expect 200 GET '/admin/calls?page_size=5'`. `$V get calls.0.conversation_id` prints `conv_review_002` (newest first), `$V get page` prints `1`, and the entry for `conv_review_001` has `"customer_name":"John Smith"` and `"outcome":"booking_made"`.
- **Page the list.** Run `$V api --expect 200 GET '/admin/calls?page_size=1&page=1'`. `$V get has_more` prints `true` and the `calls` list has one entry.
- **Filter by outcome.** Run `$V api -l calls-filter --expect 200 GET '/admin/calls?outcome=booking_cancelled'`. Every entry has `"outcome":"booking_cancelled"` and `conv_review_001` is absent.
- **Filter by caller.** Run `$V api --expect 200 GET '/admin/calls?caller_phone=%2B442079460001'`. Every entry has `"caller_phone":"+442079460001"`.
- **Open one call.** Run `$V api -l calls-detail --expect 200 GET "/admin/calls/$CALL"`. The body has `"conversation_id":"conv_review_001"`, `"duration_seconds":95`, `customer.name` equal to `John Smith`, a `tool_calls` list whose first entry has `"tool_name":"create_booking"`, and a non-empty `transcript`.
- **Read the transcript.** Run `$V api -l calls-transcript --expect 200 GET "/admin/calls/$CALL/transcript"`. `$V get conversation_id` prints `conv_review_001` and `transcript` contains `Thank you for calling`.
- **Read the statistics.** Run `$V api -l calls-stats --expect 200 GET /admin/stats`. `total_calls` equals `$V sql "select count(*) from call_logs"`, `calls_by_outcome` has `booking_made` and `booking_cancelled`, and `average_duration_seconds` is `95.0` when only harness payloads exist.
- **List outcome values.** Run `$V api -l calls-outcomes --expect 200 GET /admin/outcomes`. The `outcomes` list contains `booking_made`, `booking_rescheduled`, `booking_cancelled`, `inquiry_answered`, `handoff_requested`, `hung_up`, `error` and `unknown`.
- **Ask for a call that does not exist.** Run `$V api --expect 404 GET /admin/calls/00000000-0000-0000-0000-000000000000`. `$V get detail` prints `Call not found`.
- **Call without the key.** Run `$V api -l calls-auth --no-key --expect 401 GET /admin/stats`. `$V get detail.error` prints `authentication_required`.

## Gotchas

- A fresh instance has no calls: `/admin/stats` shows `"total_calls":0` and the list is empty. That is the baseline, not a failure.
- Totals depend on every webhook delivered earlier in the run. Compare against `$V sql` counts, never against a fixed number.
- `transcript` is a JSON string inside the JSON body, not a nested list. Search it as text.
- The instance uses one key for tool and admin endpoints. A deployment that sets a separate `ADMIN_API_KEY` rejects the tool key on `/admin/*`; this harness does not exercise that split.
- The missing-call error is a plain string under `detail` (`$V get detail`), unlike the structured errors elsewhere.
- `/admin/health` exists and returns `200` with the key; it says nothing about the database. Use `/healthz` or `$V doctor` for health.
