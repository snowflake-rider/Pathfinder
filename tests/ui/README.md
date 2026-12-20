# ui tests

`render.test.ts`: `render(view)`, video hidden outside LIVE, badge grey after 2 s, mock light. `page.test.tsx`: the React page's markup for each fixture (video hidden outside LIVE, the reason the route is hidden, Restart only with a reply, the light beside the video and never changing the navigation part, requests limited to `/view`, `/signal`, `/recording` and `POST /command`). `lang.test.tsx`: every string in both languages, each hidden reason in Korean, the KOR/ENG toggle changing words but no decision, element or request. `chat.test.tsx`: name rules, quick names in both languages, one Restart per name and none for Skip, the chat in both languages.

- **Owner:** P6 (BUILD_PLAN.md)
- **Spec:** design doc › Verification › View poll, Traffic side. The doc is the source of truth; this file only points to it.
- **Check:** `bun test tests/ui`
