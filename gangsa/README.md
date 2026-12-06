# 강사잇다 — 현직 교사가 검증한 강사님들

중학교·직업계고 선생님이 특강·캠프 강사를 찾고, 강사는 학교 강의를 얻는 반응형 웹.
기준 자료: `카카오톡 받은 파일/강사잇다 개발 요구사항 명세서.docx`(2026-11-29), 프로토타입 `강사잇다 — 현직 교사가 검증한 강사님들(2026.11.28).html`.
화면·문구는 프로토타입을 따르고, 데이터·권한은 모두 서버에서 처리한다(프로토타입의 브라우저 저장 코드는 쓰지 않음).

## 구성

| 부분 | 기술 | 개발 실행 |
|---|---|---|
| backend | FastAPI · SQLAlchemy · PostgreSQL(운영) / SQLite(개발) · bcrypt · JWT 쿠키 · pyotp | `cd backend && .venv\Scripts\python -m uvicorn app.main:app --reload --port 8400` |
| frontend | React 18 · Vite · react-router (프로토타입 CSS 그대로) | `cd frontend && npm run dev` → http://localhost:5300 |
| 운영 | LMS 서버(49.50.141.64)를 같이 씀: `/srv/gangsa`, API 127.0.0.1:8400, DB `gangsa`, nginx 사이트 `gangsa` | `deploy/setup-server.sh` |

개발 예시 데이터: `python -m app.manage seed` (모든 비밀번호 `demo1234`, 관리자 `admin@example.com` + OTP 키 `DEMOADMINOTPKEY2`).
시험: `cd backend && .venv\Scripts\python -m pytest -q` — 명세서 10장 검수 시나리오 8개 + 로그인 잠금 + 가입 흐름.

## 1차 범위(명세서 2장)에서 만든 것

- 가입·로그인·비밀번호 찾기·이메일 확인 링크(확인 전 로그인 불가), 로그인 5회 실패 10분 잠금, 횟수 제한
- 교사 인증: 교육청 메일 6자리 코드(10분, 5회 틀리면 재발급) / 서류(관리자 심사, 승인 후 보관 기간 뒤 자동 삭제)
- 학교급(mid/voc) 구분: 모든 목록·검색·추천·통계에 학교급 조건, 학교급은 관리자만 변경
- 강사 프로필(학교급 탭마다 분야 5개 + 기타 직접 입력, 사진 800px), 무료·프로 제한(프로가 끝나면 숨기기만)
- 강사 찾기(인증강사 먼저 → 평점순), 프로필 상세(조회수 기록), 베스트 TOP5, 연락처 공개 규칙(4-4)
- 공고·지원(무료 월 1회 텍스트, 프로 무제한 + 파일)·선정(연락처 공개 동의 기록)·자동 마감·다시 모집 7일 연장
- 캠프·프로그램 의뢰(접수→검토중→확정→완료, 같은 학교급 인증강사 먼저 추천), 정산(수수료 20%·최소 3만 원, CSV)
- 강의 후기(10점, 강의일 지난 선정 건만, 후기에 분야 저장), 관리자 숨김
- 인증강사 심사 전 과정(영상 확인→추천 20명→후보→대표 승인/보류, 학교당 3명, 최고·최저 10% 제외, 추천자 성향, 7일 재도전 팝업·메일)
- 프로 일정 캘린더·일정 신청(연락처 공유 동의), 교육계획서·현장 영상(유튜브 링크)
- 특성화고신문 기사 신청(직업계고만, 강의일 이후) + 보도자료 초안(템플릿) → 편집부·섭외 선생님
- 관리자: 대시보드·통합 검색·심사·인증강사 모음·9점 이상·교사 인증·강사 관리(프로 기간 부여·정지)·공고·의뢰·정산·기사·건의·공지·후기·설정·관리자 초대(OTP)·감사 로그
- 이메일 알림(8-1 1차 목록) + 수신 거부 링크, 매일 작업(타이머 07:00): DB 백업 30일·공고 마감·프로 만료 안내·보류 7일째·후기 요청·관리자 요약·월요일 주간 공고 모음
- 탈퇴(개인정보 삭제, 후기는 '탈퇴한 회원'), 이용약관·개인정보처리방침 초안(운영자 정보는 관리자 설정에서 채움)

## 2차로 미룬 것(명세서 2장·11장 권고 그대로)

카드 결제·자동 갱신(PG) — 지금은 관리자가 프로 기간을 넣음 / 에타·1:1 대화 / 연 1회 교사 재인증(문구도 뺌) / 카카오·네이버 로그인 / 보도자료 AI.

## 11장 '개발 전에 정할 것'에 대해 이 구현이 고른 값

