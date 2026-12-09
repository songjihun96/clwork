# 03. 포트폴리오 허브 API 명세 (기록해 · `/api/pf/*`)

- 기준 커밋: `claude/portfolio-system-integration-tu5619` 브랜치
- 아래 표는 FastAPI 라우트 정의에서 **자동으로 뽑은 목록**이다(손으로 옮기지 않았다).
- 인증: 기존 기록해 JWT(`Authorization: Bearer …`). 권한은 서버가 판단한다.
  - **학생(본인)**: `require_student`. 다른 학생 자료는 존재 여부도 알리지 않고 404.
  - **관리자**: `require_admin`. 열람·조치는 `AuditLog(pf.admin.*)` 에 남는다.
  - **로그인 불필요**: 공개 화면용. 무엇을 보여줄지는 서버가 다시 확인한다(아래 '공개 규칙').
- 오류 형식: 기존과 같은 `{"detail": "한국어 메시지"}`. 402 = 이용권 필요(AI), 429 = 하루 한도 초과.

## 엔드포인트 목록

[자소서 PDF] 글꼴: /usr/share/fonts/truetype/nanum/NanumGothic.ttf
| 메서드 | 경로 | 권한 | 설명 |
|---|---|---|---|
| GET | `/api/pf/meta` | 학생(본인) |  |
| GET | `/api/pf/dashboard` | 학생(본인) |  |
| GET | `/api/pf/activities` | 학생(본인) |  |
| POST | `/api/pf/activities` | 학생(본인) |  |
| GET | `/api/pf/activities/{activity_id}` | 학생(본인) |  |
| PUT | `/api/pf/activities/{activity_id}` | 학생(본인) |  |
| DELETE | `/api/pf/activities/{activity_id}` | 학생(본인) |  |
| POST | `/api/pf/activities/{activity_id}/duplicate` | 학생(본인) |  |
| GET | `/api/pf/activities/{activity_id}/history` | 학생(본인) |  |
| POST | `/api/pf/activities/{activity_id}/history/{history_id}/restore` | 학생(본인) |  |
| GET | `/api/pf/drafts` | 학생(본인) |  |
| PUT | `/api/pf/drafts` | 학생(본인) |  |
| DELETE | `/api/pf/drafts` | 학생(본인) |  |
| GET | `/api/pf/tags` | 학생(본인) |  |
| GET | `/api/pf/timeline` | 학생(본인) |  |
| GET | `/api/pf/journals` | 학생(본인) | 연결할 수 있는 내 일지(학교생활 일지·수업 일지). 본인 것만. |
| POST | `/api/pf/activities/{activity_id}/references` | 학생(본인) |  |
| DELETE | `/api/pf/references/{ref_id}` | 학생(본인) |  |
| POST | `/api/pf/activities/from-journal` | 학생(본인) | 일지 한 편으로 새 활동을 만든다. 일지 원문은 복사만 하고 원본은 그대로 둔다. |
| POST | `/api/pf/media` | 학생(본인) |  |
| GET | `/api/pf/media/{media_id}` | 로그인 불필요 |  |
| PUT | `/api/pf/media/{media_id}` | 학생(본인) |  |
| DELETE | `/api/pf/media/{media_id}` | 학생(본인) |  |
| POST | `/api/pf/activities/{activity_id}/media/order` | 학생(본인) |  |
| POST | `/api/pf/activities/{activity_id}/cover` | 학생(본인) |  |
| GET | `/api/pf/profile` | 학생(본인) |  |
| PUT | `/api/pf/profile` | 학생(본인) |  |
| GET | `/api/pf/share-links` | 학생(본인) |  |
| POST | `/api/pf/share-links` | 학생(본인) |  |
| DELETE | `/api/pf/share-links/{link_id}` | 학생(본인) |  |
| GET | `/api/pf/qr` | 학생(본인) | 우리 사이트 주소만 QR 로 만든다(아무 주소나 찍어 주는 도구가 되지 않게). |
| GET | `/api/pf/public/{public_id}` | 로그인 불필요 |  |
| GET | `/api/pf/shared/{token}` | 로그인 불필요 |  |
| GET | `/api/pf/public/{public_id}/activities/{activity_id}` | 로그인 불필요 |  |
| POST | `/api/pf/report` | 로그인 불필요 | 공개 페이지 신고. 로그인 없이 가능하며, 같은 IP 는 하루 10건까지. |
| GET | `/api/pf/sitemap.xml` | 로그인 불필요 | 공개 + 검색 허용 페이지만 싣는다. 링크 전용·비공개는 절대 싣지 않는다. |
| POST | `/api/pf/export/pdf` | 학생(본인) |  |
| GET | `/api/pf/exports` | 학생(본인) |  |
| POST | `/api/pf/ai/text` | 학생(본인) |  |
| POST | `/api/pf/ai/guide` | 학생(본인) |  |
| POST | `/api/pf/ai/photo/{media_id}` | 학생(본인) |  |
| POST | `/api/pf/ai/organize` | 학생(본인) |  |
| POST | `/api/pf/ai/review/{activity_id}` | 학생(본인) |  |
| GET | `/api/pf/review/{activity_id}` | 학생(본인) | AI 없이 즉시 하는 점검(무료). 공개 전 개인정보 위험을 먼저 보여준다. |
| GET | `/api/pf/ai/history` | 학생(본인) |  |
| GET | `/api/pf/ai/history/{history_id}` | 학생(본인) |  |
| POST | `/api/pf/ai/history/{history_id}/discard` | 학생(본인) |  |
| POST | `/api/pf/ai/history/{history_id}/apply` | 학생(본인) | 학생 승인 반영. payload 로 학생이 고쳐 쓴 최종 값을 받을 수 있다. |
| GET | `/api/pf/admin/stats` | 관리자 |  |
| GET | `/api/pf/admin/activities` | 관리자 |  |
| GET | `/api/pf/admin/activities/{activity_id}` | 관리자 | 조치 판단용 열람. 비공개 활동은 본문을 내려주지 않고, 열람 자체를 기록한다. |
| GET | `/api/pf/admin/media/{media_id}` | 관리자 | 신고된 사진 확인용(썸네일만). 열람을 기록한다. |
| POST | `/api/pf/admin/activities/{activity_id}/restrict` | 관리자 |  |
| POST | `/api/pf/admin/media/{media_id}/hide` | 관리자 |  |
| POST | `/api/pf/admin/profiles/{owner_id}/restrict` | 관리자 |  |
| GET | `/api/pf/admin/reports` | 관리자 |  |
| POST | `/api/pf/admin/reports/{report_id}` | 관리자 |  |
| GET | `/api/pf/admin/settings` | 관리자 |  |
| PUT | `/api/pf/admin/settings` | 관리자 |  |
| GET | `/api/pf/admin/logs` | 관리자 |  |

