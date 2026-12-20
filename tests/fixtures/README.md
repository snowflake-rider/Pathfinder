# fixtures

Shared golden data: `wire/` (board request and reply bytes) and `view/` (ViewState examples).

- **Owner:** P0 (BUILD_PLAN.md)
- **Spec:** design doc › Verification › Protocol and schema, Viewer. The doc is the source of truth; this file only points to it.
- **Check:** `uv run pytest tests/test_contracts.py`
