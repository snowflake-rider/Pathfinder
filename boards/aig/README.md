# aig

The AI-G C worker. YOLOv8s behind `detector.h`; it reports people (class 1) only. `detector_stub.c` serves tests on this Mac; `detector_npu.c` runs on the board; in tests it runs against the fake NPU runtime in `fake_npu/` (`make fake-npu-test`).

- **Owner:** P3 (BUILD_PLAN.md)
- **Spec:** design doc › Boards › Exchange, Boards › Launch. The doc is the source of truth; this file only points to it.
- **Check:** `make -C boards/aig test`
