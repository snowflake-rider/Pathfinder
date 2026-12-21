#!/usr/bin/env bash
# Review proof "venv publish smoke test" (design doc: Verification › Venv smoke test) on a stand-in aarch64 host.
# Run from the Server at the repo root: bash tests/remote/proof3_arm64.sh. Exits non-zero on the first failure.
#
# 1. Copies the working tree (git ls-files, so no .venv, node_modules, .git or build output) to a fresh
#    $PROOF3_REMOTE_DIR/repo on $PROOF3_HOST, builds Pi160's venv the way docs/pi160-service.md › 설치 says
#    (uv sync --locked --no-dev --python 3.13: exactly uv.lock, plus topst_nav itself), reports wheel vs source
#    builds, checks the unit's own command runs from that venv before any uv run, runs uv run --locked pytest -q,
#    and runs the replay flows end to end.
# 2. Runs moq-relay 0.22.0 on this Server's Tailscale address (built once with cargo into $PROOF3_SCRATCH),
#    publishes from the remote with the repo's own io/video.py (replay --video), and has a subscriber on the
#    remote count the frames that came back through the relay for at least $PROOF3_PUBLISH_S seconds.
# Never touches a camera: the replay worker uses the fake BEV camera (src/topst_nav/replay/camera.py).
set -euo pipefail

HOST="${PROOF3_HOST:-pi@pi0805}"
REMOTE_DIR="${PROOF3_REMOTE_DIR:-pathfinder-proof3}"   # relative to the remote home; only this folder is written
SCRATCH="${PROOF3_SCRATCH:-/private/tmp/claude-$(id -u)/pathfinder-proof3}"
RELAY_VERSION="0.22.0"
RELAY_IP="${PROOF3_RELAY_IP:-$(tailscale ip -4 2>/dev/null | head -1)}"
RELAY_PORT="${PROOF3_RELAY_PORT:-4443}"
PUBLISH_S="${PROOF3_PUBLISH_S:-12}"          # how long the worker publishes; the pass bar is a 10 s span
MIN_SPAN_S=10
MIN_FPS="${PROOF3_MIN_FPS:-10}"
VIDEO_PORT="${PROOF3_VIDEO_PORT:-8767}"      # replay HTTP port for the publish run, off verify.sh's 8766
FLOWS="${PROOF3_FLOWS:-clear person no_reference crc_bad stall}"

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST")
RELAY_PID=""

say() { printf '\n== %s\n' "$*"; }
die() { echo "FAIL: $*" >&2; exit 1; }

cleanup() {
  local rc=$?
  if [ -n "$RELAY_PID" ] && kill -0 "$RELAY_PID" 2>/dev/null; then
    kill "$RELAY_PID" 2>/dev/null || true
    wait "$RELAY_PID" 2>/dev/null || true
  fi
  # Anything still running from the remote folder is ours (every process there is started by absolute path).
  "${SSH[@]}" "pkill -INT -f \"\$HOME/$REMOTE_DIR/\" 2>/dev/null; sleep 1; pkill -KILL -f \"\$HOME/$REMOTE_DIR/\" 2>/dev/null; cd \"\$HOME/$REMOTE_DIR/repo\" 2>/dev/null && [ -e .verify/run/current ] && bash .claude/skills/verify-topst-nav/verify.sh cleanup >/dev/null 2>&1; true" || true
  exit "$rc"
}
trap cleanup EXIT INT TERM

# ---- 0. preflight
say "preflight"
[ -n "$RELAY_IP" ] || die "no Tailscale IPv4 on this Server (set PROOF3_RELAY_IP)"
arch="$("${SSH[@]}" 'uname -m')" || die "ssh $HOST failed"
[ "$arch" = aarch64 ] || die "$HOST is $arch, not aarch64"
"${SSH[@]}" 'test -x ~/.local/bin/uv || command -v uv' >/dev/null || die "uv missing on $HOST"
echo "host $HOST ($arch), relay on $RELAY_IP:$RELAY_PORT, remote folder ~/$REMOTE_DIR"

# ---- 1a. fresh copy of the working tree
say "sync working tree to $HOST:~/$REMOTE_DIR/repo"
"${SSH[@]}" "rm -rf \"\$HOME/$REMOTE_DIR/repo\" && mkdir -p \"\$HOME/$REMOTE_DIR/repo\" \"\$HOME/$REMOTE_DIR/logs\""
FILES="$(mktemp)"
(cd "$REPO" && git ls-files --cached --others --exclude-standard | while IFS= read -r f; do [ -e "$f" ] && echo "$f"; done) > "$FILES"
(cd "$REPO" && rsync -a --files-from="$FILES" ./ "$HOST:$REMOTE_DIR/repo/")
echo "copied $(wc -l < "$FILES" | tr -d ' ') files"; rm -f "$FILES"

