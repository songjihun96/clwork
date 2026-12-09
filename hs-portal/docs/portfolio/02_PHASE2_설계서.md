# PHASE 2 — 포트폴리오 시스템 설계 (기록해)

## 1. 모듈 구성 (8개 핵심 모듈 → 파일)

| 모듈 | 백엔드 (`diary-backend/app/portfolio_hub/`) | 프런트 (`frontend-journal/src/`) |
|---|---|---|
| 1 포트폴리오 관리 | `models.py`, `service.py`, `api_activities.py` | `pages/pf/PfDashboard.jsx`, `PfActivityEdit.jsx`, `PfActivityView.jsx` |
| 2 이미지·파일 | `storage.py`, `api_media.py` | `pages/pf/MediaUploader.jsx`, `Gallery.jsx` |
| 3 타임라인 | `service.timeline()` (`api_activities.py`) | `pages/pf/PfTimeline.jsx` |
| 4 공개 페이지 | `api_public.py` | `pages/pf/PfProfileSettings.jsx`, `PfPublicPage.jsx` |
| 5 PDF | `pdf.py`, `api_export.py` | `pages/pf/PfExport.jsx` |
| 6 AI 보조 | `ai.py`, `api_ai.py` (기존 `ai_jobs`/`llm`/`privacy` 재사용) | `pages/pf/AiAssistant.jsx` |
| 7 기존 데이터 연동 | `api_activities.py` (참조 연결/가져오기) | `PfActivityEdit.jsx` 기록 연결 |
| 8 관리자·통계 | `api_admin.py` | `components/PortfolioAdmin.jsx` (Admin 탭) |

`main.py` 변경은 라우터 등록 + AI 작업 등록 몇 줄뿐이다.

## 2. DB (신규 표만, 기존 표 무변경)

| 지시서 명칭 | 표 | 주요 칼럼 |
|---|---|---|
| Portfolio(활동 항목) | `pf_activities` | owner_id, title, summary, description, category, start_date, end_date, process, role, skills(JSON), outcome, achievements, visibility(private/link/public), status(draft/published), cover_media_id, school_year, semester, grade, is_featured, ai_used, admin_hidden, hidden_reason, created_at, updated_at |
| PortfolioImage / PortfolioFile | `pf_media` | owner_id, activity_id, kind(image/file), original_name, mime, size_bytes, storage_key(원본, 비공개), web_key(WebP), thumb_key(WebP), width, height, caption, alt_text, sort_order, admin_hidden, checksum |
| PortfolioTag | `pf_tags` | activity_id, owner_id, tag (activity+tag 유일) |
| PortfolioReference | `pf_references` | activity_id, owner_id, ref_type(journal), ref_id (원본 참조만) |
| PortfolioShare | `pf_share_links` | owner_id, scope(profile/activity), activity_id, token_hash(sha256, 유일), token_hint, expires_at, revoked_at, view_count, last_viewed_at |
| (개인 페이지) | `pf_profiles` | owner_id(유일), public_id(유일, 무작위), display_name, headline, bio, skills(JSON), links(JSON), contact_email, contact_phone, show_contact/show_school/show_timeline/show_gallery, page_visibility(private/link/public), allow_indexing, avatar_media_id, featured_ids(JSON) |
| PortfolioDraft | `pf_drafts` | owner_id, activity_id(null=새 글), data(JSON) — 자동저장 |
| PortfolioHistory | `pf_history` | activity_id, owner_id, reason(update/ai_apply/restore), snapshot(JSON) |
| PortfolioExport | `pf_exports` | owner_id, options(JSON), page_count, size_bytes, status |
| PortfolioAIHistory | `pf_ai_history` | owner_id, activity_id, kind, field, original, output(JSON), status(pending/applied/discarded), job_id |
| (신고) | `pf_reports` | target_type, target_id, reason, reporter_hash, status, handled_by, handled_at |
| PortfolioTimeline | (별도 표 없음) | `pf_activities` 날짜 칼럼에서 계산 — 이중 저장을 피한다 |

