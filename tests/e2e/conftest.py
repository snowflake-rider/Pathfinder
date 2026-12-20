# OWNER: P7
"""e2e fixtures: one replay process group per test, always killed, even when the test fails."""

import pytest

from tests.e2e.harness import Replay, missing_pieces

_MISSING = missing_pieces()


@pytest.fixture
def replay():
    """`replay("clear")` starts `python -m topst_nav replay --scenario clear` on a free loopback port."""
    if _MISSING:
        pytest.fail("e2e cannot run yet; missing:\n  - " + "\n  - ".join(_MISSING), pytrace=False)
    started: list[Replay] = []

    def start(scenario: str) -> Replay:
        r = Replay(scenario).start()
        started.append(r)
        return r

    yield start
    for r in started:
        r.stop()
