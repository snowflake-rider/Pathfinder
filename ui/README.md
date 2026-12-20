# ui

The viewer page, in the look of topst-mini's viewer (Astryx components, neutral theme, dark). `app.ts` holds all of its logic (`render(view)`, the light badge, outcome text) and is pure. `viewer.tsx` paints it in React and polls `/view`, `/signal`, `/recording`. `index.html` is the shell, and `style.css` is the page layer. Video plays in `<moq-watch>`.

- **Build:** none on disk. `recorder/bundle.ts` builds `/app.js` and `/style.css` from these files and `bun.lock` on each request. `Astryx-LICENSE` and `StyleX-LICENSE` go into the script's notices.
- **Owner:** P6 (BUILD_PLAN.md)
- **Spec:** design doc › Viewer. The doc is the source of truth; this file only points to it.
- **Check:** `bun test tests/ui`
