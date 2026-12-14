#!/usr/bin/env bash
# verify.sh - drive an isolated VoiceDesk instance and record evidence.
#
# Subcommands:
#   up                       build + start an isolated stack, migrate, seed, wait until usable
#   doctor                   read-only check: is this instance worth driving?
#   api [opts] METHOD PATH   call the API as the voice agent / admin would; records evidence
#   webhook [opts] PATH FILE send a signed ElevenLabs webhook; records evidence
#   payload post-call CONV_ID CALLER_PHONE [TOOL_NAME]   write a post-call payload, print its path
#   sql "SELECT ..."         read-only SQL against the instance database; records evidence
#   get DOTTED.PATH          print a field from the last response body (e.g. slots.0.staff_id)
#   logs [PATTERN]           save API container logs to evidence; print lines matching PATTERN
#   evidence                 print this run's evidence directory
#   down                     stop and delete the instance (containers, volume, image); keeps evidence
#
# Environment (all optional):
#   VERIFY_PROJECT        compose project name, must start with "voicedesk-verify" (default voicedesk-verify)
#   VERIFY_API_PORT       host port for the API (default 8010)
#   VERIFY_EVIDENCE_ROOT  where evidence directories are created (default <repo>/.verify/evidence)
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(git -C "$SKILL_DIR" rev-parse --show-toplevel)"
PROJECT="${VERIFY_PROJECT:-voicedesk-verify}"
API_PORT="${VERIFY_API_PORT:-8010}"
BASE="http://127.0.0.1:${API_PORT}"
API_KEY="verify-api-key-not-a-secret"
WEBHOOK_SECRET="verify-webhook-secret-not-a-secret"
STATE_DIR="$REPO/.verify/state/$PROJECT"
STATE="$STATE_DIR/state.env"
EVID_ROOT="${VERIFY_EVIDENCE_ROOT:-$REPO/.verify/evidence}"
# Paths whose contents end up in the image; used to detect a stale build.
BUILD_PATHS=(app agent alembic alembic.ini scripts pyproject.toml Dockerfile docker-compose.yml)

die() { echo "verify.sh: $*" >&2; exit 1; }

# Refuse any project name that could be the developer's own stack ("voicedesk").
case "$PROJECT" in
  voicedesk-verify*) ;;
  *) die "VERIFY_PROJECT must start with 'voicedesk-verify' (got '$PROJECT'). This guard keeps 'down' away from the dev stack." ;;
esac

dc() {
  VERIFY_API_PORT="$API_PORT" docker compose -p "$PROJECT" --project-directory "$REPO" \
    -f "$REPO/docker-compose.yml" -f "$SKILL_DIR/compose.verify.yml" "$@"
}

need_tools() {
  local t
  for t in docker curl openssl python3 git; do
    command -v "$t" >/dev/null 2>&1 || die "missing required tool: $t"
  done
  docker info >/dev/null 2>&1 || die "Docker is not running"
}

fingerprint() {
  (
    cd "$REPO"
    {
      git rev-parse HEAD
      git diff HEAD -- "${BUILD_PATHS[@]}"
      git ls-files -o --exclude-standard -- "${BUILD_PATHS[@]}" | while IFS= read -r f; do
        shasum "$f"
      done
    } | shasum | cut -c1-12
  )
}

load_state() {
  [ -f "$STATE" ] || die "no instance started by this harness for project '$PROJECT'. Run: verify.sh up"
  # shellcheck disable=SC1090
  . "$STATE"
  [ "${STATE_API_PORT:-}" = "$API_PORT" ] || die "instance was started on port ${STATE_API_PORT:-?}; set VERIFY_API_PORT=${STATE_API_PORT:-?}"
  EVID="$STATE_EVIDENCE"
  mkdir -p "$EVID"
}

# next_file LABEL EXT -> prints a numbered evidence path
next_file() {
  local n
  n=$(find "$EVID" -maxdepth 1 -type f -name '[0-9][0-9][0-9]-*' | wc -l | tr -d ' ')
  printf '%s/%03d-%s.%s\n' "$EVID" "$((n + 1))" "$1" "$2"
}

