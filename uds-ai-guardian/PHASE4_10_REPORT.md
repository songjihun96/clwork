# PHASE4_10_REPORT — AI 분석·수정·시험·승인·배포·시범·확장

- 작업일: 2026-12-01 · 진행 기록: [PHASE_PROGRESS.md](PHASE_PROGRESS.md)
- **실제 Claude 호출은 하지 않았다(API 키 없음).** 모든 AI 결과는 시험용 Mock 이 만들었고 화면·운영실·보고서에 "시험용 모의"로 표시된다.
- **운영 서버·운영 DB·운영 서비스·운영실 원본·준비해 원본은 건드리지 않았다.** 서버 A·B 는 읽기(자원 확인)만.
- 운영실 변경은 별도 브랜치 `guardian/ops-approval`(작업 폴더 `clwork-wt/ops-approval`)에만 있다. 원본 병합·배포 안 함.
- 지시문이 PHASE 9 중간에서 끊겼다. PHASE 9 의 나머지 지표와 PHASE 10 은 지시 1장·복구 지시 목록을 근거로 **가정**해 진행했다(§8).
- uds-ai-guardian 폴더는 **아직 커밋하지 않았다**(커밋 승인 대기).

## 1. 단계별 상태

| 단계 | 상태 | 한 줄 |
|---|---|---|
| PHASE 4 AI 분석 | **DONE(Mock) / 실호출 BLOCKED** | 공식 SDK 클라이언트·구조화 출력·비용·상한·중복 방지·코드 탐색·비밀 제외 완료. 실제 Claude 확인만 키 대기 |
| PHASE 5 자동 수정 | **DONE / PR BLOCKED** | 격리 worktree·guardian/fix 브랜치·검증·특별 위험 분리·금지 패턴. PR 은 GitHub 미로그인으로 안 만듦 |
| PHASE 6 시험·품질 | **DONE(일부 BLOCKED)** | 수정 전·후 비교, PASS/FAIL/BLOCKED/N/A, 회귀, 재수정 제한. 브라우저 호환성 자동 시험·네트워크 격리는 BLOCKED |
| PHASE 7 운영실 승인 | **DONE(별도 브랜치)** | 운영실 AI 탭·인증번호 재확인·커밋 묶기·무효화. 운영실 원본 반영은 승인 대기 |
| PHASE 8 배포·롤백 | **DONE(시험 환경) / 운영 BLOCKED** | pull 방식 에이전트·서명 묶음·백업·헬스체크·자동/승인 롤백. 운영 배포는 사용자 승인 전 안 함 |
| PHASE 9 시범 | **DONE(시험 사본·Mock)** | 실제 프로세스끼리 전체 흐름 반복(§6) |
| PHASE 10 확장(가정) | **DONE(등록 구조) / 실제 연동 BLOCKED** | 프로필 등록·서비스별 AI 정책·UDJ·기록해 등록. 두 서비스 저장소 복사본·SDK 적용은 승인 대기 |

## 2. 전체 흐름 (구현된 것)

```
서비스 SDK ─수집 키·서명─► Guardian 수집 API ─► Celery: 묶기·심각도·저장
   │                                             └─(새 묶음·회귀, 기준 심각도↑, 서비스 정책 허용)─► AI 분석
   │                                                     └─(ai_fix_auto)─► 수정 작업
   │     격리 worktree(guardian/fix/{svc}/error-{id}) ← 읽기 전용 저장소 복사본(커밋 고정)
   │     수정안 검증(허용 경로·제외·1회 일치·크기) → 커밋 → 특별 위험이면 멈춤(대표 검토)
   │     시험: 수정 전(baseline) vs 수정 후 → 실패면 재수정(최대 N, 같은 실패 반복 금지, 비용 상한)
   │     보고서 → 승인 요청(커밋 묶음) ─서명─► 운영실 AI 탭(대표 + 인증번호) ─서명─► 승인 결과
   │     승인 + 커밋 일치 + deploy_enabled + 대상 켜짐 → 배포 대기열
   └──── 배포 에이전트(대상 서버, pull) ─서명·해시·커밋 확인→ 백업 → 반영 → 재시작 → 헬스체크
                                         → 실패: 사전 승인 정책이면 자동 롤백, 아니면 운영실 긴급 롤백 승인
```

## 3. 만든 것

