#!/usr/bin/env bash
# Helper for the verify-topst-nav skill. Works with macOS bash 3.2. Talks to the replay worker on loopback only.
# Usage: verify.sh <preflight|launch|doctor|snap|await|command|flow|cleanup> [args]
set -euo pipefail

REPO="${TOPST_VERIFY_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd -P)}"
PORT="${TOPST_VERIFY_PORT:-8766}"
BASE="http://127.0.0.1:$PORT"
STATE_ROOT="$REPO/.verify/run"
EVIDENCE_ROOT="$REPO/.verify/evidence"
CURRENT="$STATE_ROOT/current"
READY_TIMEOUT_S="${TOPST_VERIFY_READY_S:-30}"
RELAUNCH_S="${TOPST_VERIFY_RELAUNCH_S:-0.5}"  # stands in for RestartSec=3, which only systemd applies
VIEW_KEYS='["session_id","capture","seq","route_visible","route_status","reason","person","obstacle_count","route_points","rejects","path","motion_clearance"]'

# Short names for /view fields (BUILD_PLAN.md › P0 › ViewState JSON). Any other name, dotted for nesting
# (rejects.CRC_MISMATCH), is read as is.
view_path() {
  case "$1" in
    session) echo "session_id" ;;
    visible) echo "route_visible" ;;
    status)  echo "route_status" ;;
    motion)  echo "motion_clearance" ;;
    *)       echo "$1" ;;
  esac
}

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

# Exit statuses of the worker processes of the current run, one per line, oldest first.
exits() { [ -f "$CURRENT/exits" ] && cat "$CURRENT/exits" || true; }

preflight() {
  local missing="" t stubs
  if [ ! -f "$REPO/Makefile" ] || ! grep -qE '^replay:' "$REPO/Makefile"; then
    missing="$missing\n  - Makefile target 'replay' (P0)"
  fi
  [ -x "$REPO/.venv/bin/python" ] || missing="$missing\n  - .venv/bin/python (uv venv, P0)"
  [ -f "$REPO/src/topst_nav/__main__.py" ] || missing="$missing\n  - src/topst_nav/__main__.py: python -m topst_nav replay (P4)"
  [ -f "$REPO/src/topst_nav/replay/run.py" ] || missing="$missing\n  - src/topst_nav/replay/run.py: the replay runner (P4)"
  stubs="$(cd "$REPO" && grep -l 'raise NotImplementedError' src/topst_nav/core/*.py 2>/dev/null | tr '\n' ' ' || true)"
  [ -z "$stubs" ] || missing="$missing\n  - stub bodies still raise NotImplementedError: $stubs(P1-P3)"
  for t in curl python3 lsof make; do
    command -v "$t" >/dev/null || missing="$missing\n  - tool '$t' on PATH"
  done
  if [ -n "$missing" ]; then
    printf 'NOT RUNNABLE in %s: missing%b\n' "$REPO" "$missing" >&2
    exit 3
  fi
  echo "preflight ok: $REPO"
}

# Start the worker in its own process group. The loop is the replay stand-in for systemd's Restart=always:
# a worker that exits 0 (Restart) is started again on the same port; any other status (1 = CaptureEnded,
# or a crash) ends the loop, so the fault stays visible instead of being relaunched.
start_worker() {
  [ ! -e "$CURRENT" ] || die "REFUSED: run $(cat "$CURRENT/id") is still up. Run cleanup first." 4
  if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1; then
    die "REFUSED: port $PORT has a listener this skill did not start. Set TOPST_VERIFY_PORT or stop it yourself." 4
  fi
  local id run ev pid cmd
  # Run the Makefile's own replay recipe, but not under make: make reports any failing recipe as 2, and the
  # worker's status (0 Restart, 1 CaptureEnded) is the evidence.
  cmd="$(cd "$REPO" && make -s -n replay PORT="$PORT" "$@")" || die "FAILED: make -n replay $*" 6
  id="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  run="$STATE_ROOT/$id"; ev="$EVIDENCE_ROOT/$id"
  mkdir -p "$run" "$ev"
  echo "$id" > "$run/id"
  : > "$run/exits"
  set -m
  (
    set +e
    cd "$REPO"
    n=0
    while :; do
      n=$((n + 1))
      echo "== verify.sh: worker start $n: $cmd"
      sh -c "exec $cmd"
      st=$?
      echo "== verify.sh: worker exit $st"
      echo "$st" >> "$run/exits"
      [ "$st" -eq 0 ] || exit "$st"
      sleep "$RELAUNCH_S"
    done
  ) >"$ev/worker.log" 2>&1 &
  pid=$!
  set +m
  echo "$pid" > "$run/pgid"
  ln -sfn "$run" "$CURRENT"
}