slug() { printf '%s' "$1" | tr -c 'A-Za-z0-9._-' '-' | sed 's/--*/-/g; s/^-//; s/-$//' | cut -c1-60; }

psql_ro() {
  dc exec -T -e PGOPTIONS='-c default_transaction_read_only=on' postgres \
    psql -U voicedesk -d voicedesk -v ON_ERROR_STOP=1 -At -F ' | ' -c "$1"
}

seed_counts() {
  # Counts the seeded rows, not all rows: recipes legitimately add customers and bookings.
  psql_ro "select (select count(*) from services) || ' services, ' || (select count(*) from staff) || ' staff, ' || (select count(*) from customers where phone in ('+442079460001','+442079460002','+447700900123','+447700900456')) || ' seeded customers'" 2>/dev/null
}

cmd_up() {
  need_tools
  [ -f "$STATE" ] && die "an instance for '$PROJECT' already exists. Run 'verify.sh doctor' to reuse it or 'verify.sh down' to remove it."
  if curl -s -o /dev/null --max-time 2 "$BASE/" 2>/dev/null; then
    die "port $API_PORT already answers HTTP and was not started by this harness. Pick another: VERIFY_API_PORT=8011 (and a different VERIFY_PROJECT for a parallel run)."
  fi

  local run_id evid
  run_id="$(date +%Y%m%d-%H%M%S)-$PROJECT"
  evid="$EVID_ROOT/$run_id"
  mkdir -p "$evid" "$STATE_DIR"
  # Write state before starting anything so 'down' can clean up a failed launch.
  {
    echo "STATE_RUN_ID=$run_id"
    echo "STATE_API_PORT=$API_PORT"
    echo "STATE_EVIDENCE=$evid"
    echo "STATE_FINGERPRINT=$(fingerprint)"
    echo "STATE_HEAD=$(git -C "$REPO" rev-parse --short HEAD)"
  } >"$STATE"
  EVID="$evid"

  echo "[up] building and starting project '$PROJECT' (API on $BASE)"
  dc up -d --build >"$EVID/setup-compose.log" 2>&1 || { tail -20 "$EVID/setup-compose.log" >&2; die "compose up failed. Log: $EVID/setup-compose.log. Then run: verify.sh down"; }

  echo "[up] waiting for /healthz"
  local i ok=0
  for i in $(seq 1 60); do
    if curl -sf --max-time 3 "$BASE/healthz" 2>/dev/null | grep -q '"database":"ok"'; then ok=1; break; fi
    sleep 2
  done
  [ "$ok" = 1 ] || { dc logs --no-color --tail 40 api >&2 || true; die "API did not become healthy in 120s. Then run: verify.sh down"; }

  echo "[up] running migrations"
  dc exec -T api alembic upgrade head >"$EVID/setup-migrate.log" 2>&1 || { tail -20 "$EVID/setup-migrate.log" >&2; die "migrations failed. Then run: verify.sh down"; }
  echo "[up] seeding"
  dc exec -T api python scripts/seed.py >"$EVID/setup-seed.log" 2>&1 || { tail -20 "$EVID/setup-seed.log" >&2; die "seed failed. Then run: verify.sh down"; }

  local counts
  counts="$(seed_counts)"
  [ "$counts" = "5 services, 3 staff, 4 seeded customers" ] || die "unexpected seed state: '$counts' (want '5 services, 3 staff, 4 seeded customers'). Then run: verify.sh down"

  echo "[up] READY  base=$BASE  project=$PROJECT  build=$(git -C "$REPO" rev-parse --short HEAD)"
  echo "[up] evidence: $EVID"
}