| 위치 | 내용 |
|---|---|
| `backend/app/ai/provider.py` | AnthropicProvider(공식 SDK 2.15, `messages.stream` + `output_config.format` json_schema + effort, 시간 제한·재시도·거절·잘림), MockProvider(시험 전용, 운영에서 시작 거부) |
| `backend/app/ai/analyze.py` · `prompts.py` | 분석 파이프라인, 데이터 태그로 감싼 프롬프트(인젝션 방어), 출력 검증(없는 파일 경로 제거 등) |
| `backend/app/ai/repo.py` | 읽기 전용 복사본 읽기(커밋 고정), 비밀 파일 제외·비밀 줄 가림, 스택 경로→저장소 경로, worktree·브랜치 보호 |
| `backend/app/ai/budget.py` | 단가 설정(USD/MTok), 하루·월 상한, 시간당 호출 상한, 요약 |
| `backend/app/ai/fix.py` · `checks.py` · `testing.py` | 수정 작업·검증·특별 위험·금지 패턴·ruff·bandit·수정 전후 시험·재수정·보고서·승인 요청 |
| `backend/app/ai/deploy.py` · `routers/deploy_agent.py` | 배포 대기열 조건, 결정적 묶음(sha256·HMAC), 에이전트 창구(poll·bundle·report), 결과 알림, 롤백 승인 요청 |
| `backend/app/ai/policy.py` · `onboard.py` | 서비스별 AI 정책, 프로필 등록(`python -m app.cli onboard-service`) |
| `backend/app/routers/ai.py` | 관리자 API(분석·작업·비용·저장소·배포 대상·에이전트 키). **승인 API 없음** |
| 마이그레이션 0003·0004 | ai_runs·error_analyses·fix_jobs·test_runs·service_repos·deploy_targets·deployments, 승인에 커밋, services.ai_policy |
| `deployer/guardian_deployer.py` | 배포 에이전트(표준 라이브러리, Python 3.10 문법 확인) |
| `frontend/src/pages/Ai.tsx` | AI 탭(상태·비용·작업·배포), 작업 상세(분석·diff·시험·승인·배포·비용·보고서), 오류 상세의 AI 분석 |
| 운영실(브랜치) `ops/backend/app/ai_guardian.py`, `ops/frontend/src/pages/Ai.jsx` | `/api/event/ai`, 승인 목록·상세·인증번호·결정, AI 탭 |
| `pilot/e2e_setup.py` · `e2e_pipeline.py` | 시범 저장소·스테이징·운영실 시험 서버·전체 흐름 자동 실행 |
| `onboarding/profiles/*.json` | 준비해·UDJ·기록해·새 서비스 템플릿 |

## 4. 문서·지시와 실제가 다른 점

| # | 지시·문서 | 실제 | 처리 |
|---|---|---|---|
| R1 | "Claude 로 분석" | 키 없음 | Mock 으로 흐름 완성, 실호출은 BLOCKED. 키 없으면 `blocked_no_key` 로만 남고 '완료'로 보이지 않음 |
| R2 | 새 서버 사지 않기 | 서버 C 계획 철회 | 모든 PHASE 를 이 PC 격리 환경(.local)에서. 운영 배치 후보는 서버 B(디스크 41 GB) — 승인 사항 |
| R3 | PR 자동 생성 | GitHub CLI 미로그인 | 로컬 브랜치까지(BLOCKED) |
| R4 | 운영실에 통합, 원본 수정 금지 | 둘 다 지키려면 별도 브랜치 | `guardian/ops-approval` 작업 폴더에서 구현·시험. 원본 반영은 승인 사항 |
| R5 | 승인된 Git 저장소 | 준비해 운영본은 git 이 아님(1단계) | 운영 백엔드를 읽기만 해서 만든 시범 저장소 `.local/repos/readyhae`(비밀 파일 제외 확인) |
| R6 | 격리 실행 | Windows: 네트워크 격리·gunicorn 불가 | 시험 환경 변수에서 비밀 제거·외부 주소를 닿지 않는 값으로. 네트워크 격리는 BLOCKED |
| R7 | 2-1 기존 기술 스택 유지 | 운영실 아래 탭이 7→8개 | 'AI' 탭 하나 추가(디자인·클래스 그대로) |

## 5. 시범 중 발견해 고친 문제

