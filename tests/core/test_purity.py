"""The core is pure and NavState changes only through step() (design doc: Verification › Pure core)."""

import ast
import dataclasses
import typing
from pathlib import Path

import pytest

from tests.conftest import REPO
from topst_nav.core import state
from topst_nav.core.gate import Gate
from topst_nav.core.replies import RejectCounts

SRC = REPO / "src"
CORE = SRC / "topst_nav" / "core"
STATE = CORE / "state.py"

FORBIDDEN_MODULES = frozenset({"io", "time", "datetime", "socket", "asyncio"})
NAVSTATE_ONLY_FIELDS = frozenset({"inflight", "aig_pending", "d3_pending", "shown", "drawn", "gate"})
REPLACE_HOMES = frozenset({"dataclasses", "copy"})


def forbidden_imports(source: str) -> list[str]:
    """Each absolute import of a forbidden module (by top-level name) as "line: module"; relative imports pass."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        found += [f"{node.lineno}: {n}" for n in names if n.split(".")[0] in FORBIDDEN_MODULES]
    return found


def navstate_builds(source: str) -> list[str]:
    """Each call that builds a NavState, or replace()s a field only NavState has, as "line: what"."""
    tree = ast.parse(source)
    replace_names = {"replace"}  # bare replace(...), plus any alias of dataclasses.replace or copy.replace
    module_names = set(REPLACE_HOMES)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in REPLACE_HOMES:
            replace_names |= {a.asname or a.name for a in node.names if a.name == "replace"}
        elif isinstance(node, ast.Import):
            module_names |= {a.asname or a.name for a in node.names if a.name in REPLACE_HOMES}
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
        if name == "NavState":
            found.append(f"{node.lineno}: NavState(...)")
            continue
        is_replace = (isinstance(f, ast.Name) and f.id in replace_names) or (
            isinstance(f, ast.Attribute)
            and f.attr == "replace"
            and isinstance(f.value, ast.Name)
            and f.value.id in module_names
        )
        fields = {k.arg for k in node.keywords} & NAVSTATE_ONLY_FIELDS
        if is_replace and fields:
            found.append(f"{node.lineno}: replace(..., {', '.join(sorted(fields))}=...)")
    return found


def sources(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


# ---- 1. No module in core/ imports io, time, datetime, socket or asyncio.


@pytest.mark.parametrize("path", sources(CORE), ids=lambda p: p.name)
def test_core_imports_no_clock_or_io(path):
    assert forbidden_imports(path.read_text()) == []


def test_core_scan_sees_files():
    assert STATE in sources(CORE) and len(sources(CORE)) >= 8


@pytest.mark.parametrize(
    "source",
    [
        "import time",
        "import io as y",
        "from time import monotonic_ns",
        "from datetime import datetime",
        "import os, socket",
        "import asyncio.events",
        "def f():\n    import time\n",
    ],
)
def test_forbidden_imports_flags(source):
    assert forbidden_imports(source)


@pytest.mark.parametrize(
    "source",
    ["from . import io", "from .time import x", "from .budgets import Budgets", "import timeit", "import iox", "import json"],
)
def test_forbidden_imports_passes(source):
    assert forbidden_imports(source) == []


# ---- 2. NavState and every Event and Effect type are frozen dataclasses.

FROZEN = [
    state.NavState,
    state.Inflight,
    state.Planned,
    state.Drawn,
    state._DrawnFrame,
    Gate,
    RejectCounts,
    state.Restart,
    *typing.get_args(state.Event),
    *typing.get_args(state.Effect),
]


@pytest.mark.parametrize("cls", FROZEN, ids=lambda c: c.__name__)
def test_frozen_dataclass(cls):
    assert dataclasses.is_dataclass(cls) and cls.__dataclass_params__.frozen


def test_event_and_effect_unions_are_complete():
    assert len(typing.get_args(state.Event)) == 6 and len(typing.get_args(state.Effect)) == 6


# ---- 3. Nothing under src/ but state.py builds a NavState or replace()s its own fields.

SRC_FILES = [p for p in sources(SRC) if p != STATE]


@pytest.mark.parametrize("path", SRC_FILES, ids=lambda p: str(p.relative_to(SRC)))
def test_only_state_builds_navstate(path):
    assert navstate_builds(path.read_text()) == []


def test_state_itself_is_seen_by_the_scan():
    """state.py does build NavState; the scan must see it there, or it sees nothing anywhere."""
    assert navstate_builds(STATE.read_text())


@pytest.mark.parametrize(
    "source",
    [
        "s = NavState(capture=1)",
        "s = state.NavState(capture=1)",
        "from dataclasses import replace\ns2 = replace(s, gate=g)",
        "import dataclasses\ns2 = dataclasses.replace(s, inflight=None)",
        "import copy\ns2 = copy.replace(s, shown=p)",
        "from dataclasses import replace as r\ns2 = r(s, drawn=d)",
        "import dataclasses as dc\ns2 = dc.replace(s, aig_pending=None, d3_pending=None)",
    ],
)
def test_navstate_builds_flags(source):
    assert navstate_builds(source)


@pytest.mark.parametrize(
    "source",
    [
        "s2 = dataclasses.replace(f, captured_ns=1)",
        "x = 'a'.replace('a', 'b')",
        "v = view(s, now, b)",
        "s2, effects = step(s, e, now, b)",
    ],
)
def test_navstate_builds_passes(source):
    assert navstate_builds(source) == []
