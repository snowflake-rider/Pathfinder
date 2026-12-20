# OWNER: P0
"""Timing budgets (design doc: Pi160 › Core › Budgets). Budgets.validate() runs at startup and in tests."""

from dataclasses import dataclass, fields

NS_PER_MS = 1_000_000


@dataclass(frozen=True)
class Budgets:
    frame_fresh_ms: int = 200
    board_reply_ms: int = 150  # one deadline for both boards, counted from captured_ns
    plan_ms: int = 17  # plan time limit; assumed inside "works 100%", not measured
    frame_period_ms: int = 33  # BEV-CAM at 30 fps
    clean_pairs_to_resume: int = 3
    tick_ms: int = 50  # Tick period; a deadline fires on the next Tick

    def validate(self) -> None:
        """Raise ValueError unless every budget is a positive int and the frame fits its freshness."""
        for f in fields(self):
            value = getattr(self, f.name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{f.name} must be a positive int, got {value!r}")
        total = self.frame_period_ms + self.board_reply_ms + self.plan_ms
        if total > self.frame_fresh_ms:
            raise ValueError(
                f"frame_period_ms + board_reply_ms + plan_ms = {total} > frame_fresh_ms = {self.frame_fresh_ms}"
            )
        if self.tick_ms > self.board_reply_ms:
            raise ValueError(f"tick_ms = {self.tick_ms} > board_reply_ms = {self.board_reply_ms}")

    @property
    def frame_fresh_ns(self) -> int:
        return self.frame_fresh_ms * NS_PER_MS

    @property
    def board_reply_ns(self) -> int:
        return self.board_reply_ms * NS_PER_MS


DEFAULT_BUDGETS = Budgets()