launch() {
  preflight
  start_worker "$@"
  local id ev pgid tmp deadline seq0="" seq session first=""
  id="$(current_run)"; ev="$(evidence_dir)"; pgid="$(cat "$CURRENT/pgid")"
  tmp="$(mktemp)"
  deadline=$(( $(date +%s) + READY_TIMEOUT_S ))
  # Every process start mints a session and begins in STARTING (Core › Capture transitions); ready means LIVE
  # with a session and a rising seq, not only that the port answers.
  while [ "$(date +%s)" -lt "$deadline" ]; do
    kill -0 "$pgid" 2>/dev/null || { rm -f "$tmp"; tail -20 "$ev/worker.log" >&2; die "FAILED: replay exited before LIVE (exits: $(exits | tr '\n' ' ')). Log: $ev/worker.log. Run cleanup." 6; }
    if fetch_view "$tmp" 2>/dev/null; then
      [ -n "$first" ] || { first=1; cp "$tmp" "$ev/$(next_n "$ev")-boot.view.json"; }
      if [ "$(jget "$tmp" capture)" = "LIVE" ]; then
        seq="$(jget "$tmp" seq)"; session="$(jget "$tmp" session_id)"
        if [ -n "$seq0" ] && [ "$seq" != "null" ] && [ "$seq0" != "null" ] && [ "$seq" -gt "$seq0" ] && [ "$session" != "<missing>" ]; then
          cp "$tmp" "$ev/$(next_n "$ev")-ready.view.json"; rm -f "$tmp"
          echo "ready: run $id at $BASE (pgid $pgid, session $session, seq $seq0 -> $seq)"
          echo "evidence: $ev"
          return 0
        fi
        seq0="$seq"
      fi
    fi
    sleep 0.1
  done
  rm -f "$tmp"
  die "FAILED: not LIVE with a session and a rising seq after ${READY_TIMEOUT_S}s. Log: $ev/worker.log. Run cleanup." 6
}

doctor() {
  local run pgid lpid lpgid tmp a b fail=0
  run="$(current_run)"; pgid="$(cat "$CURRENT/pgid")"
  kill -0 "$pgid" 2>/dev/null && echo "ok   process group $pgid alive" || { echo "FAIL process group $pgid is gone (exits: $(exits | tr '\n' ' '))"; fail=1; }
  lpid="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1 || true)"
  if [ -z "$lpid" ]; then echo "FAIL nothing listens on $PORT"; fail=1
  else
    lpgid="$(ps -o pgid= -p "$lpid" | tr -d ' ')"
    [ "$lpgid" = "$pgid" ] && echo "ok   port $PORT owned by pid $lpid in our group" || { echo "FAIL port $PORT owned by pid $lpid (group $lpgid), not ours"; fail=1; }
  fi
  tmp="$(mktemp)"
  if fetch_view "$tmp" 2>/dev/null; then
    echo "ok   /view parses: capture=$(jget "$tmp" capture) session=$(jget "$tmp" session_id) seq=$(jget "$tmp" seq)"
    python3 -I -c 'import json,sys; k=list(json.load(open(sys.argv[1]))); sys.exit(k != json.loads(sys.argv[2]))' "$tmp" "$VIEW_KEYS" \
      && echo "ok   /view keys are the 12 ViewState keys in order" || { echo "FAIL /view keys differ from $VIEW_KEYS"; fail=1; }
    [ "$(jget "$tmp" path)" = "[]" ] && echo "ok   path is []" || { echo "FAIL path is not []"; fail=1; }
    [ "$(jget "$tmp" motion_clearance)" = "null" ] && echo "ok   motion_clearance is null" || { echo "FAIL motion_clearance is not null"; fail=1; }
    a="$(jget "$tmp" seq)"
    sleep 1
    fetch_view "$tmp" 2>/dev/null && b="$(jget "$tmp" seq)" || b="$a"
    [ "$a" != "$b" ] && echo "ok   frames advance ($a -> $b)" || echo "warn seq did not advance in 1s ($a); expected only in STARTING or the stall scenario"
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

# matches <got> <want>: want is a value, none (null or absent), a|b (any of), !x (not x) or >N (a number above N).
matches() {
  local got="$1" want="$2" alt
  case "$want" in
    none) [ "$got" = "null" ] || [ "$got" = "<missing>" ]; return ;;
    \!*) [ "$got" != "${want#!}" ]; return ;;
    \>*) [ "$got" -gt "${want#>}" ] 2>/dev/null; return ;;
    *\|*)
      for alt in $(echo "$want" | tr '|' ' '); do [ "$got" = "$alt" ] && return 0; done
      return 1 ;;
    *) [ "$got" = "$want" ] ;;
  esac
}

