<div align="center">

# `.claude/skills/verify-topst-nav/features`

**topst-rebuild 내비게이션 검증 지도: 뷰어 사용자가 보는 내비게이션 동작을 검증하기 위해 관리하는 원본.**

![Markdown](https://img.shields.io/badge/Markdown-000000?style=flat-square&logo=markdown&logoColor=white)

**[루트 README](../../../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih)**

[English](README.en.md) · **한국어**

</div>

---

조작하기 전에 이 색인을 읽고, 그다음 해당하는 기능 파일을 레시피로 따르세요.

## 기능

| 기능 | 증명하는 것 |
| --- | --- |
| [Route visibility](route-visibility.md) | 사람, 오래된 입력, 또는 없거나 잘못되었거나 빈 응답이 있으면 경로가 숨겨지고, 사람이 없는 새 쌍이 세 번 이어진 뒤에야 다시 나타납니다. |
| [Restart](restart.md) | Restart는 모든 상태에서 Ok로 답하고, worker는 0으로 종료하며, 다시 실행된 worker는 `seq`가 0부터 시작하는 새 세션입니다. |
| [Floor detection](floor-detection.md) | 빈 바닥 기준(empty-floor reference)이 없으면 모든 프레임이 `recalibrate`로 보류되고, 빈 D3-G 목록은 경로를 막으며, 횡단보도를 가로지르는 벽은 `no_path`를 냅니다. |

## 기본 전제 조건

- `verify.sh preflight`가 통과합니다.
- replay worker는 이번 실행에서 `verify.sh launch`로 `http://127.0.0.1:8766`에 가짜 카메라와 가짜 보드로 시작했습니다. 실제 카메라는 절대 쓰지 않고, 전면 카메라도 절대 쓰지 않습니다. worker는 새 세션으로 STARTING에서 시작해 `seq`가 오르며 LIVE가 되었습니다.
- `verify.sh doctor`가 통과합니다.

## 조작 규칙

- 시나리오는 launch 때 `src/topst_nav/replay/scenarios.py`에서 고릅니다: `clear`, `wall`, `person`, `crc_bad`, `no_reference`, `empty`, `board_timeout`, `capture_end`, `stall`. 레시피에 다른 말이 없으면 모든 레시피를 새 `launch SCENARIO=<name>`에서 시작하세요.
- 고정된 sleep이 아니라 `verify.sh await`로 기다리세요. 예산이 짧아서(`frame_fresh_ms` 200, `board_reply_ms` 150) sleep은 실행을 느리게 하고 경쟁 상태도 가립니다.
- 이름은 글자 그대로 받아들이세요. 명령 종류는 `restart` 하나뿐이고, `{"result":"ok"}`로 답하며, 다른 본문은 모두 400 `BAD_COMMAND`로 답합니다.

## 증명과 건너뜀 보고

- 각 주장에는 기능 ID, 하위 기능 ID, run id, 세션, 증거 파일을 적습니다.
- 명령 증명에는 이전 뷰, 요청, 응답, 이후 뷰가 있어야 합니다.
- 레시피에 필요한 시나리오가 replay에 없으면, 그 여정은 미검증으로 보고하고 빠진 시나리오의 이름을 적습니다. 통과하는 더 쉬운 시나리오로 절대 바꾸지 마세요.
- 하위 기능을 목록에 있는 진입점과 다른 진입점으로 검증했다고 보고하지 마세요.

## 기능 파일 형식

각 기능 파일은 H1과 사용자에게 보이는 동작을 설명하는 문단 하나로 시작하고, 그다음 정확히 네 개의 H2가 이 순서로 옵니다: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.sh`, `Gotchas`.

<p align="right"><a href="../../../../README.md">↩ 상위 README로</a></p>
