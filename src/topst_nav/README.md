# topst_nav

The Pi160 navigation package: `core/` (pure reducer), `io/` (shell), `replay/` (fakes), `proto/` (generated), `cli.py`, `__main__.py`.

- **Owner:** P0 for `__init__.py`; P4 for `cli.py`, `__main__.py` (BUILD_PLAN.md)
- **Spec:** design doc › Pi160, Pi160 › Worker. The doc is the source of truth; this file only points to it.
- **Check:** `uv run python -I -m topst_nav replay --scenario clear`
