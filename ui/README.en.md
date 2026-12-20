<div align="center">

# `ui`

**The viewer page, in the look of topst-mini's viewer (Astryx components, neutral theme, dark).**

![TypeScript / Bun](https://img.shields.io/badge/TypeScript%20%2F%20Bun-000000?style=flat-square&logo=bun&logoColor=white) ![React](https://img.shields.io/badge/React-61DAFB?style=flat-square&logo=react&logoColor=black) [![owner: P6](https://img.shields.io/badge/owner-P6-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Viewer](https://img.shields.io/badge/spec-Viewer-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: bun test tests/ui](https://img.shields.io/badge/check-bun%20test%20tests%2Fui-2ea44f?style=flat-square)

**[Root README](../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `bun test tests/ui`

**English** · [한국어](README.md)

</div>

---

| File | Holds |
| --- | --- |
| [`app.ts`](app.ts) | All of the page's logic (`render(view, lang)`, the light badge, outcome text). Pure. |
| [`i18n.ts`](i18n.ts) | Every string in English and Korean, as topst-mini's KOR/ENG toggle did. The header toggle keeps the choice in `localStorage` (`topst_lang`, Korean unless it says `en`) and changes text only. |
| [`chat.ts`](chat.ts) | topst-mini's opening chat as a pure step. A typed or quick name is checked and sent as the same Restart the header sends (`POST /command`); the chat closes when `/view` reports a new session LIVE. Skip sends nothing. |
| [`viewer.tsx`](viewer.tsx) | Paints it in React and polls `/view`, `/signal`, `/recording`. |
| [`index.html`](index.html) | The shell. |
| [`style.css`](style.css) | The page layer. |

Video plays in `<moq-watch>`.

## Build

None on disk. [`recorder/bundle.ts`](../recorder/bundle.ts) builds `/app.js` and `/style.css` from these files and `bun.lock` on each request. [`Astryx-LICENSE`](Astryx-LICENSE) and [`StyleX-LICENSE`](StyleX-LICENSE) go into the script's notices.

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P6, see [BUILD_PLAN.md](../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Viewer |
| ✅ **Check** | `bun test tests/ui` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../README.en.md">↩ Back to top-level README</a></p>
