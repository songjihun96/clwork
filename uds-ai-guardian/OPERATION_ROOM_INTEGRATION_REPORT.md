# OPERATION_ROOM_INTEGRATION_REPORT — 운영실(ops.ggm.kr) 통합

- 2026-12-02. 결론: **연동은 구현·시험 완료(별도 브랜치의 운영실 시험 서버 ↔ Guardian, 실제 HTTP·서명)**, **운영 운영실에는 반영 안 됨(BLOCKED: 대표 승인)**. 운영실 기존 기능·데이터 구조는 바꾸지 않고 새 창구·새 표만 더했다.

## 1. 기존 운영실 조사(1단계 OPERATION_ROOM_ANALYSIS.md + 이번 확인)

| 항목 | 기존 운영실 |
|---|---|
| 인증 | 휴대폰 인증번호(SENS 문자) → 세션 쿠키, 초대 링크로 가입 |
| 권한 | owner(대표)·일반 사용자, `auth.require_owner` |
| 알림 | 앱 푸시·문자, 분류별 설정(notify.py) |
| 외부 연동 | ops-agent·ops-bridge(서비스→운영실 문의 창구), 서명된 이벤트 |
| 데이터 | SQLite(ops.db) |

새 관리자 플랫폼·새 알림 채널을 만들지 않고 **운영실의 인증·권한·알림을 그대로 썼다**.

## 2. 연동 방식 — Adapter

| Guardian 설정 `GUARDIAN_OPS_ROOM_MODE` | 동작 | 상태 |
|---|---|---|
| `disabled` | 아무것도 보내지 않음(운영 기본값) | ✅ |
| `mock` | 모의 운영실(시험) | ✅ 시험 |
| `http` | 실제 운영실로 서명 HTTP | ✅ 운영실 **시험 서버**(8611)와 실제 통신 확인 |

계약 v1(OPS_ROOM_API_CONTRACT.md): 서명 `HMAC(ts\nnonce\nMETHOD\npath\nsha256(body))`, nonce 재사용 거절, IP 허용 목록. 12-01 에 선택 칸만 더함(kind=rollback, risk=special, fix_job_id, commit_sha, branch, outcomes…) — 기존 칸은 그대로.

## 3. 구현된 연동

| 방향 | 창구 | 위치 | 확인 |
|---|---|---|---|
| Guardian → 운영실 | 오류 감지·AI 분석·작업 상태·승인 요청·배포 결과 이벤트 `POST /api/event/ai` | 운영실 `ai_guardian.py`(브랜치) | 시범: 승인 요청·배포 결과 도착, 운영실 시험 31 |
| 운영실 화면 | AI 탭: 대기·상세(분석·diff·시험)·결정 | `pages/Ai.jsx`(브랜치) | 브라우저 확인(12-01) |
| 운영실 → Guardian | 결정 결과(서명) `POST /api/integrations/ops-room/approval-result` | Guardian | C12~C15 |
| 운영실 → Guardian | 승인 상세 조회 `GET …/approvals/{id}` | Guardian | 시범 |
| 승인 규칙 | 승인·거절 = **대표 + 인증번호(목적 ai_approve)**, 재수정·추가 검토 = 로그인 사용자 | 운영실 | C12~C15 |
| 롤백 승인 | kind=rollback 승인 → Guardian 이 에이전트에 롤백 지시 | 양쪽 | C15 |
| 읽기 전용 오류 창구 | 운영실 `GET /api/guardian/errors`(a964a6f) ↔ Guardian `OpsErrorsClient` | 커밋만 | 시험 26(당시) |

운영실 변경 규모(브랜치 `guardian/ops-approval` ec7d085, `clwork-wt/ops-approval`): 8개 파일, +622줄 −1줄(main.py 의 라우터 등록 1줄 바뀜). 기존 표·기존 화면 동작 변경 없음.

## 4. 운영실과 실제 통신이 확인되지 않은 것

| 항목 | 상태 | 이유 |
|---|---|---|
| **운영 운영실(ops.ggm.kr)** 과의 통신 | **BLOCKED** | 브랜치 미병합·미배포(대표 승인), 운영 Guardian 서버 없음 |
| 운영실 문자(SENS) 실제 발송 | 미확인 | 시험 서버는 dry 기록만 |
| 운영실 푸시 알림(AI 분류) | 코드만 | 시험 서버에 구독 없음 |
| Guardian 쪽 무효(코드 바뀜)를 운영실에 즉시 알림 | NOT_STARTED | 결정 때 409 로 앎(배포는 막힘) |

## 5. 운영 반영 순서(승인 뒤)

1. 운영실 브랜치 ec7d085 검토 → 원본 병합 → 운영실 시험 31 → 운영 배포(배포 기록 문서·공지 규칙 따름)
2. 운영 Guardian 서버 준비 → 양쪽 토큰·비밀값 교환(서버 `.env` 에만) → `GUARDIAN_OPS_ROOM_MODE=http`
3. 시험 이벤트 1건(서비스 화면 '시험 이벤트 보내기') → 운영실 AI 탭에서 확인
4. 첫 승인은 대표와 함께
