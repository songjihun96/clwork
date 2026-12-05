# AI Workforce — AI 회사 운영 시스템

Google Docs 의 날짜별 요청을 읽어 업무로 만들고, Claude Code 서브에이전트(AI 직원)가 기획·개발·QA·보안 검토를 하며,
그 **실제 실행**을 픽셀아트 가상 사무실에서 보여 줍니다.

- 시각 참고: `docs/ai-company-office-reference.webp` (구조·분위기만 참고, 이미지는 화면에 쓰지 않음. 캐릭터·가구는 코드로 직접 그림)
- 처음 상태: 모든 운영 토글 꺼짐(DRY RUN). Claude CLI 로그인·Google OAuth·프로젝트 등록 전에는 실제 작업 단계가 `BLOCKED` 로 남습니다.

## 빠른 시작

```powershell
cd ai-workforce/backend
.venv\Scripts\python.exe -m pytest -q                         # 시험
.venv\Scripts\python.exe -m app.cli dry-run --doc-json <문서.json>   # 인증 전 오프라인 확인
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8710  # API
cd ../frontend; npm install; npm run dev                      # 화면 http://localhost:5210
```

## 문서

| 문서 | 내용 |
|---|---|
| [docs/INITIAL_ENVIRONMENT_AUDIT.md](docs/INITIAL_ENVIRONMENT_AUDIT.md) | Phase 0 진단, 실제 문서 DRY RUN 결과, 위험 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 구조·모듈·화면 상태의 근거 |
| [docs/GOOGLE_OAUTH_SETUP.md](docs/GOOGLE_OAUTH_SETUP.md) | OAuth 설정, 권한, 댓글 고정 제한 |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | 실행·명령·켜는 순서·백업·되돌리기 |
| [docs/SECURITY.md](docs/SECURITY.md) | 권한·차단·남은 위험 |
| [docs/TEST_PLAN.md](docs/TEST_PLAN.md) | 21개 시나리오 결과(PASS/BLOCKED/NOT RUN) |

## 직원(.claude/agents)

team-leader · planner · frontend-developer · backend-developer · uiux-designer · qa-tester · security-reviewer · document-manager · infrastructure-operator
