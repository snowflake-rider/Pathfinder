<div align="center">

# `ui`

**topst-mini 뷰어의 모습을 따른 뷰어 페이지 (Astryx 컴포넌트, neutral 테마, 다크).**

![TypeScript / Bun](https://img.shields.io/badge/TypeScript%20%2F%20Bun-000000?style=flat-square&logo=bun&logoColor=white) ![React](https://img.shields.io/badge/React-61DAFB?style=flat-square&logo=react&logoColor=black) [![owner: P6](https://img.shields.io/badge/owner-P6-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Viewer](https://img.shields.io/badge/spec-Viewer-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: bun test tests/ui](https://img.shields.io/badge/check-bun%20test%20tests%2Fui-2ea44f?style=flat-square)

**[루트 README](../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `bun test tests/ui`

[English](README.en.md) · **한국어**

</div>

---

| 파일 | 내용 |
| --- | --- |
| [`app.ts`](app.ts) | 페이지의 모든 로직 (`render(view, lang)`, 신호등 배지, 결과 문구). 순수 함수입니다. |
| [`i18n.ts`](i18n.ts) | 모든 문자열을 영어와 한국어로 담습니다. topst-mini의 KOR/ENG 토글과 같은 방식입니다. 헤더 토글은 선택을 `localStorage`(`topst_lang`, `en`이 아니면 한국어)에 저장하고 문구만 바꿉니다. |
| [`chat.ts`](chat.ts) | topst-mini의 시작 채팅을 순수한 단계로 옮긴 것입니다. 입력하거나 빠른 선택으로 고른 이름을 확인한 뒤, 헤더가 보내는 것과 같은 Restart(`POST /command`)로 보냅니다. `/view`가 새 세션의 LIVE를 알리면 채팅이 닫힙니다. Skip은 아무것도 보내지 않습니다. |
| [`viewer.tsx`](viewer.tsx) | React로 그리고 `/view`, `/signal`, `/recording`을 폴링합니다. |
| [`index.html`](index.html) | 셸. |
| [`style.css`](style.css) | 페이지 레이어. |

영상은 `<moq-watch>`에서 재생됩니다.

## 빌드

디스크에 빌드 결과물은 없습니다. [`recorder/bundle.ts`](../recorder/bundle.ts)가 요청마다 이 파일들과 `bun.lock`으로 `/app.js`와 `/style.css`를 만듭니다. [`Astryx-LICENSE`](Astryx-LICENSE)와 [`StyleX-LICENSE`](StyleX-LICENSE)는 스크립트의 고지문에 들어갑니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P6, [BUILD_PLAN.md](../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Viewer |
| ✅ **검사** | `bun test tests/ui` |

기준은 문서이며, 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../README.md">↩ 상위 README로</a></p>
