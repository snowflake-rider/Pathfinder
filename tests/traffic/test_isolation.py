# OWNER: P7
"""No traffic light reading can reach a navigation decision (design doc: Traffic side › The independence rule,
Verification › Traffic side).

Three layers, each over src/topst_nav as it stands:
1. Import graph: the worker imports nothing from the traffic side and subscribes to nothing.
2. Types: nothing reachable from step()'s parameters can hold a traffic value.
3. Values: a step() trace is byte-identical whether traffic modules are unimportable or SignalState and
   Heartbeat readings of every kind are decoded between the steps.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import subprocess
import sys
import typing
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PKG = REPO / "src" / "topst_nav"
PB2 = PKG / "proto" / "crosswalk_pb2.py"  # generated; the only file allowed to name the traffic messages

TRAFFIC_NAMES = {"SignalState", "Heartbeat", "Signal", "SIGNAL_UNKNOWN", "SIGNAL_RED", "SIGNAL_GREEN"}
TRAFFIC_MODULE_WORDS = ("traffic", "signal_node", "signalnode", "hh_node")
TRAFFIC_SUBJECT_PREFIXES = ("crosswalk.hh", "hb.")
SUBSCRIBE_CALLS = {"subscribe", "pull_subscribe", "subscribe_sync", "queue_subscribe"}
TRAFFIC_FIELD_WORDS = {"signal", "traffic", "light", "remaining", "heartbeat", "node", "changed", "conf", "online", "fps"}


def sources() -> list[Path]:
    files = sorted(p for p in PKG.rglob("*.py") if p != PB2 and "__pycache__" not in p.parts)
    assert files, f"no sources under {PKG}"
    return files


def module_name(p: Path) -> str:
    parts = p.relative_to(PKG.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports_of(src: str, pkg: str) -> set[str]:
    """Absolute names of every module src imports; relative imports resolve against package pkg."""
    out: set[str] = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = pkg.split(".")
                anchor = parts[: len(parts) - (node.level - 1)]
                base = ".".join([*anchor, base] if base else anchor)
            out.add(base)
            out.update(f"{base}.{a.name}" for a in node.names)
    return out


def imports(p: Path) -> set[str]:
    pkg = module_name(p) if p.name == "__init__.py" else module_name(p).rpartition(".")[0]
    return imports_of(p.read_text(), pkg)


def traffic_imports(mods: set[str]) -> set[str]:
    return {m for m in mods if any(w in m.lower() for w in TRAFFIC_MODULE_WORDS) or m.split(".")[0] == "nats"}


def traffic_names(src: str) -> list[tuple[int, str]]:
    found = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.Attribute):
            name = node.attr
        elif isinstance(node, ast.ImportFrom):
            found += [(node.lineno, a.name) for a in node.names if a.name in TRAFFIC_NAMES]
            continue
        else:
            continue
        if name in TRAFFIC_NAMES:
            found.append((node.lineno, name))
    return found


def subscriptions(src: str) -> list[tuple[int, str]]:
    found = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in SUBSCRIBE_CALLS:
            found.append((node.lineno, f".{node.func.attr}("))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(TRAFFIC_SUBJECT_PREFIXES):
            found.append((node.lineno, f"subject {node.value!r}"))
    return found


def core_leaks(mods: set[str]) -> set[str]:
    """core/ decides; it may import only itself, the stdlib, numpy and cv2."""
    return {
        m
        for m in mods
        if (m.startswith("topst_nav.") and not m.startswith("topst_nav.core"))
        or m.split(".")[0] in {"google", "nats", "moq", "asyncio", "socket", "subprocess"}
    }


# ---- 1. Import graph


def test_no_module_imports_the_traffic_side():
    bad = sorted(f"{module_name(p)} imports {m}" for p in sources() for m in traffic_imports(imports(p)))
    assert not bad, bad


def test_no_module_names_a_traffic_message():
    bad = [f"{p.relative_to(REPO)}:{n} {name}" for p in sources() for n, name in traffic_names(p.read_text())]
    assert not bad, bad


def test_the_worker_subscribes_to_nothing():
    bad = [f"{p.relative_to(REPO)}:{n} {what}" for p in sources() for n, what in subscriptions(p.read_text())]
    assert not bad, bad


def test_core_reaches_no_proto_io_or_replay_module():
    bad = sorted(f"{module_name(p)} imports {m}" for p in sorted((PKG / "core").glob("*.py")) for m in core_leaks(imports(p)))
    assert not bad, bad


def test_the_checks_catch_each_violation():
    """Each check above flags a module that does what it forbids, so a green run means something."""
    bad = (
        "from ..proto import crosswalk_pb2\n"
        "from ..proto.crosswalk_pb2 import Heartbeat\n"
        "import nats\n"
        "from topst_nav.traffic import light\n"
        "x = crosswalk_pb2.SignalState()\n"
        "nc.subscribe('crosswalk.hh.hh-01.state')\n"
    )
    mods = imports_of(bad, "topst_nav.core")
    assert traffic_imports(mods) == {"nats", "topst_nav.traffic", "topst_nav.traffic.light"}
    assert core_leaks(mods) >= {"topst_nav.proto", "topst_nav.proto.crosswalk_pb2", "nats"}
    assert {name for _, name in traffic_names(bad)} == {"Heartbeat", "SignalState"}
    assert [what for _, what in subscriptions(bad)] == [".subscribe(", "subject 'crosswalk.hh.hh-01.state'"]


# ---- 2. Types reachable from step()


def reachable_types() -> dict[type, str]:
    """Every class reachable from step()'s parameter types through dataclass fields and type arguments."""
    from topst_nav.core import state

    seen: dict[type, str] = {}
    hints = typing.get_type_hints(state.step)
    todo = [(t, f"step({n})") for n, t in hints.items() if n != "return"]
    while todo:
        t, where = todo.pop()
        if typing.get_origin(t) is typing.Literal or t is type(None):
            continue
        args = typing.get_args(t)
        if args:
            todo += [(a, where) for a in args if a is not Ellipsis]
            origin = typing.get_origin(t)
            if isinstance(origin, type) and origin not in seen:
                seen[origin] = where
            continue
        if not isinstance(t, type) or t in seen:
            continue
        seen[t] = where
        if dataclasses.is_dataclass(t):
            for f, ft in typing.get_type_hints(t).items():
                if f in {x.name for x in dataclasses.fields(t)}:
                    todo.append((ft, f"{where}.{t.__name__}.{f}"))
    return seen


