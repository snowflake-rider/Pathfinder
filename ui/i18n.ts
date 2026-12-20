// ui/i18n.ts: the viewer page's words in English and Korean, ported from topst-mini grid-navigation/ui (its t(ko, en)).
// Pure: no DOM, no storage reads. Language is display only: nothing here reaches /command or decides what the route shows.

export type Lang = "en" | "ko";

/** Where the tab remembers its choice. topst-mini kept it in a cookie; localStorage keeps it out of every request. */
export const LANG_KEY = "topst_lang";

/** topst-mini's rule: English only when the stored choice says so, Korean otherwise. */
export function parseLang(stored: string | null): Lang {
  return stored === "en" ? "en" : "ko";
}

/** Every string the page shows. `{0}` marks the one value filled in; command names, BEV-CAM, PI160 stay as they are. */
export const STRINGS = {
  "page.title": {
    en: "Pathfinder · BEV-CAM viewer",
    ko: "Pathfinder · BEV-CAM 뷰어",
  },
  "lang.label": { en: "Language", ko: "언어" },

  "recording.named": { en: "recording: {0}", ko: "녹화: {0}" },
  "recording.none": { en: "no recording", ko: "녹화 없음" },
  "recording.unnamed": { en: "unnamed", ko: "이름 없음" },
  "recording.time": { en: "Recording time", ko: "녹화 시간" },

  "restart.button": { en: "Restart", ko: "다시 시작" },
  "restart.name": { en: "Recording name", ko: "녹화 이름" },
  "restart.placeholder": {
    en: "Recording name (optional)",
    ko: "녹화 이름 (선택)",
  },
  "restart.ok": {
    en: 'Restarted; recording "{0}" opened',
    ko: '다시 시작했어요. 녹화 "{0}"을 열었어요.',
  },
  "restart.restarting": {
    en: "Pi160 is restarting and did not answer; nothing changed",
    ko: "Pi160이 다시 시작하는 중이라 응답하지 않았어요. 바뀐 것은 없어요.",
  },
  "restart.bad_origin": {
    en: "Refused: this page is not the viewer's origin",
    ko: "거부됨: 이 페이지는 뷰어의 출처가 아니에요.",
  },
  "restart.failed": { en: "Restart failed: {0}", ko: "다시 시작 실패: {0}" },

  "capture.CONNECTING": { en: "CONNECTING", ko: "연결 중" },
  "capture.STARTING": { en: "STARTING", ko: "시작 중" },
  "capture.LIVE": { en: "LIVE", ko: "라이브" },
  "capture.RESTARTING": { en: "RESTARTING", ko: "다시 시작 중" },

  "camera.online": { en: "Online", ko: "연결됨" },
  "camera.connecting": { en: "Connecting", ko: "연결 중" },
  "camera.offline": { en: "Offline", ko: "오프라인" },

  "page.error": {
    en: "The page could not draw the last reply; it tries again with the next one",
    ko: "마지막 응답을 그리지 못했어요. 다음 응답으로 다시 그려요.",
  },

  "stage.label": {
    en: "BEV-CAM overhead view",
    ko: "BEV-CAM 상단 카메라 화면",
  },
  "stage.none": { en: "No video", ko: "영상 없음" },
  "stage.restarting": { en: "Pi160 is restarting", ko: "Pi160 다시 시작 중" },

  "hidden.person": { en: "hidden: person in view", ko: "숨김: 사람 감지" },
  "hidden.stale": { en: "hidden: stale input", ko: "숨김: 입력 지연" },
  "hidden.missing_reply": {
    en: "hidden: a board did not reply",
    ko: "숨김: 보드가 응답하지 않음",
  },
  "hidden.rejected": {
    en: "hidden: a board reply was rejected",
    ko: "숨김: 보드 응답이 거부됨",
  },
  "hidden.gate_closed": {
    en: "hidden: waiting for three clean pairs",
    ko: "숨김: 정상 프레임 쌍 3개 대기 중",
  },
  "hidden.no_path": { en: "hidden: no path", ko: "숨김: 경로 없음" },
  "hidden.recalibrate": {
    en: "hidden: no floor reference, run python -m topst_nav calibrate",
    ko: "숨김: 바닥 기준 없음, python -m topst_nav calibrate 실행",
  },

  "route.shown": { en: "Route shown", ko: "경로 표시" },
  "route.unknown": { en: "Route unknown", ko: "경로 미확인" },
  "route.hidden": { en: "Route {0}", ko: "경로 {0}" },

  "legend.start": { en: "Start", ko: "출발" },
  "legend.goal": { en: "Goal", ko: "도착" },
  "legend.obstacles": { en: "Obstacles", ko: "장애물" },
  "legend.obstacleCount": { en: "Obstacles · {0}", ko: "장애물 {0}개" },
  "person.SEEN": { en: "Person in view", ko: "사람 감지" },
  "person.NONE": { en: "No person", ko: "사람 없음" },
  "person.UNKNOWN": { en: "Person unknown", ko: "사람 미확인" },
  "person.other": { en: "Person", ko: "사람" },

  "light.title": { en: "Traffic light", ko: "신호등" },
  "light.mockNote": { en: "Mock, 10 s per phase", ko: "모의, 10초마다 전환" },
  "light.noReading": { en: "No reading", ko: "수신 없음" },
  "light.latest": { en: "Latest reading", ko: "최근 수신" },
  "light.none": { en: "no signal", ko: "신호 없음" },
  "light.mock": { en: "mock {0}", ko: "모의 {0}" },
  "light.seconds": { en: "{0} s", ko: "{0}초" },
  "light.RED": { en: "RED", ko: "빨강" },
  "light.GREEN": { en: "GREEN", ko: "초록" },
  "light.UNKNOWN": { en: "UNKNOWN", ko: "미확인" },

  "facts.frame": { en: "Frame", ko: "프레임" },
  "facts.session": { en: "Session", ko: "세션" },
  "facts.rejects": { en: "Rejects", ko: "거부" },
  "facts.none": { en: "none", ko: "없음" },

  "chat.welcome": { en: "Welcome to Pathfinder!", ko: "Pathfinder에 오신 걸 환영해요!" },
  "chat.prompt": { en: "What should we call this session?", ko: "이번 세션의 이름을 정해 주세요." },
  "chat.note": {
    en: "Sending a name restarts Pi160 and opens a new recording with that name.",
    ko: "이름을 보내면 Pi160을 다시 시작하고 그 이름으로 새 녹화를 열어요.",
  },
  "chat.list": { en: "Session setup", ko: "세션 설정" },
  "chat.nameLabel": { en: "Session name", ko: "세션 이름" },
  "chat.placeholder": { en: "Enter a session name", ko: "세션 이름 입력" },
  "chat.quick": { en: "Quick start", ko: "빠른 시작" },
  "chat.quickHint": { en: "Start a new recording with a random name.", ko: "무작위 이름으로 새 녹화를 시작해요." },
  "chat.skip": { en: "Skip", ko: "건너뛰기" },
  "chat.skipHint": { en: "Keep watching the current session, unnamed.", ko: "이름 없이 지금 세션을 계속 봐요." },
  "chat.starting": { en: "Starting stream", ko: "스트리밍 준비 중" },
  "chat.name.control": {
    en: "The name cannot contain control characters.",
    ko: "이름에 제어 문자를 쓸 수 없어요.",
  },
  "chat.name.empty": { en: "Enter a name.", ko: "이름을 입력해 주세요." },
  "chat.name.too_long": { en: "The name can be at most {0} characters.", ko: "이름은 {0}자까지 쓸 수 있어요." },
} as const satisfies Record<string, Record<Lang, string>>;

export type Key = keyof typeof STRINGS;

/** The text for key in lang, with `{0}` filled in. */
export function t(lang: Lang, key: Key, value?: string | number): string {
  const text: string = STRINGS[key][lang];
  // A function replacement, so `$&`, `$'` and the like in a recording name stay literal text.
  return value === undefined ? text : text.replace("{0}", () => String(value));
}
