# 문서 목록

Pathfinder 내비게이션 시스템의 설계를 주제별로 나눈 문서 모음이다.

[← 저장소 README](../README.md)

| 문서 | 내용 |
| --- | --- |
| [overview.md](overview.md) | 개요: 목표, 장비와 역할, 항상 지키는 규칙, 주요 결정 |
| [architecture.md](architecture.md) | 전체 구조와 흐름: 프레임 한 장의 흐름, 시작과 Restart, 기록, 보정 |
| [pi160-core.md](pi160-core.md) | Pi160 core: `NavState`, `step()`, 리듀서 규칙, 시간 예산 |
| [pi160-worker.md](pi160-worker.md) | Pi160 worker: `io/` 모듈, HTTP, 그리기, 영상 인코더 |
| [pi160-service.md](pi160-service.md) | 서비스와 모니터링: systemd 유닛, watchdog, Beszel |
| [boards.md](boards.md) | 보드: AI-G, D3-G, 바닥 감지 |
| [viewer.md](viewer.md) | 뷰어: 화면, HTTP 경로, `ViewState`, 명령 |
| [mac-mini.md](mac-mini.md) | Mac mini: 레코더, NATS, Protobuf |
| [verification.md](verification.md) | 검증: 테스트, 빌드 순서, 도구, 저장소 구조 |
| [traffic.md](traffic.md) | 신호등 쪽: signal-node와 Mac이 받는 신호 정보 |
