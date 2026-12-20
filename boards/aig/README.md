<div align="center">

# `boards/aig`

**AI-G C 워커.**

![C board worker](https://img.shields.io/badge/C-board%20worker-A8B9CC?style=flat-square&logo=c&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec Boards › Exchange](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Exchange-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make test](https://img.shields.io/badge/check-make%20test-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make -C boards/aig test`

[English](README.en.md) · **한국어**

</div>

---

YOLOv8s는 [`detector.h`](detector.h) 뒤에 있습니다. 워커는 사람(class 1)만 보고합니다.

## 파일

| 경로 | 역할 |
| --- | --- |
| [`aig_worker.c`](aig_worker.c) | 워커 |
| [`detector.h`](detector.h) | YOLOv8s 앞에 놓인 검출기 인터페이스 |
| [`detector_stub.c`](detector_stub.c) | 이 Mac에서 테스트를 돌릴 때 씁니다 |
| [`detector_npu.c`](detector_npu.c) | 보드에서 돌아갑니다. 테스트에서는 [`fake_npu/`](fake_npu/)의 가짜 NPU 런타임에 붙여 돌립니다(`make fake-npu-test`) |
| [`tests/`](tests/README.md) | C 테스트 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P3, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards › Exchange, Boards › Launch |
| ✅ **검사** | `make -C boards/aig test` |

설계 문서가 기준입니다. 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