def test_step_inputs_cannot_hold_a_traffic_value():
    seen = reachable_types()
    names = {t.__name__ for t in seen}
    assert {"NavState", "FrameCaptured", "BoardReplied", "Tick", "Budgets"} <= names, sorted(names)
    bad = [f"{t.__module__}.{t.__qualname__} via {w}" for t, w in seen.items() if t.__module__.startswith(("topst_nav.proto", "google."))]
    assert not bad, bad
    fields = {
        f"{t.__qualname__}.{f.name}"
        for t in seen
        if dataclasses.is_dataclass(t)
        for f in dataclasses.fields(t)
        if TRAFFIC_FIELD_WORDS & set(f.name.lower().split("_"))
    }
    assert not fields, sorted(fields)


def test_the_event_union_is_closed():
    """step() takes exactly the six events the Core tab names; none carries a reading."""
    from topst_nav.core import state

    assert {t.__name__ for t in typing.get_args(state.Event)} == {
        "FrameCaptured", "BoardReplied", "CommandReceived", "CaptureStarted", "CaptureEnded", "Tick",
    }  # fmt: skip


# ---- 3. Values: a step() trace with and without traffic readings

TRACE = r'''
import hashlib, importlib.abc, json, sys, zlib
MODE = sys.argv[1]
BLOCKED = ("topst_nav.proto", "topst_nav.io", "topst_nav.replay", "google", "nats")

class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.startswith(BLOCKED) or any(w in name for w in ("traffic", "signal_node")):
            raise ImportError(f"blocked traffic-side import {name}")
        return None

readings = []
if MODE == "blocked":
    sys.meta_path.insert(0, Block())
else:
    from topst_nav.proto import crosswalk_pb2 as pb
    k = int(MODE)
    def reading(i):
        sig = (pb.SIGNAL_RED, pb.SIGNAL_GREEN, pb.SIGNAL_UNKNOWN)[(i + k) % 3]
        s = pb.SignalState(node_id="hh-01", ts_ms=1_700_000_000_000 + i, signal=sig, remaining_s=(i * 7 + k) % 31 - 1,
                           signal_conf=((i + k) % 10) / 10, frame_seq=i)
        h = pb.Heartbeat(node_id="hh-01", ts_ms=i, online=(i + k) % 2 == 0, fps=10.0)
        return pb.SignalState.FromString(s.SerializeToString()), pb.Heartbeat.FromString(h.SerializeToString())

from topst_nav.core import state as S
from topst_nav.core.budgets import DEFAULT_BUDGETS as B
from topst_nav.core.ids import parse_session_id

raw = open(sys.argv[2], "rb").read()
jpeg = raw[8:]
crc = zlib.crc32(jpeg)
sid = parse_session_id("3f2a9c4e8b1d4f6a9e0c7b5d2a1f8e63")

def aig(seq, person):
    boxes = [[1, 0.875, 100.0, 120.0, 180.0, 300.0]] if person else []
    return json.dumps({"seq": seq, "crc": crc, "prep": 0.0, "npu": 0.0, "post": 0.0, "work": 0.0, "boxes": boxes}).encode()

def d3(seq):
    return json.dumps({"seq": seq, "crc": crc, "reject": None, "frame_regions": [[0, 0, 31, 31]],
                       "reference_regions": [[0, 448, 31, 479]]}).encode()

events, t = [(0, S.CaptureStarted())], 0
for seq in range(8):
    t = seq * 33_000_000
    events += [(t, S.FrameCaptured(jpeg=jpeg, captured_ns=t, seq=seq)),
               (t + 5_000_000, S.BoardReplied("aig", seq, aig(seq, person=seq == 3))),
               (t + 9_000_000, S.BoardReplied("d3", seq, d3(seq))),
               (t + 20_000_000, S.Tick())]
events += [(t + 400_000_000, S.Tick()), (t + 401_000_000, S.CommandReceived(S.Restart()))]

def fx(e):
    if isinstance(e, S.PublishView):
        return "PublishView " + e.view.to_json()
    if isinstance(e, S.PublishFrame):
        return f"PublishFrame {e.frame.key.seq} " + hashlib.sha256(e.frame.pixels.tobytes()).hexdigest()
    if isinstance(e, S.SendToBoards):
        return f"SendToBoards {e.frame.key.seq}"
    return repr(e)

out = []
try:
    s = S.init(sid)
    for i, (now, e) in enumerate(events):
        if MODE != "blocked":
            readings.append(reading(i))  # a fresh traffic reading arrives between every two steps
        s, effects = S.step(s, e, now, B)
        out.append([type(e).__name__, [fx(x) for x in effects], S.route_visible(s, now, B)])
except NotImplementedError as exc:
    print("NOT_IMPLEMENTED", repr(exc))
    sys.exit(0)
print(json.dumps(out))
'''


def run_trace(mode: str) -> str:
    request = REPO / "tests" / "fixtures" / "wire" / "aig_request.bin"
    r = subprocess.run([sys.executable, "-I", "-c", TRACE, mode, str(request)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, f"trace ({mode}) failed:\n{r.stderr[-3000:]}"
    return r.stdout.strip()


def test_traffic_readings_never_change_a_step_trace():
    blocked = run_trace("blocked")
    if blocked.startswith("NOT_IMPLEMENTED"):
        pytest.xfail(f"P1/P2: core step()/plan/draw not landed yet ({blocked})")
    trace = json.loads(blocked)
    kinds = [row[0] for row in trace]
    assert "BoardReplied" in kinds and any(row[2] for row in trace), "the trace never showed a route; it proves nothing"
    assert any("ReplyCommand" in x for row in trace for x in row[1]), "Restart was not answered in the trace"
    for k in ("0", "1", "2"):
        assert run_trace(k) == blocked, f"a traffic reading sequence ({k}) changed the step() trace"
