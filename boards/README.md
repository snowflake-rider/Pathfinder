<div align="center">

# `boards`

**두 보드에서 돌아가는 코드로, 워커가 SSH로 띄웁니다.**

![C board worker](https://img.shields.io/badge/C-board%20worker-A8B9CC?style=flat-square&logo=c&logoColor=white) ![Python OpenCV](https://img.shields.io/badge/Python-OpenCV-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec Boards › Launch](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Launch-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make test + pytest](https://img.shields.io/badge/check-make%20test%20%2B%20pytest-2ea44f?style=flat-square)

**[루트 README](../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make -C boards/aig test && uv run pytest tests/boards`

[English](README.en.md) · **한국어**

</div>

---

## 폴더

| 폴더 | 내용 |
| --- | --- |
| [`aig/`](aig/README.md) | AI-G C 워커 |
| [`d3g/`](d3g/README.md) | D3-G 바닥 워커 |

## 가짜 NPU

[`aig/fake_npu/`](aig/fake_npu/)는 topst-mini `grid-navigation/topst/phase1_worker.c:59-71`의 API를 갖춘 `libtcndnpu.so.1`로 빌드됩니다. `make -C boards/aig fake-npu-test`(`test`에 포함)가 보드 워커를 이 라이브러리에 붙여 실행합니다.

## Linux aarch64

`bash tests/remote/boards_aarch64.sh`([소스](../tests/remote/boards_aarch64.sh))는 `BOARDS_HOST`(기본값 `pi@pi0805`)의 `~/pathfinder-boards`에서 gcc로 빌드한 C 테스트, [`tests/boards`](../tests/boards/), 바닥 패리티 테스트, D3-G zipapp을 실행합니다. 픽스처 JPEG만 씁니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P3, [BUILD_PLAN.md](../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards, Boards › Launch |
| ✅ **검사** | `make -C boards/aig test && uv run pytest tests/boards` |

설계 문서가 기준입니다. 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../README.md">↩ 상위 README로</a></p>