cmd_doctor() {
  need_tools
  load_state
  local fail=0 out code
  check() { # check NAME ok|fail DETAIL
    if [ "$2" = ok ]; then printf '  ok    %-22s %s\n' "$1" "$3"; else printf '  FAIL  %-22s %s\n' "$1" "$3"; fail=1; fi
  }
  echo "doctor: project=$PROJECT base=$BASE run=$STATE_RUN_ID"

  out="$(dc ps --status running --services 2>/dev/null | sort | tr '\n' ' ')"
  [ "$out" = "api postgres " ] && check containers ok "api, postgres running" || check containers fail "running services: '${out}' (want api, postgres)"

  out="$(dc port api 8000 2>/dev/null || true)"
  [ "$out" = "127.0.0.1:$API_PORT" ] && check port-owner ok "$out is our api container" || check port-owner fail "api publishes '${out}', expected 127.0.0.1:$API_PORT"

  out="$(curl -s --max-time 5 "$BASE/healthz" 2>/dev/null || true)"
  printf '%s' "$out" | grep -q '"database":"ok"' && check healthz ok "$out" || check healthz fail "got: ${out:-no response}"

  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 -H "X-API-Key: $API_KEY" "$BASE/admin/outcomes" 2>/dev/null || true)"
  [ "$code" = 200 ] && check auth-valid ok "test key accepted (200)" || check auth-valid fail "GET /admin/outcomes with test key returned $code"
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$BASE/admin/outcomes" 2>/dev/null || true)"
  [ "$code" = 401 ] && check auth-enforced ok "no key rejected (401)" || check auth-enforced fail "GET /admin/outcomes without key returned $code"

  out="$(curl -s --max-time 5 -X POST -H 'Content-Type: application/json' -d '{}' "$BASE/webhooks/elevenlabs/post-call" 2>/dev/null || true)"
  printf '%s' "$out" | grep -q 'missing_signature' && check webhook-secret ok "configured (unsigned request rejected)" || check webhook-secret fail "unsigned webhook returned: $out"

  out="$(dc exec -T api alembic current 2>/dev/null | tail -1 || true)"
  printf '%s' "$out" | grep -q '(head)' && check migrations ok "$out" || check migrations fail "alembic current: '${out}'"

  out="$(seed_counts || true)"
  [ "$out" = "5 services, 3 staff, 4 seeded customers" ] && check seed ok "$out" || check seed fail "got '${out}'"

  out="$(fingerprint)"
  [ "$out" = "$STATE_FINGERPRINT" ] && check build-current ok "image matches checkout ($STATE_HEAD, $out)" || check build-current fail "checkout changed since 'up' (built $STATE_FINGERPRINT, now $out). Run: verify.sh down && verify.sh up"

  if [ "$fail" = 0 ]; then echo "doctor: HEALTHY"; else echo "doctor: NOT HEALTHY - do not drive this instance"; exit 1; fi
}

cmd_api() {
  load_state
  local label="" use_key=1 key="$API_KEY" data="" expect="" method path
  local -a headers=()
  while [ $# -gt 0 ]; do
    case "$1" in
      -l) label="$2"; shift 2 ;;
      -d) data="$2"; shift 2 ;;
      -H) headers+=("$2"); shift 2 ;;
      --no-key) use_key=0; shift ;;
      --key) key="$2"; shift 2 ;;
      --expect) expect="$2"; shift 2 ;;
      -*) die "api: unknown option $1" ;;
      *) break ;;
    esac
  done
  [ $# -eq 2 ] || die "usage: verify.sh api [-l LABEL] [-d JSON] [-H 'Name: value']... [--no-key|--key K] [--expect CODE] METHOD PATH"
  method="$1"; path="$2"
  [ -n "$label" ] || label="$(slug "$method-$path")"

  local -a args=(-sS --max-time 30 -X "$method" -o "$STATE_DIR/last_body" -w '%{http_code}')
  [ "$use_key" = 1 ] && args+=(-H "X-API-Key: $key")
  local h
  for h in ${headers[@]+"${headers[@]}"}; do args+=(-H "$h"); done
  [ -n "$data" ] && args+=(-H 'Content-Type: application/json' --data-binary "$data")

  local code file
  code="$(curl "${args[@]}" "$BASE$path")" || die "api: request failed (is the instance up? run verify.sh doctor)"
  echo "$code" >"$STATE_DIR/last_status"
  file="$(next_file "$(slug "$label")" txt)"
  {
    echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ)  run=$STATE_RUN_ID"
    echo ">>> $method $BASE$path"
    [ "$use_key" = 1 ] && echo ">>> X-API-Key: <test key>" || echo ">>> (no X-API-Key)"
    for h in ${headers[@]+"${headers[@]}"}; do echo ">>> $h"; done
    [ -n "$data" ] && echo ">>> body: $data"
    echo "<<< HTTP $code"
    cat "$STATE_DIR/last_body"; echo
  } >"$file"
  echo "HTTP $code"
  cat "$STATE_DIR/last_body"; echo
  echo "[evidence] $file" >&2
  if [ -n "$expect" ] && [ "$code" != "$expect" ]; then
    echo "EXPECTATION FAILED: wanted HTTP $expect, got $code" | tee -a "$file" >&2
    exit 1
  fi
}

