# OWNER: P4
"""Ending children within a bound (design doc: Pi160 › Worker › Drain).

Every wait has a limit, and SIGKILL follows SIGTERM, so no child can hold the drain past DRAIN_BOUND_S.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

Proc = asyncio.subprocess.Process

KILL_REAP_S = 0.5  # after SIGKILL, for the child to end and asyncio to reap it


async def wait_exit(procs: list[Proc], grace: float) -> list[Proc]:
    """Wait up to grace seconds for procs to exit; return those still running."""
    running = [p for p in procs if p.returncode is None]
    if running:
        try:
            await asyncio.wait_for(asyncio.gather(*(p.wait() for p in running)), grace)
        except TimeoutError:
            pass
    return [p for p in running if p.returncode is None]


async def end(procs: list[Proc], term_grace: float) -> list[Proc]:
    """SIGTERM, then SIGKILL after term_grace seconds; at most term_grace + KILL_REAP_S. Returns any still running."""
    running = [p for p in procs if p.returncode is None]
    for p in running:
        _signal(p.terminate)
    left = await wait_exit(running, term_grace)
    for p in left:
        _signal(p.kill)
    return await wait_exit(left, KILL_REAP_S)


def _signal(send: Callable[[], None]) -> None:
    try:
        send()
    except ProcessLookupError:
        pass  # exited between the check and the signal