카테고리(기록해): 학교생활·수업 활동·프로젝트·탐구 활동·연구 활동·동아리 활동·진로 활동·자격증 및 수상·기타 활동. 관리자가 표시 이름·사용 여부를 `settings` 표(`pf.categories`)에서 조정.

## 3. 권한 규칙 (백엔드 최종 검증)

| 동작 | 허용 |
|---|---|
| 활동·사진·파일 CRUD | 소유 학생 본인만 (`owner_id == user.id`, 아니면 404) |
| 공개 페이지 조회 | `profile.page_visibility == public` → 누구나. 활동은 `visibility == public && !admin_hidden`만 |
| 링크 공유 조회 | 유효 토큰(해시 일치·미만료·미폐기). profile 범위는 `public`+`link` 활동, activity 범위는 그 활동만 |
| 이미지 조회 | 소유자 → 모든 변형. 그 외 → 위 공개/공유 조건을 만족하는 활동의 이미지 web/thumb만. **원본은 소유자만** |
| 첨부파일 조회 | 소유자, 또는 공개/공유 조건 + 파일 개별 공개 허용 |
| PDF 생성 | 소유자만(비공개 자료 포함 가능). 공유 링크로는 생성 불가 |
| AI | 소유자 + 기존 AI 동의 + 이용권 + 일일 한도 |
| 관리자 | `admin`만. 개인정보는 이름 마스킹·연락처 미노출 |
| 교사·학교 | 신규 포트폴리오 API 접근 없음(학생 전용). 학생은 관리자 API 접근 불가(403) |

## 4. API (`/api/pf/*`)

```
GET    /api/pf/meta                         카테고리·학년·학기 선택지, 업로드 제한
GET    /api/pf/dashboard                    통계·최근 활동
GET    /api/pf/activities                   검색 q, category, visibility, status, tag, year, sort, order, page, size
POST   /api/pf/activities                   생성 (제목만 필수)
GET    /api/pf/activities/{id}              상세(사진·파일·태그·연결 기록)
PUT    /api/pf/activities/{id}              수정 (이력 스냅샷 저장)
DELETE /api/pf/activities/{id}              삭제 (파일·참조·공유·초안 정리)
POST   /api/pf/activities/{id}/duplicate    복제 (사진 파일까지 복사)
GET    /api/pf/activities/{id}/history      이력
POST   /api/pf/activities/{id}/history/{hid}/restore
GET/PUT/DELETE /api/pf/drafts?activity_id=  임시·자동저장
GET    /api/pf/timeline                     group=year|month|school_year|semester, sort=start|end|created
GET    /api/pf/tags                         내 태그 목록
GET    /api/pf/journals                     연결 가능한 내 일지
POST   /api/pf/activities/{id}/references   일지 연결 (원본 무변경)
DELETE /api/pf/references/{rid}
POST   /api/pf/activities/from-journal      일지로 새 활동 만들기(참조 자동 연결)

POST   /api/pf/media                        업로드 (multipart: activity_id, file, caption, alt_text)
GET    /api/pf/media/{id}?variant=&t=       파일 스트리밍(권한 검사)
PUT    /api/pf/media/{id}                   설명·대체텍스트·공개
DELETE /api/pf/media/{id}
POST   /api/pf/activities/{id}/media/order  순서 변경 [ids]
POST   /api/pf/activities/{id}/cover        대표 이미지 지정

GET/PUT /api/pf/profile                     내 공개 페이지 설정
GET    /api/pf/share-links  POST /api/pf/share-links  DELETE /api/pf/share-links/{id}
GET    /api/pf/qr?url=                      QR PNG
GET    /api/pf/public/{public_id}           공개 페이지 (무인증)
GET    /api/pf/public/{public_id}/activities/{aid}
GET    /api/pf/shared/{token}               링크 공유 페이지 (무인증, noindex)
POST   /api/pf/report                       신고
GET    /api/pf/sitemap.xml                  공개+색인 허용 페이지만

POST   /api/pf/export/pdf                   PDF 생성(옵션) → application/pdf
GET    /api/pf/exports                      생성 이력

POST   /api/pf/ai/text                      문장 정리(polish/spell/concise/expand/readability/summary)
POST   /api/pf/ai/guide                     작성 구조 추천 + 보완 질문
POST   /api/pf/ai/photo/{media_id}          사진 설명 초안
POST   /api/pf/ai/organize                  여러 활동 정리(요약·카테고리·역량·대표 활동·소개 초안)
POST   /api/pf/ai/review/{id}               포트폴리오 검토(+규칙 기반 개인정보 검사)
GET    /api/pf/ai/history                   AI 결과 목록
POST   /api/pf/ai/history/{id}/apply        사용자 승인 후 반영(이력 스냅샷)
POST   /api/pf/ai/history/{id}/discard

GET    /api/pf/admin/activities | stats | reports | settings ...
```