cmd_get() {
  [ $# -eq 1 ] || die "usage: verify.sh get DOTTED.PATH   (e.g. customer_id, slots.0.staff_id)"
  [ -f "$STATE_DIR/last_body" ] || die "get: no previous response"
  python3 - "$1" "$STATE_DIR/last_body" <<'PY'
import json, sys
path, file = sys.argv[1], sys.argv[2]
cur = json.load(open(file))
for part in path.split("."):
    try:
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    except (KeyError, IndexError, ValueError):
        sys.exit(f"verify.sh get: '{path}' not found in last response (failed at '{part}')")
print(cur if isinstance(cur, str) else json.dumps(cur))
PY
}

cmd_sql() {
  load_state
  [ $# -eq 1 ] || die 'usage: verify.sh sql "SELECT ..."   (read-only)'
  local out file
  out="$(psql_ro "$1")" || die "sql: query failed (the connection is read-only by design)"
  file="$(next_file "sql" txt)"
  { echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ)  run=$STATE_RUN_ID"; echo ">>> SQL (read-only): $1"; echo "<<<"; echo "$out"; } >"$file"
  echo "$out"
  echo "[evidence] $file" >&2
}

cmd_payload() {
  load_state
  [ "${1:-}" = "post-call" ] && [ $# -ge 3 ] || die "usage: verify.sh payload post-call CONV_ID CALLER_PHONE [TOOL_NAME]"
  local out="$EVID/payload-$(slug "$2").json"
  python3 - "$2" "$3" "${4:-}" >"$out" <<'PY'
import json, sys, time
conv, caller, tool = sys.argv[1], sys.argv[2], sys.argv[3]
turns = [
    {"role": "agent", "message": "Thank you for calling. How can I help?", "time_in_call_secs": 0},
    {"role": "user", "message": "I'd like to check my appointment.", "time_in_call_secs": 4},
]
if tool:
    turns.append({
        "role": "agent", "message": "One moment.", "time_in_call_secs": 9,
        "tool_calls": [{"tool_name": tool, "tool_id": "tool_verify", "request_id": "req_verify_1",
                        "params_as_json": json.dumps({"source": "verify.sh"})}],
        "tool_results": [{"request_id": "req_verify_1", "result_value": "{\"ok\": true}"}],
    })
print(json.dumps({
    "type": "post_call_transcription",
    "event_timestamp": int(time.time()),
    "data": {
        "agent_id": "agent_verify",
        "conversation_id": conv,
        "status": "done",
        "transcript": turns,
        "metadata": {"start_time_unix_secs": int(time.time()) - 120, "call_duration_secs": 95,
                     "phone_call": {"external_number": caller}},
        "analysis": {"call_successful": "success",
                     "transcript_summary": "Verification call generated by verify.sh."},
    },
}))
PY
  echo "$out"
}

cmd_webhook() {
  load_state
  local label="" mode=good path file
  while [ $# -gt 0 ]; do
    case "$1" in
      -l) label="$2"; shift 2 ;;
      --bad-sig) mode=bad; shift ;;
      --no-sig) mode=none; shift ;;
      --stale) mode=stale; shift ;;
      -*) die "webhook: unknown option $1" ;;
      *) break ;;
    esac
  done
  [ $# -eq 2 ] || die "usage: verify.sh webhook [-l LABEL] [--bad-sig|--no-sig|--stale] PATH JSON_FILE"
  path="$1"; file="$2"
  [ -f "$file" ] || die "webhook: no such file $file"
  [ -n "$label" ] || label="webhook-$(slug "$path")"

  local t secret sig
  t="$(date +%s)"; secret="$WEBHOOK_SECRET"
  [ "$mode" = stale ] && t=$((t - 3600))
  [ "$mode" = bad ] && secret="wrong-secret"
  # ElevenLabs signs "<timestamp>.<raw body>" with HMAC-SHA256; header is "t=<ts>,v0=<hex>".
  sig="$({ printf '%s.' "$t"; cat "$file"; } | openssl dgst -sha256 -hmac "$secret" -hex | sed 's/^.*= *//')"

  local -a args=(-sS --max-time 30 -X POST -o "$STATE_DIR/last_body" -w '%{http_code}' -H 'Content-Type: application/json' --data-binary "@$file")
  [ "$mode" != none ] && args+=(-H "elevenlabs-signature: t=$t,v0=$sig")
  local code out
  code="$(curl "${args[@]}" "$BASE$path")" || die "webhook: request failed (run verify.sh doctor)"
  echo "$code" >"$STATE_DIR/last_status"
  out="$(next_file "$(slug "$label")" txt)"
  {
    echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ)  run=$STATE_RUN_ID"
    echo ">>> POST $BASE$path"
    echo ">>> signature mode: $mode (t=$t)"
    echo ">>> body file: $file"
    echo "<<< HTTP $code"
    cat "$STATE_DIR/last_body"; echo
  } >"$out"
  echo "HTTP $code"
  cat "$STATE_DIR/last_body"; echo
  echo "[evidence] $out" >&2
}