검색 순서 = 인증강사 먼저, 그 안과 나머지는 평점순 · 무료 강사 기사 신청 월 1건(설정값) · 보도자료 1차는 템플릿 ·
캠프 '인증강사 우선 섭외' 문구는 설정에서 끌 수 있음 · 생년월일은 앞 6자리(YYMMDD)만 받음(2026-12-06 대표 결정, 나이 칸은 계속 없음) — 강사 본인 내 프로필(GET/PUT `/api/instructor/profile`)에서만 저장·조회하고 선생님·관리자 목록·상세·CSV·출근해 창구에는 내보내지 않음. 빈 값은 `BIRTH6_REQUIRED_FROM`(YYYY-MM-DD, 기본 비움=필수 아님) 그날부터만 막음(방침 개정·사전 공지 끝난 날로 설정). 같은 날을 `/api/boot` 의 `settings.birth6RequiredFrom`(형식이 틀리면 빈 문자열)으로 내보내 개인정보처리방침 화면이 서버의 실제 필수 시작일을 그대로 보여 줌. 운영 DB 는 새 백엔드를 올리기 전에 `backend/scripts/migrate_add_instructor_birth6.py --apply`(instructors.birth6 칸 추가, 여러 번 돌려도 안전)를 먼저 실행해야 함.
**아직 사람이 정해야 하는 것**: 도메인, 운영자(회사) 정보·개인정보 보호책임자, 약관 법률 검토.

## 운영 (2026-11-29)

| 무엇 | 어디 |
|---|---|
| 운영 사이트 | https://gangsaitda.ggm.kr — LMS 서버 `/srv/gangsa`, 127.0.0.1:8400, DB `gangsa`, 서비스 `gangsa-api` |
| 개발(시험) 사이트 | https://gangsaitda-dev.ggm.kr (2026-11-29 DNS·https 완료) — `/srv/gangsa-dev`, 8401, DB `gangsa_dev`, 예시 데이터, 메일 안 보냄, 사이트 앞 비밀번호(접속 정보: `dev-site-login.txt`, git 제외) |
| 배포 | `cd frontend && npx vite build && cd .. && python deploy/make_deploy_zip.py` → zip 을 서버 `/tmp` 에 올려 `bash deploy/setup-server.sh` (개발은 `INSTANCE=dev`) |
| 매일 07:00 | `gangsa-daily.timer` → `deploy/daily.sh`: DB 백업(30일) → 메인 서버로 사본 → 공고 마감·프로 만료·알림 메일·관리자 요약 |
| 서버 밖 사본 | 메인 서버(49.50.133.46) `/home/offsite/gangsa/{backups,storage}`. LMS 서버의 `/root/.ssh/gangsa_offsite_ed25519` 키는 rrsync 쓰기 전용(읽기·명령 불가) |
| 복구 | 메인 서버 사본을 LMS 서버로 가져와 `sudo -u postgres pg_restore -c -d gangsa 파일.dump`, 올린 파일은 `/srv/gangsa/storage` 로 |
| 운영 점검 화면 | 관리자 > 운영 점검: 접속 통계(이름·IP 없이), 서버·화면 오류(새 오류는 관리자 메일, 같은 오류 1시간에 한 번), 메일 시험 발송, 백업 상태 |
| 학교 찾기 | 가입 화면 학교명 → 나이스 학교 기본정보(`NEIS_API_KEY`, 회사 키). 마이스터고는 나이스에 '특목고(산업수요 맞춤형)'로 나온다 |

## 메일 발송 계정 (2026-11-29)

`gangsa@udjschool.ggm.kr` — 회사 메일 서버(49.50.133.46)에 만든 강사잇다 전용 계정. 비밀번호는 그 서버의
`/root/mail-server/secrets/gangsa@udjschool.ggm.kr-20261129-105559.txt`(root 만 읽기)에 있다. 배포 때 운영 `.env` 에:

```
SMTP_HOST=udjschool.ggm.kr
SMTP_PORT=587
SMTP_USER=gangsa@udjschool.ggm.kr
SMTP_PASSWORD=(위 파일의 값)
SMTP_STARTTLS=1
MAIL_FROM=gangsa@udjschool.ggm.kr
```

시험 발송: 2026-11-29 DKIM 서명(d=udjschool.ggm.kr) 붙어 내부 주소로 배달 확인. 계정당 1시간 100통·하루 300통 제한(메일 서버 Rspamd).
자체 도메인을 사면 메일 서버에 `mail-domain-add` 로 그 도메인을 더하고(DNS 에 MX·SPF·DKIM·DMARC 추가) `contact@새도메인` 으로 옮기는 것을 권한다.