응답 형식은 기존 관례(JSON 객체, 오류는 `{"detail": "..."}`)를 그대로 따른다.

## 5. 파일 저장 설계

- 경로 `MEDIA_ROOT/pf/{owner_id}/{uuid}_{orig|web|thumb}.{ext}` — 정적 공개 없음.
- 이미지: Pillow로 **실제 형식 판독**(JPEG/PNG/WEBP만), 픽셀 수 상한(디컴프레션 폭탄 방지), 재인코딩으로 **EXIF·GPS 제거**. 원본(정리본, JPEG/PNG) + 웹용 WebP(최대 1600px) + 썸네일 WebP(480px).
- 파일: 확장자 화이트리스트(PDF·PPTX·DOCX·XLSX·ZIP) + 매직바이트 검사. OOXML은 `[Content_Types].xml` 존재·매크로(`vbaProject.bin`) 거부. ZIP은 실행형 확장자·경로 탈출·압축 폭탄 비율 검사. 실행 파일 차단.
- 한도(설정 가능): 이미지 15MB, 파일 20MB, 활동당 30장, 사용자 총 500MB.

## 6. PDF 설계

reportlab Platypus로 **전용 레이아웃**(캡처 아님). A4 세로 기본, 가로 옵션. 나눔고딕 탐색(`resume_export.find_font` 재사용, TTC 폴백). 구성: 표지 → 프로필·자기소개 → 주요 역량 → 활동 목록(표) → 활동 상세(KeepTogether로 사진·캡션 묶음, 이미지 비율 유지 축소) → 사진 모음 → 주요 성과 → 마무리. 옵션: 전체/선택/기간/카테고리/사진 포함/상세 포함/표지 이미지/쪽 번호/생성일. 파일명 `portfolio_{이름}_{연도}.pdf`.

## 7. AI 설계

- 재사용: `ai_jobs.enqueue` → 처리 함수 → `pf_ai_history`에 `pending`으로 저장 → 화면이 미리보기 → **사용자가 승인한 필드만** 반영(반영 전 스냅샷 → 원본 보존).
- 금지 규칙(프롬프트 + 후처리): 입력에 없는 활동·수치·수상·성과 생성 금지, 사진만으로 역할 단정 금지, 생기부(세특·행특) 문구 생성 금지.
- 개인정보: 기존 `privacy` 가명처리, 검토 기능은 AI 호출 없이도 규칙 기반(전화·이메일·주민번호·주소 패턴)으로 먼저 검사.
- 비용: 사용자별 일일 호출 한도(`pf.ai_daily_limit`, 기본 30), 사진 분석 일일 한도(`pf.ai_photo_daily_limit`, 기본 10), 같은 요청 중복 방지(dedup_key).

## 8. 서비스별 요구사항 확정

- **기록해**: 카테고리 9종, 학년(1~3)·학년도(3월 시작)·학기(1: 3~8월, 2: 9~2월) 자동 계산(수정 가능), 타임라인 학년/학기 보기, 일지 참조 연동, 교사·학교 권한 분리, 졸업 후에도 계정이 살아 있는 한 본인 조회·PDF 내보내기 가능(데이터는 학생 소유).
- **출근해**: 이 저장소에 없음 → 미구현. 모듈은 `service_profile`(카테고리·기간 구분 규칙)만 바꾸면 이식 가능하도록 상수 분리.
