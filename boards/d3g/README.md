<div align="center">

# `boards/d3g`

**D3-G 바닥 워커(Python, OpenCV).**

![Python OpenCV](https://img.shields.io/badge/Python-OpenCV-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec Boards › D3-G worker](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20D3--G%20worker-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/boards](https://img.shields.io/badge/check-pytest%20tests/boards-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/boards`

[English](README.en.md) · **한국어**

</div>

---

매번 시작할 때 zipapp 하나로 묶여 SSH stdin으로 보내집니다.

## 파일

| 파일 | 역할 |
| --- | --- |
| [`worker.py`](worker.py) | 바닥 워커 |
| [`__main__.py`](__main__.py) | 워커 실행: `python -m boards.d3g` 또는 zipapp |
| [`build_zipapp.py`](build_zipapp.py) | zipapp 빌드 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P3, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards › D3-G worker, Boards › Floor detection |
| ✅ **검사** | `uv run pytest tests/boards` |

설계 문서가 기준입니다. 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