총 60개 — 학생(본인) 42, 로그인 불필요 6, 관리자 12

## 공개 규칙(서버에서 강제)

| 요청 | 보이는 것 |
|---|---|
| `GET /public/{public_id}` | 프로필 `page_visibility=public` 이고 관리자 제한이 없을 때만. 활동은 `visibility=public` + 관리자 제한 없음만. 사진·파일은 `is_public` + 관리자 숨김 없음만. 검색 허용이 아니면 `X-Robots-Tag: noindex` |
| `GET /shared/{token}` | 토큰은 SHA-256 해시로만 저장되어 있고, 해제·만료되지 않은 링크만 통과. 전체 공유는 `public`+`link` 활동, 활동 공유는 그 활동 하나(비공개로 바꾸면 즉시 차단). 항상 noindex, 열람 수 증가 |
| `GET /media/{id}` | 소유자는 모두. 그 외에는 `p=공개ID`(공개 페이지 조건 충족) 또는 `t=공유토큰`(링크 조건 충족)일 때 web/thumbnail 만. `original` 변형은 소유자 전용. 첨부 파일은 `is_public` 일 때만 |
| `GET /sitemap.xml` (nginx `/pf-sitemap.xml`) | 전체 공개 + 검색 허용 프로필만 |

## 주요 요청 본문

- `POST/PUT /activities`: `title`(필수, 150자), `category`, `start_date`/`end_date`(YYYY-MM-DD, 끝≥시작), `summary`, `description`, `process`, `role`, `skills[]`, `outcome`, `achievements`, `tags[]`, `links[{label,url}]`(http/https만), `visibility`(private|link|public), `status`(draft|published), `school_year`/`semester`/`grade`(비우면 시작일로 자동), `is_featured`.
- `POST /media` (multipart): `file`, `activity_id`, `purpose`(activity|avatar), `caption`, `alt_text`. 사진 JPEG/PNG/WEBP, 파일 PDF/PPTX/DOCX/XLSX/ZIP. 크기·개수·용량 한도는 관리자 설정.
- `PUT /drafts?activity_id=` : 작성 중 폼 전체(JSON). 실제 활동은 바꾸지 않는다.
- `POST /share-links`: `scope`(profile|activity), `activity_id`, `expires_in_days`(1~365, 비우면 무기한), `label`. 응답의 `token`/`url` 은 **이때 한 번만** 내려간다.
- `POST /export/pdf`: `activity_ids[]`, `categories[]`, `date_from`, `date_to`, `published_only`, `order`(start_asc|start_desc|selected), `include_profile|details|photos|gallery|school|contact`, `page_numbers`, `show_date`, `photos_per_activity`, `orientation`(portrait|landscape), `cover_media_id`, `title`, `closing`, `inline`. 응답은 PDF, 헤더 `X-Page-Count`.
- AI: `POST /ai/text {activity_id, field, action, text}` — action: polish|spell|concise|expand|readability|summary. 모든 AI 는 작업 id 를 돌려주고(`GET /api/ai/jobs/{id}` 로 대기), 결과는 `pf_ai_history` 에 **제안**으로만 저장된다. `POST /ai/history/{id}/apply` 를 불러야 반영되며, 반영 전 내용은 변경 이력에 남는다.
