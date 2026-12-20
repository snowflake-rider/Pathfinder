<div align="center">

# `tests/ui`

**Viewer tests: `render(view)`, the React page, both languages and the naming chat.**

![Bun](https://img.shields.io/badge/bun-test-000000?style=flat-square&logo=bun&logoColor=white) ![owner P6](https://img.shields.io/badge/owner-P6-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check bun test tests/ui](https://img.shields.io/badge/check-bun%20test%20tests%2Fui-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `bun test tests/ui`

**English** · [한국어](README.md)

</div>

---

## Files

| File | Checks |
| --- | --- |
| [`render.test.ts`](render.test.ts) | `render(view)`, video hidden outside LIVE, badge grey after 2 s, mock light |
| [`page.test.tsx`](page.test.tsx) | The React page's markup for each fixture: video hidden outside LIVE, the reason the route is hidden, Restart only with a reply, the light beside the video and never changing the navigation part, requests limited to `/view`, `/signal`, `/recording` and `POST /command` |
| [`lang.test.tsx`](lang.test.tsx) | Every string in both languages, each hidden reason in Korean, the KOR/ENG toggle changing words but no decision, element or request |
| [`chat.test.tsx`](chat.test.tsx) | Name rules, quick names in both languages, one Restart per name and none for Skip, the chat in both languages |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P6, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › View poll, Traffic side. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `bun test tests/ui` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