# Remote shell prelude (the remote login shell may be zsh, so no bash-only syntax; pipefail carries a
# failing pytest or verify.sh through tee): uv on PATH, a cache inside the proof folder, and never a downloaded Python.
PRELUDE="set -euo pipefail; export PATH=\"\$HOME/.local/bin:\$PATH\" UV_CACHE_DIR=\"\$HOME/$REMOTE_DIR/uv-cache\" UV_PYTHON_DOWNLOADS=never; cd \"\$HOME/$REMOTE_DIR/repo\""

# ---- 1b. Pi160's venv, as docs/pi160-service.md › 설치 gives it
say "venv: uv sync --locked --no-dev --python 3.13"
"${SSH[@]}" "$PRELUDE; uv sync --locked --no-dev --python 3.13 2>&1 | tee ../logs/install.log" \
  || die "venv install failed"

say "installed distributions (wheel tag: manylinux/musllinux/any = binary wheel from PyPI, linux_aarch64 = built here)"
"${SSH[@]}" "$PRELUDE; .venv/bin/python -I - <<'PY'
import importlib.metadata as md, platform, sys
print(f'python {platform.python_version()} ({sys.executable}, {platform.machine()})')
built = []
for d in sorted(md.distributions(), key=lambda d: d.metadata['Name'].lower()):
    wheel = d.read_text('WHEEL') or ''
    tags = [l.split(':', 1)[1].strip() for l in wheel.splitlines() if l.startswith('Tag:')]
    gen = next((l.split(':', 1)[1].strip() for l in wheel.splitlines() if l.startswith('Generator:')), '?')
    local = not any(('manylinux' in t or 'musllinux' in t or t.endswith('-any')) for t in tags)
    if local:
        built.append(d.metadata['Name'])
    print(f\"  {d.metadata['Name']:<24} {d.version:<12} {'SOURCE BUILD' if local else 'wheel':<12} {','.join(tags)}  [{gen}]\")
print('built from source:', ', '.join(built) or 'none')
import numpy, cv2, google.protobuf, moq, topst_nav
print(f'imports ok: numpy {numpy.__version__}, cv2 {cv2.__version__}, protobuf {google.protobuf.__version__}, moq-rs {md.version(\"moq-rs\")}, moq-ffi {md.version(\"moq-ffi\")}, topst_nav from {topst_nav.__file__}')
PY" || die "venv inspection failed"
# The unit's ExecStart form, straight from the venv: no uv run, so nothing re-syncs before it.
"${SSH[@]}" "$PRELUDE; .venv/bin/python -I -m topst_nav --help >/dev/null && echo 'python -I -m topst_nav: ok from .venv'" \
  || die "topst_nav is not installed in .venv"
"${SSH[@]}" "grep -E '^ *Built ' \"\$HOME/$REMOTE_DIR/logs/install.log\" || echo 'uv log: no Built lines (nothing built from an sdist)'"

# ---- 1c. full Python suite on aarch64
# The protoc freshness check is deselected: the host has no protoc (no apt here), so the run uses the
# generated code committed in the repo; make verify on the Server runs that check.
say "uv run --locked pytest -q (without the protoc freshness check)"
"${SSH[@]}" "$PRELUDE; uv run --locked pytest -q -rsx -p no:cacheprovider --basetemp \"\$HOME/$REMOTE_DIR/pytest-tmp\" -k 'not test_generated_code_is_fresh' 2>&1 | tee ../logs/pytest.log | tail -15" \
  || die "pytest failed on $HOST"

# ---- 1d. replay end to end through the worker's own endpoints
say "replay end to end: verify.sh preflight, then flow $FLOWS"
"${SSH[@]}" "$PRELUDE; bash .claude/skills/verify-topst-nav/verify.sh preflight && bash .claude/skills/verify-topst-nav/verify.sh flow $FLOWS 2>&1 | tee ../logs/replay.log" \
  || die "replay flows failed on $HOST"
"${SSH[@]}" "$PRELUDE; python3 -I - <<'PY'
import glob, json
shown = [p for p in sorted(glob.glob('.verify/evidence/*/*.view.json')) if json.load(open(p)).get('route_visible') is True]
if not shown:
    raise SystemExit('no evidence view with route_visible true')
v = json.load(open(shown[0]))
print(f'route shown: {shown[0]}: session {v[\"session_id\"]} seq {v[\"seq\"]} route_points {len(v[\"route_points\"])} reason {v[\"reason\"]} path {v[\"path\"]} motion_clearance {v[\"motion_clearance\"]}')
PY" || die "no shown route in the replay evidence"

# ---- 2a. moq-relay 0.22.0 on this Server
say "moq-relay $RELAY_VERSION"
RELAY_BIN="$SCRATCH/relay/install/bin/moq-relay"
if [ -x "$RELAY_BIN" ] && "$RELAY_BIN" --version | grep -qx "moq-relay $RELAY_VERSION"; then
  echo "reusing $RELAY_BIN"
else
  command -v cargo >/dev/null || die "cargo missing on this Server"
  mkdir -p "$SCRATCH/relay"
  t0=$(date +%s)
  CARGO_HOME="$SCRATCH/relay/cargo-home" CARGO_TARGET_DIR="$SCRATCH/relay/target" \
    cargo install moq-relay --version "=$RELAY_VERSION" --locked --root "$SCRATCH/relay/install" > "$SCRATCH/relay/build.log" 2>&1 \
    || { tail -20 "$SCRATCH/relay/build.log"; die "cargo install moq-relay failed"; }
  echo "built in $(( $(date +%s) - t0 )) s ($(grep -c Compiling "$SCRATCH/relay/build.log") crates), log $SCRATCH/relay/build.log"
fi
"$RELAY_BIN" --version

cat > "$SCRATCH/relay.toml" <<EOF
# Proof relay (as in the removed spike, ab5eeec:spikes/moq-status-track/relay.toml): QUIC and the HTTP fingerprint endpoint on the
# Tailscale address only, a self-signed certificate, auth off.
[log]
level = "info"

[listen]
bind = "$RELAY_IP:$RELAY_PORT"
tls.generate = ["localhost"]

[web.http]
listen = "$RELAY_IP:$RELAY_PORT"

[auth]
public = ""
EOF
NO_COLOR=1 "$RELAY_BIN" "$SCRATCH/relay.toml" > "$SCRATCH/relay.log" 2>&1 &
RELAY_PID=$!
for _ in $(seq 1 50); do
  curl -fsS --max-time 1 "http://$RELAY_IP:$RELAY_PORT/certificate.sha256" >/dev/null 2>&1 && break
  kill -0 "$RELAY_PID" 2>/dev/null || { cat "$SCRATCH/relay.log"; die "relay exited"; }
  sleep 0.2
done
"${SSH[@]}" "curl -fsS --max-time 3 http://$RELAY_IP:$RELAY_PORT/certificate.sha256 >/dev/null" \
  || die "$HOST cannot reach the relay at $RELAY_IP:$RELAY_PORT"
echo "relay pid $RELAY_PID up on $RELAY_IP:$RELAY_PORT, reachable from $HOST"

# ---- 2b. publish from the remote with io/video.py, subscribe on the remote through the relay
say "publish ${PUBLISH_S} s: replay --video http://$RELAY_IP:$RELAY_PORT, subscriber counts frames"
"${SSH[@]}" "$PRELUDE; D=\"\$HOME/$REMOTE_DIR\"; PY=\"\$D/repo/.venv/bin/python\"
cat > \"\$D/subscriber.py\" <<'PY'
# Counts the H.264 frames of the bev-01 video track that arrive through the relay.
import asyncio, json, sys, time
from datetime import timedelta
import moq

async def main(url: str, broadcast: str, seconds: float) -> None:
    out = {'url': url, 'broadcast': broadcast, 'frames': 0, 'keyframes': 0, 'bytes': 0, 'breaks': [], 'late': 0, 'max_step_ms': 0}
    t0 = time.monotonic()
    deadline = t0 + seconds
    async with moq.connect(url, websocket=moq.WebSocketConfig(enabled=False)) as client:
        async with client.follow(broadcast) as following:
            bc = await asyncio.wait_for(following.available(), seconds)
            catalogs = await moq.media.CatalogConsumer.subscribe(bc)
            catalog = await asyncio.wait_for(catalogs.__anext__(), 10)
            vid, rendition = next(iter(catalog.video.items()))
            coded = rendition.coded
            out['rendition'] = {'id': vid, 'codec': rendition.codec, 'coded': [coded.width, coded.height] if coded else None}
            first = last = None
            async with await moq.media.TrackConsumer.subscribe(bc, vid, rendition) as track:
                while (left := deadline - time.monotonic()) > 0:
                    try:
                        item = await asyncio.wait_for(track.__anext__(), left)
                    except (asyncio.TimeoutError, StopAsyncIteration):
                        break
                    if isinstance(item, moq.media.MediaFrame):
                        now, us = time.monotonic(), item.timestamp.to_timedelta() // timedelta(microseconds=1)
                        if last:  # media time between frames; above 1.5 periods of 30 fps means a frame never arrived
                            step_ms = (us - last[1]) / 1000
                            out['max_step_ms'] = max(out['max_step_ms'], round(step_ms, 1))
                            out['late'] += step_ms > 50
                        first = first or (now, us)
                        last = (now, us)
                        out['frames'] += 1
                        out['keyframes'] += item.keyframe
                        out['bytes'] += len(item.payload)
                    else:  # Gap (a skipped group), End (the encoder stopped) or Unknown
                        out['breaks'].append({'kind': type(item).__name__, 'after_frames': out['frames'], 'detail': repr(item)[:160]})
    if first:
        out['first_frame_after_s'] = round(first[0] - t0, 3)
        out['wall_span_s'] = round(last[0] - first[0], 3)
        out['media_span_s'] = round((last[1] - first[1]) / 1e6, 3)
        out['fps'] = round((out['frames'] - 1) / max(out['wall_span_s'], 1e-9), 2)
    print(json.dumps(out), flush=True)

asyncio.run(main(sys.argv[1], sys.argv[2], float(sys.argv[3])))
PY
URL=http://$RELAY_IP:$RELAY_PORT
setsid \"\$PY\" -I \"\$D/subscriber.py\" \"\$URL\" bev-01 $((PUBLISH_S + 8)) > \"\$D/logs/subscriber.json\" 2> \"\$D/logs/subscriber.err\" &
SUB=\$!
setsid \"\$PY\" -I -m topst_nav replay --port $VIDEO_PORT --scenario clear --video \"\$URL\" > \"\$D/logs/publish.log\" 2>&1 &
PUB=\$!
for _ in \$(seq 1 100); do curl -fsS --max-time 1 http://127.0.0.1:$VIDEO_PORT/view 2>/dev/null | grep -q '\"capture\": *\"LIVE\"' && break; sleep 0.1; done
T0=\$(date +%s.%N); sleep $PUBLISH_S
curl -fsS --max-time 2 http://127.0.0.1:$VIDEO_PORT/view > \"\$D/logs/publish.view.json\" || true
curl -fsS --max-time 2 -X POST -H 'Content-Type: application/json' -d '{\"kind\":\"restart\"}' http://127.0.0.1:$VIDEO_PORT/command || true
PUB_RC=0; wait \$PUB || PUB_RC=\$?
T1=\$(date +%s.%N)
wait \$SUB || true
echo \"publisher ran \$(python3 -c \"print(round(\$T1-\$T0,2))\") s after LIVE, then Restart; worker exit \$PUB_RC\"
echo \"last /view: \$(cat \"\$D/logs/publish.view.json\")\"
echo \"subscriber: \$(cat \"\$D/logs/subscriber.json\")\"
if grep -q 'encoder thread ended' \"\$D/logs/publish.log\"; then cat \"\$D/logs/publish.log\"; exit 1; fi
[ \"\$PUB_RC\" = 0 ] || { echo 'worker did not exit 0 after Restart'; tail -20 \"\$D/logs/publish.log\"; exit 1; }
[ -s \"\$D/logs/subscriber.json\" ] || { cat \"\$D/logs/subscriber.err\"; exit 1; }
python3 -I - \"\$D/logs/subscriber.json\" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
span, fps, frames = r.get('media_span_s', 0), r.get('fps', 0), r['frames']
ok = span >= $MIN_SPAN_S and fps >= $MIN_FPS and r['keyframes'] >= 1
print(f\"frames {frames}, keyframes {r['keyframes']}, media span {span} s, wall span {r.get('wall_span_s')} s, {fps} fps, {r['bytes']} bytes: {'PASS' if ok else 'FAIL'} (bar: span >= $MIN_SPAN_S s, >= $MIN_FPS fps)\")
sys.exit(0 if ok else 1)
PY" || die "publish smoke test failed (logs in $HOST:~/$REMOTE_DIR/logs)"

kill "$RELAY_PID" 2>/dev/null || true
wait "$RELAY_PID" 2>/dev/null || true
RELAY_PID=""
echo "relay log: $(grep -c 'session accepted' "$SCRATCH/relay.log") sessions accepted, transports: $(grep -o 'negotiated version=[^ ]* transport=[a-z]*' "$SCRATCH/relay.log" | sort | uniq -c | tr -s ' ' | paste -sd ';' -)"

say "PASS: venv, pytest, replay and the ${PUBLISH_S} s publish on $HOST"
