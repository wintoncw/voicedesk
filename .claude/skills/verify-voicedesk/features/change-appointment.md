# Change an appointment

A caller can ask the voice agent to read back, move or cancel an existing appointment. Moving and cancelling are only allowed when the caller's phone number matches the customer who owns the booking.

## Sub-features

- `change-read` returns a booking with customer, service and staff names.
- `change-reschedule` moves a booking to a new time, optionally with a different staff member.
- `change-cancel` marks a booking cancelled, records the reason, and frees the slot.
- `change-ownership` refuses a move or cancel with no caller phone or the wrong one.
- `change-conflict` refuses a move onto a time that is already booked.
- `change-missing` answers an unknown or malformed booking ID.

## How to get to it (user POV)

- The voice agent calls `GET /bookings/{id}`.
- The voice agent calls `PATCH /bookings/{id}` with the header `X-Caller-Phone: <caller's number>`.
- The voice agent calls `DELETE /bookings/{id}?reason=<text>` with the header `X-Caller-Phone: <caller's number>`.

## Driving it with verify.sh

Preconditions:

- `$V doctor` reports `doctor: HEALTHY`.
- Create a booking owned by Emily Johnson (`+447700900456`) first; this recipe never changes the seeded bookings. Run the first four bullets in one shell session.

- **Create the booking to change.** Run `$V api --expect 200 GET '/customers/lookup?phone=%2B447700900456'`, `CUST=$($V get customer_id)`, `SVC=$($V sql "select id from services where name='General Consultation'")`, `$V api --expect 200 GET "/bookings/availability?service_id=$SVC&days=7"`, `STAFF=$($V get slots.0.staff_id)`, `START=$($V get slots.0.starts_at)`, `NEWSTAFF=$($V get slots.4.staff_id)`, `NEWSTART=$($V get slots.4.starts_at)`, then `$V api --expect 201 -d "{\"customer_id\":\"$CUST\",\"service_id\":\"$SVC\",\"staff_id\":\"$STAFF\",\"starts_at\":\"$START\"}" POST /bookings` and `BK=$($V get id)`.
- **Read it back.** Run `$V api -l change-read --expect 200 GET "/bookings/$BK"`. The body has `"status":"confirmed"`, `"customer_name":"Emily Johnson"` and `starts_at` equal to `$START`.
- **Move it with no caller phone.** Run `$V api -l change-ownership --expect 403 -d "{\"new_starts_at\":\"$NEWSTART\"}" PATCH "/bookings/$BK"`. `$V get detail.error` prints `ownership_required`.
- **Move it as someone else.** Run `$V api --expect 403 -H 'X-Caller-Phone: +442079460001' -d "{\"new_starts_at\":\"$NEWSTART\"}" PATCH "/bookings/$BK"`. `$V get detail.error` prints `ownership_denied`, and `$V sql "select starts_at from bookings where id='$BK'"` still shows the original time.
- **Move it as the owner.** Run `$V api -l change-reschedule --expect 200 -H 'X-Caller-Phone: 07700 900456' -d "{\"new_starts_at\":\"$NEWSTART\",\"new_staff_id\":\"$NEWSTAFF\"}" PATCH "/bookings/$BK"`. The body has `starts_at` equal to `$NEWSTART`, `staff_id` equal to `$NEWSTAFF`, and the same `id`.
- **Confirm the move.** Run `$V api --expect 200 GET "/bookings/$BK"` and `$V api --expect 200 GET "/bookings/availability?service_id=$SVC&staff_id=$STAFF&days=7"`. The booking shows the new time, and `$V get slots.0.starts_at` equals `$START` again because the old slot is free.
- **Move onto a taken time.** John Smith's seeded booking is with Dr. Sarah Chen. Run `TAKEN=$($V sql "select to_char(b.starts_at at time zone 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') from bookings b join customers c on c.id=b.customer_id where c.phone='+442079460001' and b.status='confirmed' order by b.starts_at limit 1")` and `CHEN=$($V sql "select id from staff where name='Dr. Sarah Chen'")`, then `$V api -l change-conflict --expect 409 -H 'X-Caller-Phone: +447700900456' -d "{\"new_starts_at\":\"$TAKEN\",\"new_staff_id\":\"$CHEN\"}" PATCH "/bookings/$BK"`. `$V get error` prints `slot_unavailable`.
- **Cancel as someone else.** Run `$V api --expect 403 -H 'X-Caller-Phone: +442079460001' DELETE "/bookings/$BK"`. `$V get detail.error` prints `ownership_denied`.
- **Cancel as the owner.** Run `$V api -l change-cancel --expect 200 -H 'X-Caller-Phone: +447700900456' DELETE "/bookings/$BK?reason=verify%20cleanup"`. The body has `"status":"cancelled"` and `notes` ending in `Cancelled: verify cleanup`.
- **Confirm the cancellation.** Run `$V sql "select status from bookings where id='$BK'"` and `$V api --expect 200 GET '/customers/lookup?phone=%2B447700900456'`. The query prints `cancelled`, and `upcoming_bookings` has no entry with `booking_id` equal to `$BK`.
- **Ask for a booking that does not exist.** Run `$V api -l change-missing --expect 404 GET /bookings/00000000-0000-0000-0000-000000000000` and `$V api --expect 422 GET /bookings/not-a-uuid`. The first has top-level `"error":"booking_not_found"`; for the second `$V get detail.error` prints `invalid_uuid`.

## Gotchas

- `X-Caller-Phone` is compared after normalizing both numbers, so `07700 900456` and `+447700900456` both match. A US-style number never matches a seeded customer.
- Ownership errors are nested (`$V get detail.error`); `slot_unavailable` and `booking_not_found` are top-level (`$V get error`).
- `slots.4` may belong to a different staff member than `slots.0`. Always send `new_staff_id` with the staff ID from the same slot, or the move may hit that person's existing booking.
- Cancelling an already cancelled booking returns `200` with the same body. A `200` alone does not prove the cancel did anything; check the status before and after.
- A cancelled booking cannot be rescheduled (`400 invalid_time_slot`). Create a new one if a later step needs a live booking.
- Leave the three seeded bookings untouched. Other recipes rely on them.
