# SERVICE_COMPATIBILITY — UDJ · 기록해 · 준비해 호환성 분석

- 조사일: 2026-11-30
- 대상 코드: `clwork/hs-portal` (backend · frontend · diary-backend · frontend-journal · readyhae-backend · frontend-readyhae · 앱 2개)
- 운영 확인: 서버 A 의 systemd·nginx·포트·로그 건수 (SERVER_ANALYSIS.md)
- 표기: **[확인]** 직접 봄 · **[메모]** 예전 작업 기록 · **[확인 필요]** 아직 모름 · **[의견]** 판단

---

## 1. 한눈에 비교 [확인]

| 항목 | UDJ (우리동네 직업계고) | 기록해 | 준비해 |
|---|---|---|---|
| 도메인 | udjschool.ggm.kr (udtschool 겸용) | diary.ggm.kr | readyhae.ggm.kr |
| 서버 경로 | `/root/hs-portal/backend` + `frontend/dist` | `/root/hs-portal/diary-backend` + `frontend-journal/dist` | `/root/hs-portal/readyhae-backend` + `frontend-readyhae/dist` |
| systemd / 포트 | `udt-backend` 127.0.0.1:8000, worker 3 (+ `udt-audio` 8010) | `diary-backend` 8100, worker 2 (+ 체험 알림 타이머) | `readyhae-backend` 8400, worker 2, timeout 600 |
| 실행 계정 | root | root | root |
| 백엔드 | FastAPI 0.115.6, SQLAlchemy 2.0.36, gunicorn 23 | 같음 + redis, reportlab, python-docx | 같음 + openpyxl, cryptography |
| 프론트 | React 18 + Vite 6, 페이지 48개 | 페이지 33개 | 페이지 17개 |
| 모바일 앱 | 없음 | Flutter `diary-app` (iOS 출시) | Flutter `readyhae-app` (iOS 출시) |
| DB | PostgreSQL `udt` 78 MB | PostgreSQL `diary` 16 MB | PostgreSQL `readyhae` 11 MB |
| 마이그레이션 | alembic 없음. `_ensure_columns`(main.py:131-302)가 칸 추가 | alembic 없음. `_ensure_columns` + 제약조건 수정 | alembic 없음. `ADDED_COLUMNS` 목록 + `pg_advisory_lock` |
| 백엔드 규모 | .py 77개 / 약 41,000줄, **main.py 6,670줄** | .py 50개 / 약 21,000줄, **main.py 7,365줄** | .py 25개 / **약 7,000줄**, main.py 134줄(라우터를 파일별로 나눔) |
| 시험 | 42개 파일, 검사 약 2,000개 | 51개 파일, 검사 약 1,460개 (개인정보 유출 `priv`, AI 장애 `llm` 시험 포함) | 10개 파일, 검사 약 300개 |
| 헬스체크 | `/api/health`, `/api/meta` | `/api/health` (UDJ 연결·결제 상태 포함) | `/api/health` |
| 로깅 | `print` 425회, `logging` 17회. 설정 없음 → journald | `print` 90회, `logging` 5회 | `print` 1회, `logging` 3회 |
| 전역 예외 처리기 | 없음 | 없음 | 없음 |
| 최근 7일 Traceback (운영) | 0 | 2 | **6** |
| 운영실 감시 | units · probe · nginx 로그 · 오류 · 통계 | 같음 | 같음 |
| 운영실 연동 파일 | `ops_bridge.py`, `public_contact.py`(이벤트 알림) | 같음 | `ops_bridge.py` 만 (이벤트 알림 없음, 메일로만) |
| git | 미커밋 29개 파일 (프론트 31개 별도) | 미커밋 13개 (프론트 10개) | 미커밋 6개 (프론트 7개) |

- 테스트는 pytest 가 아니라 파일마다 `chk(이름, 조건)` 개수를 세는 독립 스크립트다. 그래서 CI 에 붙이려면 "파일별 실행 → 실패 수 0 확인" 감싸개가 필요하다.
- 운영 서버에는 `readyhae-backend/tests` 폴더가 없다(배포 zip 이 tests 를 뺌) [확인] → **시험은 서버가 아니라 별도 환경에서** 돌려야 한다.

---

## 2. 개인정보와 데이터 위험도 [확인 + 의견]

| 서비스 | 주요 개인정보 | 민감도 [의견] |
|---|---|---|
| **UDJ** | 모든 계정의 원본(`users`: 이메일, 이름, 휴대폰, 생년월일, 보호자 이메일·동의), 휴대폰 인증, 결제 신청의 보호자 연락처, **상담 통화 기록**(cs_*), 예전 일지·자소서 표 | **높음** — 계정 원본 + 미성년자·보호자 정보 + 통화 기록 |
| **기록해** | 학생이 쓴 **수업·학교생활 일지, 자소서, 면접 질문, 하루 일기, 포트폴리오**, 교사의 **세특·행특 AI 초안**, 교사 관찰 기록, 보호자 동의, 결제 | **가장 높음** — 미성년자의 글 원문과 생기부 문장 |
| **준비해** | 회원 이메일·휴대폰(**Fernet 암호화** 저장), 영상 요약·소감, 질문·게시판 글, 이용권 신청 연락처(암호화) | **중간** — 이용자가 예비 신입생(중3, 미성년자)이지만 생기부급 자료가 없고 연락처가 암호화돼 있음 |

