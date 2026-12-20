<div align="center">

# `tests/ui`

**Viewer 테스트: `render(view)`, React 페이지, 두 언어, 이름 짓기 채팅.**

![Bun](https://img.shields.io/badge/bun-test-000000?style=flat-square&logo=bun&logoColor=white) ![owner P6](https://img.shields.io/badge/owner-P6-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check bun test tests/ui](https://img.shields.io/badge/check-bun%20test%20tests%2Fui-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `bun test tests/ui`

[English](README.en.md) · **한국어**

</div>

---

## 파일

| 파일 | 검사하는 것 |
| --- | --- |
| [`render.test.ts`](render.test.ts) | `render(view)`, LIVE가 아닐 때 영상 숨김, 2 s 뒤 badge 회색, mock 신호등 |
| [`page.test.tsx`](page.test.tsx) | fixture마다 React 페이지의 markup: LIVE가 아닐 때 영상 숨김, 경로를 숨긴 이유, 응답이 있을 때만 Restart, 영상 옆의 신호등이 navigation 부분을 절대 바꾸지 않음, 요청은 `/view`, `/signal`, `/recording`, `POST /command`로 제한 |
| [`lang.test.tsx`](lang.test.tsx) | 모든 문자열이 두 언어로 있음, 숨김 이유마다 한국어 문구, KOR/ENG 토글은 단어만 바꾸고 판단, 요소, 요청은 바꾸지 않음 |
| [`chat.test.tsx`](chat.test.tsx) | 이름 규칙, 두 언어의 빠른 이름, 이름마다 Restart 한 번, Skip에는 Restart 없음, 두 언어의 채팅 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P6, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › View poll, Traffic side. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `bun test tests/ui` |

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
