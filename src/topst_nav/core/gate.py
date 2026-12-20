# OWNER: P1. The Gate type is P0's contract: keep its fields.
"""The clean-pair gate (design doc: Pi160 › Core › Types, Early person stop)."""

from __future__ import annotations

from dataclasses import dataclass

from .budgets import Budgets
from .replies import Missing, Pair


@dataclass(frozen=True)
class Gate:
    clean_pairs: int  # 0..budgets.clean_pairs_to_resume
    last_captured_ns: int | None  # resets the count when pairs are more than frame_fresh apart


def gate_after(g: Gate, pair: Pair | Missing, budgets: Budgets) -> Gate:
    raise NotImplementedError


def gate_open(g: Gate, budgets: Budgets) -> bool:
    raise NotImplementedError