### 2.1 이미 쓰는 AI 연동 [확인]

| 서비스 | 방식 | 모델(기본값) | 동의·가림 |
|---|---|---|---|
| UDJ | 진로 챗봇 `career_chat.py`, 공식 `anthropic` SDK 1.6.0 | `claude-opus-5` | **로그인·동의 없이 열려 있음**(IP 시간당 20회 제한). 개인정보처리방침의 위탁·국외 이전 항목에 이 챗봇이 빠져 있는 것으로 보인다(해당 두 줄만 확인) |
| 기록해 | `llm.py` 가 AI 호출을 한 곳에 모음, `requests` 로 직접 호출, 큐 + 일꾼, 회로 차단기 | `claude-sonnet-4-6`, 빠른 모델 `claude-haiku-4-5-20251001` | `ai_consents` 동의가 있어야만 호출. `privacy.py` 가 이름·학교·전화를 자리표로 바꿨다가 되돌림 |
| 준비해 | **없음** | — | — |

**시사점 [의견]**
- 기록해 `llm.py` 와 `privacy.py` 는 Guardian 의 **Claude 호출부와 개인정보 가림 로직의 출발점**으로 쓸 수 있다(복사해서 고쳐 쓰고, 서비스 코드는 건드리지 않음).
- 두 서비스의 기본 모델이 이전 세대다. 이번 단계에서 바꾸지는 않는다. 참고로 현재 기본 권장 모델은 `claude-opus-5-5` 다.

---

## 3. 서비스 사이 의존 관계 [확인]

```
                ┌──────────── UDJ (계정 원본, 8000) ────────────┐
   partner API  │ /api/partner/*  (X-Partner-Secret)            │
   (12초 제한)  ▼                                               ▼
           기록해 (8100) ──── /api/internal/chief (3초, 60초 캐시) ───► 준비해 (8400)
                                                                  ▲
           UDJ partner._readyhae_teacher_school ─────────────────┘ (실패하면 403)
           우리업무 ──── /api/internal/issue/* (학교 계정 발급) ───┘
```

| 멈춘 서비스 | 영향 범위 |
|---|---|
| **UDJ** | **세 서비스 모두**: 로그인·가입·비밀번호 변경·탈퇴·재학생 인증이 503. 이미 로그인한 사람은 자체 JWT 로 계속 씀 |
| 기록해 | 기록해 이용자만 (다른 서비스는 기록해를 부르지 않음). 단, 유료 결제 서비스 |
| **준비해** | 준비해 이용자 + 일부 기능: 기록해의 준비해 권한 판정(마지막 값 유지로 버팀), UDJ 의 준비해 교사 재학생 인증(403), 우리업무의 학교 계정 발급 |

→ 실수로 잘못 배포했을 때 **피해가 가장 작은 곳은 준비해, 가장 큰 곳은 UDJ** 다.

---

## 4. 배포·롤백 방식 [확인]

| 항목 | UDJ | 기록해 | 준비해 |
|---|---|---|---|
| zip 만들기 | `build_deploy_zip.py --target portal`(백엔드만) / `full` | `--target diary` | `--target readyhae` (app·dist·requirements·service·nginx, **dev·tests 제외**) |
| 위험 파일 검사 | zip 을 다시 열어 `.env`·`secret`·`.pem` 이 들어 있는지 확인, 있으면 실패 (공통) | | |
| GUI 배포툴 `udj_deploy.pyw` | 지원 (tar 백업 → .env 보관 → unzip → pip → restart → 응답 확인) | 지원 | **지원 안 함** ("readyhae" 0건) → 수동 |
| 롤백 | `tar -xzf /root/deploy-backups/before-*.tar.gz` + restart (수동) | 같음 | 작업별 수동 백업 폴더(`/root/deploy-backups/readyhae-*`) [메모] |
| DB 롤백 | 절차 문서 없음. 칸 추가 방식이라 코드만 되돌려도 대개 호환됨 [의견·확인 필요] | 같음 | 같음 (배포 때 DB 덤프를 남긴 사례 있음 [메모]) |
| 프론트 | dist 를 풀기만 하면 반영(재시작 불필요). 운영 dist/assets 에 옛 빌드 파일이 쌓여 있음 [메모] | 같음 | 같음 |
| 앱 영향 | 없음 | API 를 바꾸면 Flutter 앱 호환을 지켜야 함 | 같음 |

