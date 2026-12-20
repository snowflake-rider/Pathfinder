# OWNER: P1. The Gate type is P0's contract: keep its fields.
"""The clean-pair gate (design doc: Pi160 › Core › Types, Early person stop)."""

from __future__ import annotations

from dataclasses import dataclass

from .budgets import Budgets
from .replies import Missing, Pair, has_person


@dataclass(frozen=True)
class Gate:
    clean_pairs: int  # 0..budgets.clean_pairs_to_resume
    last_captured_ns: int | None  # resets the count when pairs are more than frame_fresh apart


def gate_after(g: Gate, pair: Pair | Missing, budgets: Budgets) -> Gate:
    """The gate after one held frame (Missing) or one complete pair.

    A Missing (timeout, Reject or a person) sets the count to 0 and keeps the last pair's capture time.
    A complete pair always becomes the last pair. It counts only when it is person-free, its frame
    detector's list is not empty, and it was captured within frame_fresh_ms of the last pair; an EMPTY
    or person pair, or a gap, sets the count to 0.
    """
    if isinstance(pair, Missing):
        return Gate(0, g.last_captured_ns)
    captured = pair.frame.captured_ns
    last = g.last_captured_ns
    fresh = last is None or captured - last <= budgets.frame_fresh_ns
    clean = bool(pair.d3.frame_regions) and not has_person(pair.aig)
    count = min(budgets.clean_pairs_to_resume, g.clean_pairs + 1) if fresh and clean else 0
    return Gate(count, captured)


def gate_open(g: Gate, budgets: Budgets) -> bool:
    return g.clean_pairs >= budgets.clean_pairs_to_resume
