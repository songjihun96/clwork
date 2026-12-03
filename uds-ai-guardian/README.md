# UDS AI Guardian

- **3단계(2026-12-01)**: 오류 수집·모니터링 — 수집 API·SDK(`sdk/`)·시범(준비해) 시험 사본(`pilot/`)·관리자 화면 확장. 결과는 [PHASE3_IMPLEMENTATION_REPORT.md](PHASE3_IMPLEMENTATION_REPORT.md). 준비해 원본·운영 서버는 건드리지 않음, 커밋 안 함.
- 2단계(2026-12-01): 중앙 관리 시스템 기반 구축 — 코드 `backend/`·`frontend/`·`deploy/`, 결과는 [PHASE2_IMPLEMENTATION_REPORT.md](PHASE2_IMPLEMENTATION_REPORT.md). 운영 배포·커밋 안 함.
- 1단계(2026-11-30): 사전 조사(아래)

## 3단계 문서

| 문서 | 내용 |
|---|---|
| [PHASE3_IMPLEMENTATION_REPORT.md](PHASE3_IMPLEMENTATION_REPORT.md) | 만든 것·문서와 다른 점·완료 조건·안 한 것·고친 문제·대표 결정 |
| [ERROR_COLLECTION_API.md](ERROR_COLLECTION_API.md) | 수집 API 4개·수집 키·조회 API·상태 판정·운영실 알림·브라우저 창구 |
| [MONITORING_AGENT_GUIDE.md](MONITORING_AGENT_GUIDE.md) | Python·브라우저 SDK 붙이는 법, 설정, 중앙 멈춤 때 동작, 끄기 |
| [ERROR_EVENT_SCHEMA.md](ERROR_EVENT_SCHEMA.md) | 오류 칸, 새 표, fingerprint·심각도 규칙, 저장 상한·보관 |
| [PRIVACY_AND_SECURITY_REPORT.md](PRIVACY_AND_SECURITY_REPORT.md) | 모으지 않는 것, 3중 가림, AI 제외 표시, 수집 API 보안, 남은 위험 |
| [MONITORING_PERFORMANCE_REPORT.md](MONITORING_PERFORMANCE_REPORT.md) | SDK 켜기/끄기·중앙 멈춤 때 응답 시간·메모리·네트워크 |
| [TEST_REPORT.md](TEST_REPORT.md) | 요청 시험 16개(성공 15·부분 1), 자동 시험 72개 |
| [PHASE4_READINESS_REPORT.md](PHASE4_READINESS_REPORT.md) | PHASE 4 진행 가능 여부(조건부) |

## 2단계 문서

| 문서 | 내용 |
|---|---|
| [PHASE2_IMPLEMENTATION_REPORT.md](PHASE2_IMPLEMENTATION_REPORT.md) | 완료·미완성 기능, 환경 차이, PHASE 3 준비 상태 |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | 표 15개, 암호화·감사 로그 트리거 |
| [API_SPECIFICATION.md](API_SPECIFICATION.md) | API·권한표 |
| [SECURITY_IMPLEMENTATION.md](SECURITY_IMPLEMENTATION.md) | 보안 구현과 남은 위험 |
| [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) | Docker Compose 배포·로컬 개발 |
| [TEST_REPORT.md](TEST_REPORT.md) | 시험 34개·화면 확인·미검증 항목 |
| [OPS_ROOM_API_CONTRACT.md](OPS_ROOM_API_CONTRACT.md) | 운영실 ↔ Guardian 계약 v1 |

# 1차 사전 조사 (2026-11-30)

우리동네소프트 서비스의 오류를 모아 Claude 로 분석하고, 사람이 승인한 수정만 반영하는 시스템을 만들 수 있는지 조사했다. 이번 단계는 **조사와 문서 작성뿐**이다. 운영 서버, DB, 서비스 파일, nginx, 방화벽은 건드리지 않았다.

## 문서

| # | 문서 | 내용 |
|---|---|---|
| 1 | [SERVER_ANALYSIS.md](SERVER_ANALYSIS.md) | 서버 A·B 사양, 자원, 포트, 서비스, 버전, 디스크, 외부 연결 |
| 2 | [OPERATION_ROOM_ANALYSIS.md](OPERATION_ROOM_ANALYSIS.md) | 운영실 인증·권한·알림·수집·API, 승인 흐름을 붙일 수 있는지 |
| 3 | [SERVICE_COMPATIBILITY.md](SERVICE_COMPATIBILITY.md) | UDJ·기록해·준비해의 스택, 개인정보, 의존 관계, 배포, 새로 발견한 운영 사항 |
| 4 | [PILOT_SERVICE_RECOMMENDATION.md](PILOT_SERVICE_RECOMMENDATION.md) | 시범 서비스 점수표와 추천 |
| 5 | [DEPLOYMENT_METHOD_COMPARISON.md](DEPLOYMENT_METHOD_COMPARISON.md) | GitHub Actions / 배포 에이전트 / 혼합 비교 |
| 6 | [SECURITY_ASSESSMENT.md](SECURITY_ASSESSMENT.md) | 위협과 대응, 기존 보안 사항, Claude 로 보낼 데이터 원칙 |
| 7 | [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) | 중앙 서버, Claude 연동, 단계별 개발 순서, 대표 결정 목록 |

## 추천 한 줄씩

- **시범 서비스**: 준비해 (가중 점수 4.10, 기록해 2.90, UDJ 2.55)
- **중앙 서버**: 운영과 분리된 새 소형 서버 C. 서버 A 에는 수집(기존 운영실 수집기)과 반영(배포 에이전트)만 둔다
- **배포**: 혼합 방식을 단계적으로. Actions 는 시험·빌드만 하고 운영 키는 갖지 않는다. 반영은 서버 A 의 배포 에이전트가 운영실 승인 + 서명이 맞는 묶음만 가져가서 하고, 실패하면 자동으로 되돌린다
- **개발 순서**: 기준점 맞추기 → 관찰(분석만) → 제안(수정안·시험) → 승인 배포(준비해 백엔드만) → 4주 평가 → 기록해 → UDJ

## 표기

- **[확인]** 이번 조사에서 직접 본 사실
- **[메모]** 예전 작업 기록에 있지만 이번에 다시 보지 않은 것
- **[의견]** 판단
- **[추정]** 어림값
- **[확인 필요]** 아직 모르는 것
