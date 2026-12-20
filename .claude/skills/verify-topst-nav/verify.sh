#!/usr/bin/env bash
# Helper for the verify-topst-nav skill. Usage: verify.sh <preflight|launch|doctor|snap|await|command|cleanup> [args]
# Works with macOS bash 3.2. Talks to the replay worker on loopback only.
set -euo pipefail

REPO="${TOPST_VERIFY_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd -P)}"
PORT="${TOPST_VERIFY_PORT:-8766}"
BASE="http://127.0.0.1:$PORT"
STATE_ROOT="$REPO/.verify/run"
EVIDENCE_ROOT="$REPO/.verify/evidence"
CURRENT="$STATE_ROOT/current"
READY_TIMEOUT_S="${TOPST_VERIFY_READY_S:-30}"

# ViewState and Outcome JSON paths. The design fixes what /view carries, not the
# wire names: replace these with the real names the first time /view exists.
# session and seq follow the names the design gives /view's ViewState (Viewer, Pi160 › Worker).
view_path() {
  case "$1" in
    capture)    echo "capture" ;;
    session)    echo "session" ;;
    seq)        echo "seq" ;;
    visible)    echo "route.visible" ;;
    reason)     echo "route.reason" ;;
    controls)   echo "controls" ;;
    rejects)    echo "rejects" ;;
    path)       echo "path" ;;
    motion)     echo "motion_clearance" ;;
    *)          echo "$1" ;;
  esac
}
OUTCOME_PATH="outcome"
OUTCOME_REASON_PATH="reason"
# A value the view leaves out (no session in STANDBY, Pi160 › Core; no seq while no frames flow, Viewer)
# may be JSON null or an absent key. `await <field> none` matches either.
absent() { case "$1" in null|"<missing>") return 0 ;; *) return 1 ;; esac; }

die() { echo "$1" >&2; exit "${2:-1}"; }

jget() {
  python3 -I -c '
import json, sys
v = json.load(open(sys.argv[1]))
for p in sys.argv[2].split("."):
    v = v.get(p, "<missing>") if isinstance(v, dict) else "<missing>"
print(v if isinstance(v, str) else json.dumps(v))
' "$1" "$2"
}