# await <field> <want> [timeout_s]. For seq a plain number means "reaches at least". `await session new`
# waits for a session other than the one the last `command restart` saw, and checks the new one starts seq at 0.
await() {
  local field="${1:?await <field> <value> [timeout_s]}" want="${2:?value}" timeout="${3:-10}" path tmp deadline got="" old="" s ev
  path="$(view_path "$field")"
  if [ "$path" = "session_id" ] && [ "$want" = "new" ]; then
    [ -f "$CURRENT/restart_from" ] || die "await session new needs an earlier 'command restart'" 2
    old="$(cat "$CURRENT/restart_from")"; want="!$old"
  fi
  tmp="$(mktemp)"; deadline=$(( $(date +%s) + timeout ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    # Between a Restart's exit and the relaunch /view gets no reply (Viewer › Commands); keep polling.
    if fetch_view "$tmp" 2>/dev/null; then
      got="$(jget "$tmp" "$path")"
      if matches "$got" "$want" || { [ "$path" = "seq" ] && [ "$got" -ge "$want" ] 2>/dev/null; }; then
        if [ -n "$old" ]; then
          ev="$(evidence_dir)"; cp "$tmp" "$ev/$(next_n "$ev")-new-session.view.json"
          s="$(jget "$tmp" seq)"
          [ "$s" = "null" ] || [ "$s" -lt 10 ] || { rm -f "$tmp"; die "FAILED: new session $got starts at seq $s, not 0 (Core › Session)" 8; }
          rm -f "$tmp"; echo "ok session $old -> $got, first seq $s (exits so far: $(exits | tr '\n' ' '))"; return 0
        fi
        rm -f "$tmp"; echo "ok $field=$got ($want)"; return 0
      fi
    elif [ -n "$(exits | grep -v '^0$' || true)" ]; then
      rm -f "$tmp"; die "FAILED: the worker exited $(exits | tail -1) and was not relaunched. Log: $(evidence_dir)/worker.log" 8
    fi
    sleep 0.05
  done
  rm -f "$tmp"
  die "TIMEOUT: $field stayed '$got', wanted '$want' after ${timeout}s" 8
}

# command <kind>: POST /command {"kind": kind}. restart is the only kind Pi160 accepts (200 {"result":"ok"});
# any other body gets 400 {"result":"rejected","reason":"BAD_COMMAND"} and never reaches step().
command_() {
  local kind="${1:?command <restart|other kind>}" ev n code
  ev="$(evidence_dir)"; n="$(next_n "$ev")"
  fetch_view "$ev/$n-$kind.before.view.json" || die "FAILED: GET /view" 7
  python3 -I -c 'import json,sys; print(json.dumps({"kind": sys.argv[1]}))' "$kind" > "$ev/$n-$kind.request.json"
  LAST_RESPONSE="$ev/$n-$kind.response.json"
  [ "$kind" != "restart" ] || jget "$ev/$n-$kind.before.view.json" session_id > "$CURRENT/restart_from"
  code="$(curl -sS --max-time 3 -X POST -H 'Content-Type: application/json' \
    --data-binary @"$ev/$n-$kind.request.json" -o "$LAST_RESPONSE" -w '%{http_code}' "$BASE/command" || echo 000)"
  echo "kind=$kind http=$code result=$(jget "$LAST_RESPONSE" result 2>/dev/null || echo '<unparsed>') reason=$(jget "$LAST_RESPONSE" reason 2>/dev/null || echo '-')"
  if [ "$kind" = "restart" ]; then
    [ "$code" = "200" ] && [ "$(jget "$LAST_RESPONSE" result)" = "ok" ] || die "FAILED: Restart must answer 200 {\"result\":\"ok\"} in every state (Core › Commands)" 8
  fi
}

cleanup() {
  [ -e "$CURRENT" ] || { echo "nothing to clean"; return 0; }
  local id pgid ev i
  id="$(cat "$CURRENT/id")"; pgid="$(cat "$CURRENT/pgid")"; ev="$EVIDENCE_ROOT/$id"
  cp "$CURRENT/exits" "$ev/exits" 2>/dev/null || true
  if kill -0 -- "-$pgid" 2>/dev/null; then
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

# The view that tells each scenario apart (src/topst_nav/replay/scenarios.py), as await arguments.
telling() {
  case "$1" in
    clear)         echo "route_visible true" ;;
    person)        echo "reason person" ;;
    no_reference)  echo "reason recalibrate" ;;
    crc_bad)       echo "rejects.CRC_MISMATCH >0" ;;
    empty)         echo "rejects.EMPTY >0" ;;
    wall)          echo "reason no_path" ;;
    board_timeout) echo "reason missing_reply" ;;
    stall)         echo "reason missing_reply|stale" ;;
    *) die "no flow for scenario '$1' (capture_end has its own: flow capture_end)" 2 ;;
  esac
}

