# PHASE 1 — 기존 프로젝트 분석 보고서 (포트폴리오 시스템)

작성일: 2026-12-08 · 대상 저장소: `songjihun96/clwork`

## 0. 결론 요약

| 항목 | 결과 |
|---|---|
| **기록해** | `hs-portal/diary-backend`(FastAPI) + `hs-portal/frontend-journal`(React/Vite). 이번 작업 대상. |
| **출근해** | **이 저장소에 존재하지 않는다.** 코드·문서·배포 설정 어디에도 "출근해"가 없다. 강의·커리큘럼·학습 진도·시험·과제 기능을 가진 코드도 없다. |
| 비슷한 이름의 `work-backend`/`frontend-work` | "우리업무(workwoori.ggm.kr)" — 사내 근태·할 일·급여·정산 도구. 학습 플랫폼이 아니며 별도 계정 체계(`work_users`, `WORK_SECRET_KEY`)를 쓴다. 지시서의 "출근해" 요구사항(강의·커리큘럼 연동)과 맞지 않으므로 **수정하지 않는다.** |
| 원칙 적용 | "현재 작업 중인 프로젝트만 수정한다 / 다른 서비스 코드에 접근하지 않는다"에 따라 **기록해만 구현**한다. 출근해는 해당 저장소가 연결되면 같은 설계(본 문서 PHASE 2)를 그대로 이식할 수 있게 모듈을 서비스 독립적으로 만든다. |

## 1. 프론트엔드·백엔드 구조

```
hs-portal/
  diary-backend/        기록해 API (FastAPI, :8100)  ← 수정 대상
    app/main.py         라우트 대부분(6,600줄, @app 직접 등록)
    app/notices.py      APIRouter 로 분리된 첫 모듈 (include_router)
    app/models.py       SQLAlchemy 모델
    app/auth.py         자체 JWT(HS256), require_roles
    app/ai_jobs.py      AI 작업 큐(DB 스레드 / Redis 워커)
    app/llm.py          Anthropic Messages API 호출(서킷브레이커·키 풀·동시성 게이트)
    app/ai_portfolio.py 기존 블록형 포트폴리오 AI(테마 추천·생성·첨삭·사진 설명)
    app/privacy.py      개인정보 가명처리·유출 검사
    app/image_store.py  포트폴리오 사진 로컬 저장(원본·웹·썸네일)
    app/doc_store.py    연구 첨부파일 로컬 저장
    app/resume_export.py 자소서 PDF/DOCX/HWPX(reportlab, 한글 글꼴 탐색)
    tests/*.py          스크립트형 통합 검사(TestClient, sqlite 임시 DB)
  frontend-journal/     기록해 웹 (React 18 + react-router 6 + Vite 6)  ← 수정 대상
  backend/, frontend/   UDJ(우리동네 직업계고) — 계정 원본. 수정하지 않음
  work-backend/, frontend-work/  우리업무 — 수정하지 않음
  research-backend/, frontend-research/, frontend-cs/  별도 서비스 — 수정하지 않음
```

## 2. DB 및 ORM

- SQLAlchemy 2.0 선언형. 운영 PostgreSQL(`DATABASE_URL`), 로컬 SQLite(`diary.db`).
- **마이그레이션 도구 없음.** 기동 시 `Base.metadata.create_all()`(새 표 생성) + `_ensure_columns()`(기존 표에 칸 추가)로 스키마를 맞춘다.
- 이번 작업은 **새 표만 추가**하고 기존 표는 건드리지 않는다 → `create_all` 경로로 안전하게 생성된다. 운영 반영용으로 PostgreSQL SQL 마이그레이션(up/down)을 별도로 제공한다.

## 3. 인증 및 권한

- 계정 원본은 UDJ. 로그인 시 UDJ 확인 후 기록해 자체 JWT 발급(`auth.py`).
- 역할: `student`, `teacher`, `school`, `admin` (`require_roles`). 학교 간 격리는 `school_id`, 담임 관계는 `teacher_udj_id`.
- 기존 포트폴리오 API는 모두 `student_id == user.id`로 소유자 검사(IDOR 방지) 후 404.
- AI 기능은 ① 키 존재 ② 학생 AI 동의(`AiConsent`) ③ 이용권(`require_subscription`, 학교 좌석/개인 구독)을 요구.

## 4. 파일 저장소

- 로컬 디스크 `MEDIA_ROOT`(기본 `diary-backend/media/`). 정적 서빙 없음 — 모든 파일은 권한 검사 후 API가 스트리밍.
- 기존 사진: JPEG 재인코딩(원본·웹 1600px·썸네일 320px), `exif_transpose` 적용. **content-type 헤더만 믿고 검사**, GIF 허용, 공개 사진은 `visibility=shared` 포트폴리오에 묶인 경우 무인증 접근 가능.
- nginx `client_max_body_size 12m`.