current_run() {
  [ -e "$CURRENT" ] || die "NO RUN: nothing launched by this skill is up. Run launch first." 5
  cat "$CURRENT/id"
}
evidence_dir() { echo "$EVIDENCE_ROOT/$(current_run)"; }
next_n() {
  local ev="$1" n=0
  [ -f "$ev/.step" ] && n="$(cat "$ev/.step")"
  n=$((10#$n + 1))
  echo "$n" > "$ev/.step"
  printf '%03d' "$n"
}

fetch_view() { curl -fsS --max-time 2 "$BASE/view" -o "$1"; }

preflight() {
  local missing="" t
  if [ ! -f "$REPO/Makefile" ] || ! grep -qE '^replay:' "$REPO/Makefile"; then
    missing="$missing\n  - Makefile target 'replay' (build order step 1)"
  fi
  [ -d "$REPO/src/topst_nav/io" ] || missing="$missing\n  - src/topst_nav/io/ (build order step 4)"
  [ -d "$REPO/src/topst_nav/replay" ] || missing="$missing\n  - src/topst_nav/replay/ (build order step 5)"
  for t in curl python3 lsof make; do
    command -v "$t" >/dev/null || missing="$missing\n  - tool '$t' on PATH"
  done
  if [ -n "$missing" ]; then
    printf 'NOT RUNNABLE in %s: missing%b\n' "$REPO" "$missing" >&2
    exit 3
  fi
  [ -d "$REPO/ui" ] || echo "note: ui/ is missing; drive /view and /command over HTTP only" >&2
  echo "preflight ok: $REPO"
}

launch() {
  preflight
  [ ! -e "$CURRENT" ] || die "REFUSED: run $(cat "$CURRENT/id") is still up. Run cleanup first." 4
  if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1; then
    die "REFUSED: port $PORT has a listener this skill did not start. Set TOPST_VERIFY_PORT or stop it yourself." 4
  fi
  local id run ev pid deadline tmp seq0="" seq session="" booted=""
  id="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  run="$STATE_ROOT/$id"; ev="$EVIDENCE_ROOT/$id"
  mkdir -p "$run" "$ev"
  echo "$id" > "$run/id"
  # make replay runs the worker directly, as development does, never under systemd.
  set -m
  ( cd "$REPO" && exec make replay PORT="$PORT" "$@" ) >"$ev/worker.log" 2>&1 &
  pid=$!
  set +m
  echo "$pid" > "$run/pgid"
  ln -sfn "$run" "$CURRENT"
  tmp="$(mktemp)"
  deadline=$(( $(date +%s) + READY_TIMEOUT_S ))
  # Every worker start is STANDBY with no session (Pi160 › Worker, Service). Wait for that view.
  while [ "$(date +%s)" -lt "$deadline" ]; do
    kill -0 "$pid" 2>/dev/null || { rm -f "$tmp"; tail -20 "$ev/worker.log" >&2; die "FAILED: replay exited before ready. Log: $ev/worker.log" 6; }
    if fetch_view "$tmp" 2>/dev/null && [ "$(jget "$tmp" "$(view_path capture)")" = "STANDBY" ]; then booted=1; break; fi
    sleep 0.3
  done
  [ -n "$booted" ] || { rm -f "$tmp"; die "FAILED: /view never showed STANDBY after ${READY_TIMEOUT_S}s. Log: $ev/worker.log. Run cleanup." 6; }
  cp "$tmp" "$ev/$(next_n "$ev")-standby.view.json"
  absent "$(jget "$tmp" "$(view_path session)")" \
    || { rm -f "$tmp"; die "FAILED: the boot view is STANDBY but carries a session; every start must have none (restart-in-standby). Run cleanup." 6; }
  command_ StartStream
  # Core › Rules › Commands: step() decides a Start at once, so a Start from STANDBY answers Ok, never later.
  [ "$(jget "$LAST_RESPONSE" "$OUTCOME_PATH" 2>/dev/null)" = "Ok" ] \
    || { rm -f "$tmp"; die "FAILED: StartStream from STANDBY did not answer Ok. Response: $LAST_RESPONSE. Run cleanup." 6; }
  while [ "$(date +%s)" -lt "$deadline" ]; do
    kill -0 "$pid" 2>/dev/null || { rm -f "$tmp"; tail -20 "$ev/worker.log" >&2; die "FAILED: replay exited before LIVE. Log: $ev/worker.log" 6; }
    if fetch_view "$tmp" 2>/dev/null && [ "$(jget "$tmp" "$(view_path capture)")" = "LIVE" ]; then
      seq="$(jget "$tmp" "$(view_path seq)")"; session="$(jget "$tmp" "$(view_path session)")"
      if [ -n "$seq0" ] && [ "$seq" != "$seq0" ] && ! absent "$seq" && ! absent "$session"; then
        cp "$tmp" "$ev/$(next_n "$ev")-ready.view.json"; rm -f "$tmp"
        echo "ready: run $id at $BASE (pgid $pid, session $session, seq $seq0 -> $seq)"
        echo "evidence: $ev"
        return 0
      fi
      seq0="$seq"
    fi
    sleep 0.3
  done
  rm -f "$tmp"
  die "FAILED: not LIVE with a session and advancing frames after ${READY_TIMEOUT_S}s. Log: $ev/worker.log. Run cleanup." 6
}

doctor() {
  local run pgid lpid lpgid tmp a b fail=0
  run="$(current_run)"; pgid="$(cat "$CURRENT/pgid")"
  kill -0 "$pgid" 2>/dev/null && echo "ok   process group $pgid alive" || { echo "FAIL process group $pgid is gone"; fail=1; }
  lpid="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1 || true)"
  if [ -z "$lpid" ]; then echo "FAIL nothing listens on $PORT"; fail=1
  else
    lpgid="$(ps -o pgid= -p "$lpid" | tr -d ' ')"
    [ "$lpgid" = "$pgid" ] && echo "ok   port $PORT owned by pid $lpid in our group" || { echo "FAIL port $PORT owned by pid $lpid (group $lpgid), not ours"; fail=1; }
  fi
  tmp="$(mktemp)"
  if fetch_view "$tmp" 2>/dev/null; then
    echo "ok   /view parses: capture=$(jget "$tmp" "$(view_path capture)") session=$(jget "$tmp" "$(view_path session)")"
    a="$(jget "$tmp" "$(view_path seq)")"
    [ "$(jget "$tmp" "$(view_path path)")" = "[]" ] || [ "$(jget "$tmp" "$(view_path path)")" = "<missing>" ] || { echo "FAIL path is not []"; fail=1; }
    case "$(jget "$tmp" "$(view_path motion)")" in null|"<missing>") ;; *) echo "FAIL motion_clearance is not null"; fail=1 ;; esac
    sleep 1
    fetch_view "$tmp" 2>/dev/null && b="$(jget "$tmp" "$(view_path seq)")" || b="$a"
    [ "$a" != "$b" ] && echo "ok   frames advance ($a -> $b)" || echo "warn seq did not advance in 1s ($a); fine in STANDBY, a fault in LIVE"
  else
    echo "FAIL GET $BASE/view"; fail=1
  fi
  rm -f "$tmp"
  echo "run $run, evidence $(evidence_dir)"
  return $fail
}