| # | 문제 | 고침 |
|---|---|---|
| B1 | 배포 묶음(tar.gz)의 gzip 머리에 만든 시각이 들어가 다시 만들면 해시가 달라짐 → 에이전트가 거절 | gzip 시각 0 고정·파일 정렬. 시험에 1.2초 간격 재생성 확인 추가 |
| B2 | 에이전트가 재시작 명령의 한글 출력을 못 읽어 **파일 반영 뒤에** 죽음 → 보고·롤백 없이 대상이 바뀐 채 남음 | UTF-8 로 읽기 + 반영 뒤 어떤 예외도 '헬스체크 실패'로 처리해 롤백 정책·보고를 반드시 거침 |
| B3 | Windows 에서 돌고 있는 스테이징 서버가 폴더를 잡아 초기화 실패 | 먼저 서버를 끄고 초기화 |
| B4 | 관리자 API 가 커밋 뒤 만료된 ORM 값을 읽어 500 | 응답 전 refresh |
| B5 | (시험 도구) 지난 시험이 남긴 승인 대기 작업 때문에 새 작업이 안 생김 — '같은 오류에 진행 중 작업 하나' 규칙이 정상 동작한 것 | 시범 스크립트가 시작 때 남은 작업 취소 |

## 6. 시범 결과(준비해 시험 사본, Mock AI)

[PILOT_RESULTS.md](PILOT_RESULTS.md) 참고.

## 7. 안전장치 요약

- **AI 는 승인할 수 없다.** Guardian 관리자 API 에 승인이 없고, 승인 결과는 운영실 서명 창구로만 들어온다. 운영실에서 승인·거절은 대표만, 인증번호 재확인.
- 승인 = 커밋 하나. 요청 뒤 커밋이 바뀌면 무효(409). 배포 묶음 만들 때 승인 커밋·작업 커밋·브랜치 끝을 다시 확인, 에이전트도 서명·해시·승인 커밋을 확인.
- 특별 위험(인증·권한·결제·개인정보·DB·암호화·보안·배포 설정)은 자동 진행하지 않음. 대표가 '특별 검토 뒤 진행'을 눌러야 시험·승인 요청으로 가고, 자동 배포 대상도 아님.
- 자동 배포하지 않는 파일: 마이그레이션·SQL·의존성·.env·서비스·nginx·Docker·배포 설정.
- 운영 대상은 기본 꺼짐, 켜기·자동 롤백 허용은 대표만. 설정 `auto_deploy_enabled`(승인 없는 배포)는 잠김 — 만들지 않음.
- 비용 상한(하루 5 USD·월 100 USD 기본, 시간당 30회) 넘으면 AI 만 멈추고 수집은 계속.
- 서비스별 AI 정책: 기록해(매우 민감)는 AI 로 보내지 않음(분석도 막힘).

## 8. 가정·남은 일·결정 사항

**가정**: PHASE 9 의 "운영 안정성 검증" 지표를 누락률·중복률·분석 성공률·수정 성공률·시험 통과율·승인→배포 성공률·단계별 시간·비용으로 정했다. PHASE 10 은 '세 서비스 + 앞으로의 서비스 등록 구조'로 보았다. 원문을 받으면 맞춰 고친다.

| BLOCKED | 풀리는 조건 |
|---|---|
| 실제 Claude 분석·수정 품질 확인 | Guardian 전용 Anthropic 키(+월 한도) → `.env.local` 에 `GUARDIAN_ANTHROPIC_API_KEY`, `GUARDIAN_AI_PROVIDER=anthropic` |
| PR 자동 생성 | GitHub 로그인 + 원격 저장소 쓰기 승인 |
| 운영실 원본 반영·운영 배포 | 대표 승인(브랜치 `guardian/ops-approval` 검토) |
| 운영 수집·운영 배포 | Guardian 을 둘 기존 서버 결정(서버 B 권장), 준비해 패치 적용·배포, 배포 에이전트 설치(전용 계정·좁은 권한) 승인 |
| UDJ·기록해 실제 연동 | 두 서비스 저장소 복사본(운영본 읽기)·시험 설정 정리·개인정보처리방침 검토 |
| 브라우저 호환성 자동 시험 | Playwright 등 설치 승인 |
| 네트워크 격리 시험 | Linux 시험 서버(컨테이너) |
