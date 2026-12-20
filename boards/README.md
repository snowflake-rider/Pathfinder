# boards

Code that runs on the two boards. Launched by the worker over SSH.

- **Owner:** P3 (BUILD_PLAN.md)
- **Spec:** design doc › Boards, Boards › Launch. The doc is the source of truth; this file only points to it.
- **Check:** `make -C boards/aig test && uv run pytest tests/boards`
- **Fake NPU:** `aig/fake_npu/` builds as `libtcndnpu.so.1` with the API of topst-mini `grid-navigation/topst/phase1_worker.c:59-71`. `make -C boards/aig fake-npu-test` (part of `test`) runs the board worker against it.
- **Linux aarch64:** `bash tests/remote/boards_aarch64.sh` runs the C tests with gcc, `tests/boards`, the floor parity tests and the D3-G zipapp on `BOARDS_HOST` (default `pi@pi0805`), in `~/pathfinder-boards` there. Fixture JPEGs only.