snap() {
  local label="${1:?snap <label>}" ev n
  ev="$(evidence_dir)"; n="$(next_n "$ev")"
  fetch_view "$ev/$n-$label.view.json" || die "FAILED: GET /view" 7
  echo "$ev/$n-$label.view.json"
}

await() {
  local field="${1:?await <field> <value> [timeout_s]}" want="${2:?value}" timeout="${3:-10}" tmp deadline got=""
  tmp="$(mktemp)"; deadline=$(( $(date +%s) + timeout ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if fetch_view "$tmp" 2>/dev/null; then
      got="$(jget "$tmp" "$(view_path "$field")")"
      [ "$got" = "$want" ] && { rm -f "$tmp"; echo "ok $field=$want"; return 0; }
      if [ "$want" = "none" ] && absent "$got"; then rm -f "$tmp"; echo "ok $field is none ($got)"; return 0; fi
      if [ "$field" = "seq" ] && [ "$got" -ge "$want" ] 2>/dev/null; then rm -f "$tmp"; echo "ok seq=$got (>= $want)"; return 0; fi
    fi
    sleep 0.1
  done
  rm -f "$tmp"
  die "TIMEOUT: $field stayed '$got', wanted '$want' after ${timeout}s" 8
}

# A Command carries only its kind, and the reply carries the outcome at once: Ok or Rejected(reason).
command_() {
  local kind="${1:?command <StartStream|StopStream>}" ev n code
  ev="$(evidence_dir)"; n="$(next_n "$ev")"
  fetch_view "$ev/$n-$kind.before.view.json" || die "FAILED: GET /view" 7
  python3 -I -c 'import json,sys; print(json.dumps({"kind": sys.argv[1]}))' "$kind" > "$ev/$n-$kind.request.json"
  LAST_RESPONSE="$ev/$n-$kind.response.json"
  code="$(curl -sS --max-time 3 -X POST -H 'Content-Type: application/json' \
    --data-binary @"$ev/$n-$kind.request.json" -o "$LAST_RESPONSE" -w '%{http_code}' "$BASE/command" || echo 000)"
  echo "kind=$kind http=$code outcome=$(jget "$LAST_RESPONSE" "$OUTCOME_PATH" 2>/dev/null || echo '<unparsed>') reason=$(jget "$LAST_RESPONSE" "$OUTCOME_REASON_PATH" 2>/dev/null || echo '-')"
}

cleanup() {
  [ -e "$CURRENT" ] || { echo "nothing to clean"; return 0; }
  local id pgid ev i
  id="$(cat "$CURRENT/id")"; pgid="$(cat "$CURRENT/pgid")"; ev="$EVIDENCE_ROOT/$id"
  if kill -0 "$pgid" 2>/dev/null; then
    # INT is Ctrl-C, which ends a worker run in a terminal and its children (Pi160 › Worker).
    kill -INT -- "-$pgid" 2>/dev/null || true
    for i in 1 2 3 4 5 6 7 8 9 10; do kill -0 -- "-$pgid" 2>/dev/null || break; sleep 0.3; done
    kill -KILL -- "-$pgid" 2>/dev/null || true
  fi
  rm -rf "$STATE_ROOT/$id"; rm -f "$CURRENT"
  if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1; then echo "warn port $PORT still has a listener; it is not ours to kill"; fi
  [ -d "$ev" ] || die "FAILED: evidence dir $ev vanished during cleanup" 9
  echo "cleaned run $id; evidence kept at $ev"
}

sub="${1:-}"; [ $# -gt 0 ] && shift
case "$sub" in
  preflight) preflight ;;
  launch)    launch "$@" ;;
  doctor)    doctor ;;
  snap)      snap "$@" ;;
  await)     await "$@" ;;
  command)   command_ "$@" ;;
  cleanup)   cleanup ;;
  *) die "usage: verify.sh <preflight|launch [MAKEVAR=value ...]|doctor|snap <label>|await <field> <value> [timeout_s]|command <StartStream|StopStream>|cleanup>" 2 ;;
esac
