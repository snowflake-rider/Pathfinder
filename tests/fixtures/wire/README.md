<div align="center">

# `tests/fixtures/wire`

**Golden 바이트: AI-G 요청과 응답, D3-G ok, `NO_REFERENCE`, 잘못된 schema.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square) [![spec Boards › Exchange](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Exchange-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest test_contracts.py](https://img.shields.io/badge/check-pytest%20test__contracts.py-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/test_contracts.py`

[English](README.en.md) · **한국어**

</div>

---

## 파일

| 파일 | 담은 것 |
| --- | --- |
| [`aig_request.bin`](aig_request.bin) | AI-G 요청 |
| [`aig_reply_golden.jsonl`](aig_reply_golden.jsonl) | AI-G 응답 |
| [`d3_reply_ok.jsonl`](d3_reply_ok.jsonl) | D3-G ok |
| [`d3_reply_no_reference.jsonl`](d3_reply_no_reference.jsonl) | `NO_REFERENCE` |
| [`d3_reply_bad_schema.jsonl`](d3_reply_bad_schema.jsonl) | 잘못된 schema |
| [`aig_boxes_mixed.json`](aig_boxes_mixed.json) | 여러 class가 섞인 detector 결과, AI-G 응답의 입력 |
| [`make_wire.py`](make_wire.py) | 위 파일들을 씁니다. docstring에 파일마다 설명이 있습니다 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P0, [BUILD_PLAN.md](../../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards › Exchange. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `uv run pytest tests/test_contracts.py` |

<p align="right"><a href="../../../README.md">↩ 상위 README로</a></p>
