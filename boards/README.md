# boards

Code that runs on the two boards. Launched by the worker over SSH.

- **Owner:** P3 (BUILD_PLAN.md)
- **Spec:** design doc › Boards, Boards › Launch. The doc is the source of truth; this file only points to it.
- **Check:** `make -C boards/aig test && uv run pytest tests/boards`