# flow <scenario>: launch, the telling view, Restart, a new session from seq 0, the telling view again, cleanup.
flow() {
  local sc="${1:?flow <scenario>}" t
  if [ "$sc" = "capture_end" ]; then
    preflight; start_worker SCENARIO=capture_end
    local deadline=$(( $(date +%s) + READY_TIMEOUT_S ))
    while [ "$(date +%s)" -lt "$deadline" ] && [ -z "$(exits)" ]; do sleep 0.1; done
    [ "$(exits | head -1)" = "1" ] || { local e; e="$(exits | tr '\n' ' ')"; cleanup; die "FAILED: capture_end exits '$e', want 1 (Core › Capture transitions)" 8; }
    echo "ok capture_end exited 1"; cleanup; return 0
  fi
  t="$(telling "$sc")" || return 2
  ( launch SCENARIO="$sc" ) || { cleanup; return 6; }
  # shellcheck disable=SC2086
  ( await $t 10 ) || { cleanup; return 8; }
  ( snap "$sc" ) || { cleanup; return 7; }
  ( await path '[]' 1 && await motion_clearance none 1 ) || { cleanup; return 8; }
  ( command_ restart ) || { cleanup; return 8; }
  ( await session new 15 ) || { cleanup; return 8; }
  # shellcheck disable=SC2086
  ( await $t 10 ) || { cleanup; return 8; }
  ( snap "$sc-after-restart" ) || { cleanup; return 7; }
  cleanup
  echo "flow $sc ok"
}

sub="${1:-}"; [ $# -gt 0 ] && shift
case "$sub" in
  preflight) preflight ;;
  launch)    launch "$@" ;;
  doctor)    doctor ;;
  snap)      snap "$@" ;;
  await)     await "$@" ;;
  command)   command_ "$@" ;;
  flow)      rc=0; for s in "$@"; do flow "$s" || { rc=$?; echo "flow $s FAILED ($rc)" >&2; }; done; exit "$rc" ;;
  cleanup)   cleanup ;;
  *) die "usage: verify.sh <preflight|launch [SCENARIO=name ...]|doctor|snap <label>|await <field> <value> [timeout_s]|command <restart>|flow <scenario ...>|cleanup>" 2 ;;
esac