cmd_logs() {
  load_state
  local file="$EVID/logs-api.txt"
  dc logs --no-color api >"$file" 2>&1 || true
  if [ $# -ge 1 ]; then grep -E -- "$1" "$file" | tail -40 || echo "(no log lines match '$1')"; else tail -40 "$file"; fi
  echo "[evidence] $file" >&2
}

cmd_evidence() { load_state; echo "$EVID"; }

cmd_down() {
  need_tools
  local evid=""
  if [ -f "$STATE" ]; then
    # shellcheck disable=SC1090
    . "$STATE"; evid="$STATE_EVIDENCE"
    mkdir -p "$evid"
    dc logs --no-color api >"$evid/logs-api-final.txt" 2>&1 || true
  fi
  # Scoped to this compose project only: its containers, its volume, its locally built image.
  dc down -v --rmi local --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$STATE_DIR"
  local left
  left="$(docker ps -a --filter "label=com.docker.compose.project=$PROJECT" -q | wc -l | tr -d ' ')"
  [ "$left" = 0 ] || die "down: $left container(s) of project '$PROJECT' still exist"
  echo "[down] project '$PROJECT' removed (containers, volume, image)"
  [ -n "$evid" ] && echo "[down] evidence kept: $evid"
  return 0
}

sub="${1:-}"; [ $# -gt 0 ] && shift
case "$sub" in
  up) cmd_up "$@" ;;
  doctor) cmd_doctor "$@" ;;
  api) cmd_api "$@" ;;
  get) cmd_get "$@" ;;
  sql) cmd_sql "$@" ;;
  payload) cmd_payload "$@" ;;
  webhook) cmd_webhook "$@" ;;
  logs) cmd_logs "$@" ;;
  evidence) cmd_evidence "$@" ;;
  down) cmd_down "$@" ;;
  *) sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
