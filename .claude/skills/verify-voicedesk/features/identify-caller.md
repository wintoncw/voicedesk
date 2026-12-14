# Identify a caller

At the start of a call the voice agent looks the caller up by phone number and gets their details and upcoming appointments. If the caller is unknown, the agent registers them as a new customer.

## Sub-features

- `caller-lookup` returns a known customer with their upcoming bookings.
- `caller-lookup-local` finds the same customer from a number typed without a country code.
- `caller-unknown` answers an unknown number with a 404 and a spoken prompt to register.
- `caller-register` creates a customer and stores the phone in international format.
- `caller-duplicate` refuses a second customer with the same phone.
- `caller-auth` rejects any of these requests without the API key.

## How to get to it (user POV)

- The voice agent calls `GET /customers/lookup?phone=<number>` when a call starts.
- The voice agent calls `POST /customers` when a new caller wants to register.

## Driving it with verify.sh

Preconditions:

- `$V doctor` reports `doctor: HEALTHY`.
- No customer has phone `+447700900777`. Check with `$V sql "select count(*) from customers where phone='+447700900777'"`, which prints `0`.

- **Look up a known caller.** Run `$V api -l caller-lookup --expect 200 GET '/customers/lookup?phone=%2B442079460001'`. The body has `"name":"John Smith"`, `"phone":"+442079460001"` and one entry in `upcoming_bookings` with `"service":"General Consultation"`.
- **Look up with a local number.** Run `$V api -l caller-lookup-local --expect 200 GET '/customers/lookup?phone=020%207946%200001'`. The body is the same John Smith record with the same `customer_id`.
- **Look up an unknown caller.** Run `$V api -l caller-unknown --expect 404 GET '/customers/lookup?phone=%2B447700900999'`. The body has top-level `"error":"customer_not_found"` and a `spoken` sentence offering to register.
- **Register a new caller.** Run `$V api -l caller-register --expect 201 -d '{"name":"Verify Caller","phone":"07700 900777","email":"verify@example.com"}' POST /customers`. The body has `"phone":"+447700900777"` and a `customer_id`.
- **Confirm the registration.** Run `$V api --expect 200 GET '/customers/lookup?phone=%2B447700900777'`, then `$V sql "select name, phone from customers where phone='+447700900777'"`. The lookup returns `Verify Caller` with an empty `upcoming_bookings`; the query prints `Verify Caller | +447700900777`.
- **Register the same phone again.** Run `$V api -l caller-duplicate --expect 409 -d '{"name":"Verify Caller","phone":"+447700900777"}' POST /customers`. `$V get detail.error` prints `duplicate_phone`, and `$V sql "select count(*) from customers where phone='+447700900777'"` still prints `1`.
- **Call without the key.** Run `$V api -l caller-auth --no-key --expect 401 GET '/customers/lookup?phone=%2B442079460001'`. `$V get detail.error` prints `authentication_required`.
- **Call with a wrong key.** Run `$V api --key wrong --expect 401 GET '/customers/lookup?phone=%2B442079460001'`. `$V get detail.error` prints `invalid_api_key`.

## Gotchas

- A `+` in the query string must be written `%2B`. A bare `+` is read as a space and the number is then parsed as a local one.
- Numbers without a country code are read as UK numbers because the instance runs with region `GB`. A 10-digit US-style number will not match a seeded customer.
- Customers cannot be deleted through the API. Re-running the register step in the same instance returns 409; relaunch, or pick another unused `+4477009xxxxx` number and adjust the checks.
- The unknown-caller error is top-level (`$V get error`); the duplicate and auth errors are nested (`$V get detail.error`).
- `upcoming_bookings` only lists future, non-cancelled bookings, so its length depends on what earlier steps in the run created.