## 5. 관리자 기능

- `/admin`(Admin.jsx) 탭: 통계·좌석 주문·개인 주문·무료체험·공지·미확인 입금·설정·감사 로그.
- `AuditLog` 표 + `write_audit()` — 관리자 조치 로그로 재사용 가능.
- `Setting` 키-값 표 — 업로드 제한 등 운영 설정 저장에 재사용 가능.

## 6. 기존 AI 연동

- `llm.py`가 Anthropic Messages API를 `requests`로 직접 호출. 모델은 `AI_MODEL`(기본 `claude-sonnet-4-6`), 이미지 입력(base64) 지원 → **사진 분석 가능**.
- 모든 AI 요청은 `ai_jobs.enqueue()` → 백그라운드 처리 → 화면이 `GET /api/ai/jobs/{id}` 폴링.
- 개인정보 가명처리(`privacy.build(user).mask/unmask`)를 거쳐 전송. 동의 없으면 전송하지 않음.
- **새 AI 서비스를 만들 필요 없음** — 이 큐·호출 계층을 그대로 쓴다.

## 7. 모바일 앱 및 웹 구조

- **네이티브 앱 없음.** 저장소에 iOS/Android/React Native/Capacitor 코드가 없다. 모바일은 반응형 웹(+ `start-mobile.bat` 로컬 테스트)이다.
- 따라서 "앱의 네이티브 권한 정책"은 해당 없음. 사진 촬영·사진첩은 `<input type="file" accept="image/*" capture>`와 다중 선택으로 모바일 브라우저에서 처리한다.
- 기존 블록형 포트폴리오 편집기는 900px 미만에서 "PC로 오라"고 안내함 → 신규 활동형 포트폴리오는 **모바일 우선**으로 만든다.

## 8. 배포·서버 환경

- 네이버 클라우드 단일 서버, nginx + systemd(gunicorn+uvicorn 워커), certbot. `deploy/diary-backend.service`, `deploy/nginx-diary.conf`.
- 프런트는 `npm run build` 결과(`dist/`)를 nginx가 서빙, SPA fallback.
- PDF 글꼴: `fonts-nanum` 설치 필요(기존 자소서 PDF도 동일 요구).

## 9. 디자인 시스템

- `styles.css` "Warm Minimalism" 토큰(`--color-primary #b52701`, `--radius-*`, `--space-*`), Pretendard 글꼴.
- 공용 클래스: `.wrap .page .panel .btn .btn-primary .btn-ghost .btn-sm .badge .notice .empty .row .spacer .label .meta`.
- 신규 화면은 이 토큰·클래스를 재사용하고, 포트폴리오 전용 클래스는 `pfh-` 접두사로 분리한다.

## 10. 테스트·배포 방식

- 백엔드: `tests/*.py` 개별 실행 스크립트(통과 수 출력). 실행 기준선(이 컨테이너):
  - 23개 파일 중 22개 전부 통과. `regress.py` 33/34 — **pdf 1건 실패는 한글 글꼴 미설치 때문**(환경 문제). `fonts-nanum` 설치 후 재확인.
- 프런트: `npm run build`, `npm run check`(eslint), `npm run test:ui`(jsdom).

## 11. 기존 포트폴리오 기능과의 관계 (영향도)

기존 `Portfolio/PortfolioPage/PortfolioBlock/PortfolioImage`는 **"테마별 블록 편집 문서"**(AI가 일지에서 초안 생성 → 페이지·블록 편집)다. 지시서가 요구하는 것은 **"활동 단위 기록 + 타임라인 + 공개 프로필 + PDF"**로 성격이 다르다.

- 기존 기능·표·API·화면은 **그대로 유지**한다(삭제·축소 없음).
- 신규 시스템은 `pf_` 접두 표와 `/api/pf/*` 경로, `app/portfolio_hub/` 패키지로 완전히 분리한다 → 기존 API 계약에 영향 없음.
- 기존 일지(`JournalEntry`)는 **참조만** 한다(수정·이동 금지).

## 12. 위험 요소와 대응

| 위험 | 대응 |
|---|---|
| main.py 비대화 | 신규 기능은 별도 패키지 + `include_router` 한 줄만 추가 |
| 기존 사진 API의 content-type 신뢰 | 신규 모듈은 매직바이트(Pillow 실제 판독) 검증. 기존 API는 계약 유지를 위해 손대지 않고 보고서에 개선 권고로 기록 |
| 공개 이미지 노출 | 파일 정적 서빙 금지 유지, 공개 여부는 백엔드에서 매 요청 검사, 원본은 소유자만 |
| 공유 토큰 유출 | SHA-256 해시만 저장, 원문은 발급 시 1회만 반환, 만료·폐기 지원 |
| AI 비용 | 기존 큐/동시성 게이트 + 사용자별 일일 한도(설정값) + 사진 분석은 사용자가 누를 때만 |
