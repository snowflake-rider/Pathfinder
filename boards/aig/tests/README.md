<div align="center">

# `boards/aig/tests`

**AI-G 워커의 C 테스트.**

![C tests](https://img.shields.io/badge/C-tests-A8B9CC?style=flat-square&logo=c&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Verification › Protocol and schema](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Protocol%20and%20schema-0a7ea4?style=flat-square)](../../../docs/verification.md) ![check make test](https://img.shields.io/badge/check-make%20test-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../../README.md) · [문서](../../../docs/verification.md) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make -C boards/aig test`

[English](README.en.md) · **한국어**

</div>

---

## 파일

| 파일 | 검사 대상 |
| --- | --- |
| [`test_filter.c`](test_filter.c) | 사람만 남기는 필터 |
| [`test_golden.c`](test_golden.c) | 골든 응답 바이트 |
| [`test_npu_fake.c`](test_npu_fake.c) | [`../fake_npu/`](../fake_npu/)의 가짜 NPU 런타임에 붙인 NPU 워커 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P3, [BUILD_PLAN.md](../../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [`docs/verification.md`](../../../docs/verification.md): Protocol and schema |
| ✅ **검사** | `make -C boards/aig test` |

<p align="right"><a href="../../../README.md">↩ 상위 README로</a></p>