- 서버 배포 폴더는 git 저장소가 아니다. 로컬 git 에도 **운영 배포분 일부가 미커밋**이다 → "운영에 실제로 있는 코드 = git 기준점"이 성립하지 않는다. Guardian 이 수정안을 만들 **기준 코드**를 정하는 것이 첫 과제다.

---

## 5. Monitoring Agent 설치 가능성 (서비스별) [확인 + 의견]

| 방식 | 설명 | UDJ | 기록해 | 준비해 |
|---|---|---|---|---|
| (A) 운영실 `ops-agent` 확장 | 이미 60초마다 units·probe·nginx·Traceback 을 모음. 수집 항목만 늘림 | 가능 | 가능 | 가능 (이미 감시 중) |
| (B) 서비스 안 미들웨어 | 앱 안에서 예외를 잡아 구조화 로그·요청 ID 를 남김 | 가능 (main.py 가 커서 신중히) | 가능 | **가장 쉬움** (main.py 134줄) |
| (C) 서비스별 새 에이전트 프로세스 | 서비스마다 별도 수집 데몬 | 불필요 — (A)와 겹침 | 불필요 | 불필요 |

**권장 [의견]**: 새 에이전트를 깔지 않는다. **(A) 운영실 수집기 + (B) 시범 서비스 1곳에만 가벼운 오류 미들웨어** 로 간다.
- 서버 A 의 프로세스·포트·메모리가 늘지 않는다.
- UDJ 의 `monitor.py`(journalctl 오류 묶기, `MONITOR_TOKEN`)는 운영실 수집기와 기능이 겹친다. Guardian 의 입력으로는 운영실 `errors` 표를 쓰는 편이 하나로 정리된다.

---

## 6. 서비스별 호환성 판정 [의견]

| 기준 | UDJ | 기록해 | 준비해 |
|---|---|---|---|
| 기술적 호환성 | ○ SDK 있음, 코드 큼 | ◎ AI 인프라 성숙, 코드 큼 | ◎ 작고 나뉜 구조. 로깅·예외 처리기는 새로 깔아야 함 |
| 데이터·개인정보 위험 (낮을수록 좋음) | △ 높음 | ✕ 가장 높음 | ○ 중간 |
| 운영 영향 (작을수록 좋음) | ✕ 세 서비스 모두 멈춤 | △ 유료 서비스 | ◎ 가장 작음 |
| 테스트 환경 | ○ | ○ (로컬 venv·launch 설정 일부 낡음) | ◎ dev 서버 2개 + 시드 + launch.json. 시험 수는 적음 |
| 배포·롤백 | ○ 배포툴 + tar 백업 | ○ 같음 | △ 수동 → Guardian 용 표준 배포 절차를 **여기서 처음 만들게 됨** |
| 확장성 | 마지막 순서 | 2단계 | ◎ 파일 구조(ops_bridge, health, udj.py)가 같아 옮기기 쉬움 |

결론은 PILOT_SERVICE_RECOMMENDATION.md 에 정리한다.

---

## 7. 이번 조사에서 새로 발견한 운영 사항 [확인]

| # | 내용 | 영향 | 처리 |
|---|---|---|---|
| F1 | **`readyhae-retention.timer`(준비해 개인정보 파기, 매일 04:20 `app.retention --apply`)가 운영 서버에 설치돼 있지 않다.** 타이머 파일은 저장소 `hs-portal/deploy/` 에 있고 2026-11-27 커밋 `6be4331` 에도 들어 있다. 하지만 서버 `systemctl list-unit-files` 의 readyhae 항목은 `readyhae-backend.service` 하나뿐이다. 앱 코드 안에서 파기를 부르는 곳도 없고, root crontab 에는 DB 백업만 있다. `준비해_배포_안내.md` 에도 이 타이머를 설치하는 단계가 없다 | 보관 기간이 지난 개인정보가 파기되지 않고 있을 수 있다(개인정보처리방침 이행 문제) | 이번 단계에서는 고치지 않음 → **대표 확인 후 별도 작업** |
| F2 | 준비해는 `/api/event/task`(운영실 즉시 알림)를 쓰지 않는다. 문의는 메일로만 알린다 | 운영실 '할 일'에는 수집기 10분 주기로만 뜬다 | 기록만 |
| F3 | 준비해는 GUI 배포툴을 지원하지 않고, `준비해_배포_안내.md` 의 업데이트 절차에 백업 단계가 없다 | 롤백 근거가 작업자 습관에 달림 | Guardian 배포 절차에서 해결 |
| F4 | UDJ 진로 챗봇이 비로그인·무동의로 Anthropic 에 보내지는데, 방침의 위탁·국외 이전 항목에 없는 것으로 보인다 | 개인정보처리방침 정합성 | 방침 전체를 다시 읽어 확인 필요 [확인 필요] |
| F5 | 운영 nginx 로그·journald 에 개인정보가 얼마나 찍히는지 (이번엔 건수만 봄) | Guardian 이 로그를 AI 로 보낼 때 위험 | 테스트 환경에서 표본 검사 [확인 필요] |
