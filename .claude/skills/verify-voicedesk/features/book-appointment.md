# Book an appointment

During a call the voice agent asks which times are free for a service and books the one the caller picks. A retried request must not create a second appointment, and a time that is already taken must be refused.

## Sub-features

- `book-availability` lists free future slots for a service, per staff member.
- `book-create` creates a confirmed booking for a customer, service, staff member and start time.
- `book-slot-consumed` removes the booked time from availability.
- `book-idempotent` returns the original booking when the same request is retried with the same key.
- `book-conversation-key` treats a retry within the same conversation as the same booking.
- `book-conflict` refuses a second booking for the same staff member and time.
- `book-invalid` refuses malformed IDs and times in the past.

## How to get to it (user POV)

- The voice agent calls `GET /bookings/availability` with optional `service_id`, `staff_id`, `date` and `days` (1 to 14).
- The voice agent calls `POST /bookings`, optionally with an `Idempotency-Key` header.
- The voice agent calls `POST /bookings` with an `X-Conversation-ID` header and no explicit key.

## Driving it with verify.sh

Preconditions:

- `$V doctor` reports `doctor: HEALTHY`.
- Shell variables are set by the first three bullets below; run them in one shell session.

- **Find the customer.** Run `$V api --expect 200 GET '/customers/lookup?phone=%2B447700900456'` then `CUST=$($V get customer_id)`. The customer is Emily Johnson.
- **Find the service.** Run `SVC=$($V sql "select id from services where name='General Consultation'")`. `$SVC` is a UUID. No endpoint lists services, so the database is the only source.
- **Ask for availability.** Run `$V api -l book-availability --expect 200 GET "/bookings/availability?service_id=$SVC&days=7"`, then `STAFF=$($V get slots.0.staff_id)` and `START=$($V get slots.0.starts_at)`. The body has a non-empty `slots` list, every slot has `"duration_minutes":30`, and `"days_checked":7`.
- **Book the first slot.** Run `$V api -l book-create --expect 201 -H 'Idempotency-Key: verify-book-1' -d "{\"customer_id\":\"$CUST\",\"service_id\":\"$SVC\",\"staff_id\":\"$STAFF\",\"starts_at\":\"$START\",\"notes\":\"verify run\"}" POST /bookings`, then `BK=$($V get id)`. The body has `"status":"confirmed"`, `"customer_name":"Emily Johnson"`, `"service_name":"General Consultation"`, and `ends_at` 30 minutes after `starts_at`.
- **Confirm from the customer's side.** Run `$V api --expect 200 GET '/customers/lookup?phone=%2B447700900456'`. `upcoming_bookings` contains an entry whose `booking_id` equals `$BK`.
- **Confirm the stored row.** Run `$V sql "select status, idempotency_key from bookings where id='$BK'"`. It prints `confirmed | verify-book-1`.
- **Confirm the slot is gone.** Run `$V api -l book-slot-consumed --expect 200 GET "/bookings/availability?service_id=$SVC&staff_id=$STAFF&days=7"`. `$V get slots.0.starts_at` no longer equals `$START`.
- **Retry with the same key.** Repeat the exact **Book the first slot** command with `-l book-idempotent`. It returns `HTTP 201` and `$V get id` equals `$BK`. `$V sql "select count(*) from bookings where idempotency_key='verify-book-1'"` prints `1`.
- **Book the same slot without a key.** Run `$V api -l book-conflict --expect 409 -d "{\"customer_id\":\"$CUST\",\"service_id\":\"$SVC\",\"staff_id\":\"$STAFF\",\"starts_at\":\"$START\"}" POST /bookings`. `$V get error` prints `slot_unavailable` and the body has a `spoken` sentence offering other times.
- **Retry within a conversation.** Take a new slot with `START2=$($V get slots.0.starts_at)` after re-running the **Confirm the slot is gone** command, then run this twice: `$V api -l book-conversation-key --expect 201 -H 'X-Conversation-ID: conv_verify_book' -d "{\"customer_id\":\"$CUST\",\"service_id\":\"$SVC\",\"staff_id\":\"$STAFF\",\"starts_at\":\"$START2\"}" POST /bookings`. Both calls return the same `id`; save it with `BK2=$($V get id)`.
- **Send a malformed ID.** Run `$V api -l book-invalid --expect 422 -d "{\"customer_id\":\"nope\",\"service_id\":\"$SVC\",\"staff_id\":\"$STAFF\",\"starts_at\":\"$START\"}" POST /bookings`. `$V get error` prints `validation_error`.
- **Book in the past.** Run `$V api --expect 400 -d "{\"customer_id\":\"$CUST\",\"service_id\":\"$SVC\",\"staff_id\":\"$STAFF\",\"starts_at\":\"2020-01-06T10:00:00Z\"}" POST /bookings`. `$V get error` prints `invalid_time_slot`.
- **Restore the baseline.** Run `$V api --expect 200 -H 'X-Caller-Phone: +447700900456' DELETE "/bookings/$BK"` and the same for `$BK2`. Both bodies have `"status":"cancelled"`.

## Gotchas

- Availability only returns future slots and staff work Monday to Friday, so `slots.0` is the next working slot, which may be days away after a Friday evening launch. Keep `days=7`.
- Slot times are printed in UTC; working hours are London time. Compare slots with each other, not with a clock time you expect.
- A retried request with the same key returns `201` again, not `200`. Prove idempotency by comparing the `id` and counting rows, not by the status code.
- A booking request does not check working hours. A time outside them is accepted if the staff member is free, so "not offered by availability" does not mean "refused by create".
- `slot_unavailable`, `invalid_time_slot` and `validation_error` are top-level errors (`$V get error`).
- Emily Johnson is used here because she has no seeded bookings. John Smith, Maria Garcia and Wei Zhang each have one.
