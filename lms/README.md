# LMS — 멀티테넌트 온라인 교육 플랫폼

학교·기업·기관이 한 플랫폼을 각자 독립적으로 쓰는 LMS. 동영상 강의, 실제 시청 구간 기반 진행도, 시험·과제·종합 성적,
온라인/QR 출석, 커뮤니티, 자동 알림, 통계·히트맵, AI 학습 도우미, 결제·이용권, SCORM/xAPI/LTI 연동을 담았다.

**범위 밖(만들지 않음):** 수료증·인증서 발급(PDF 수료증·QR 인증·일련번호·검증 페이지), 실시간 화상 강의·실시간 채팅·실시간 출석.
'교육 이수 기록 보고서'는 학습 통계 보고서이며 인증서처럼 꾸미지 않는다.

hs-portal(UDJ·기록해 등)과는 **별개 플랫폼**이다. 계정·DB·배포를 공유하지 않는다.

## 구성

```
lms/
  backend/      FastAPI + SQLAlchemy 2 + Alembic (SQLite 개발 / PostgreSQL 운영)
    app/core/       설정, DB·기관 격리, 인증 토큰, 권한(RBAC), 오류 형식, 미들웨어(요청 수 제한·점검 모드·응답 시간)
    app/models/     도메인 모델 7개 파일(조직·콘텐츠·학습 기록·평가·소통/알림·결제·시스템), 99개 표
    app/services/   진행도·작업 큐·FFmpeg·저장소·AI·검색·알림·결제·추천·학습 계획·백업·모니터링…
    app/api/        라우터 17개(학습자/관리자/플랫폼 API 분리), 340여 개 경로
    app/worker.py   작업 처리기 + 스케줄러(알림 발송, 자동 알림 규칙, 온라인 출석 판정, 만료, 정리, 백업, xAPI 전달)
    migrations/     0001 초기 스키마, 0002 PostgreSQL 행 수준 보안(선택), 0003~0008(댓글·계정 잇기·연회비·기관 직접 결제·사이트 꾸미기·강사 프로필)
    tests/          pytest 143개
    tools/loadtest.py
  frontend/     React 18 + Vite + react-router + recharts + hls.js (PWA)
    src/pages/learn     학습자 화면    src/pages/admin    관리자 화면(33개 메뉴)    src/pages/platform  최고관리자
  deploy/       nginx, systemd(API·워커)
```

모듈형 모놀리스다. API 서버와 워커만 나뉘어 있고, 워커(영상 변환)는 나중에 별도 서버로 떼어 낼 수 있다.

## 핵심 설계

**공용 포털** — 기관 주소가 아닌 공용 주소(BASE_DOMAIN)로 들어오면 기관을 고르는 첫 화면이 나온다. 아이디·비밀번호만으로 로그인(같은 아이디가 여러 기관이면 비밀번호가 맞은 기관 중에서 고름), 가입은 기관 이름 검색(기관이 설정에서 노출을 켠 경우만) → 그 기관 가입 화면. 고른 기관은 브라우저가 기억해 X-Tenant 로 보낸다(`/api/portal/*`).

**기관 데이터 격리** — 요청마다 Host(하위 도메인·자체 도메인) → X-Tenant 헤더 순으로 기관을 정하고, DB 세션에 기관 범위를
묶는다. 이후 모든 ORM 조회에 SQLAlchemy `with_loader_criteria` 로 `tenant_id = 현재 기관` 이 자동으로 붙고, 저장할 때 다른 기관
번호가 들어 있으면 거부한다(`app/core/db.py`). 토큰의 기관과 요청 기관이 다르면 403. PostgreSQL 에서는 행 수준 보안(RLS)을 추가로
켤 수 있다(`DB_ENFORCE_RLS=1`, migrations 0002 — **PostgreSQL 실서버 미시험**).

**권한** — 코드는 역할 이름이 아니라 권한 코드(`course.manage` 등 26개)로 판단한다. 역할은 권한 묶음 + 범위(기관 전체 /
담당 부서(하위 포함) / 담당 강의). 기본 역할: 기관 관리자·부서 관리자·강사·통계 열람·학습자. 기관이 역할을 추가·수정할 수 있다.
플랫폼 최고관리자는 기관이 없는 계정이며 `/api/platform` 으로만 전체를 본다.

**시청 진행도** — 진행도 = 실제로 재생된 구간의 합집합 / 영상 길이. 플레이어가 1초마다 재생 위치를 보고 자연스럽게 나아간
구간만 모아 8초마다(그리고 일시정지·탐색·종료·페이지 이탈·네트워크 복구 때) 보낸다. 서버는
① 순번(seq)으로 중복 요청을 무시하고 ② '세션 시작 이후 서버 시각 × 허용 배속 × 1.15 + 2초' 를 넘는 재생을 깎고(too_fast 의심
기록) ③ 허용 배속 초과·변조 요청·동시 재생을 의심 기록으로 남긴다. 재생바를 끝으로 옮기면 그 사이는 시청으로 치지 않는다.
완료 기준: 시청 구간 n% / 지정 구간 / 필수 챕터 + (선택) 통과 필수 영상 퀴즈 + (선택) 시험 합격.
**한계:** 브라우저 정보로는 사람이 화면에 집중했는지 알 수 없다. 진행도는 '영상이 재생된 구간'이다.

**작업 큐** — Redis 없이 DB `jobs` 표를 큐로 쓴다(PostgreSQL 은 `SKIP LOCKED`). 영상 변환(FFmpeg HLS 360/720/1080p·썸네일·메타데이터),
AI 자막(10분 조각 음성 인식·조각별 재시도), 자막 번역, AI 요약을 처리하고, 실패하면 1·4·9분 뒤 다시 시도, 3회 넘으면 중단.

**AI** — Anthropic 공식 Python SDK(기본 모델 `claude-opus-5-5`, 구조화 출력·서버 측 fallback)와 OpenAI REST(음성 인식 전용 포함)
어댑터. 키는 서버 환경변수에만. 외부로 보내기 전에 이메일·전화·주민번호·이름을 가린다. 호출마다 기관·기능·토큰·추정 비용을
기록하고 기관별 사용 여부·기능별 끄기·월 토큰 한도를 둔다. 실패해도 서비스는 돌고, 질문 답변은 근거 위치만이라도 보여 준다.
강의 자막·자료는 2글자 단위 BM25 로 검색해 근거로 쓰고(임베딩 API 불필요), 근거가 약하면 AI 를 부르지 않고 '자료에 없음'으로 답한다.
AI 가 만든 문제·요약·자막·채점·피드백은 모두 '초안'이며 사람이 검토해야 학습자에게 보이거나 점수가 된다.

**결제** — 금액은 서버가 정하고, paid 는 결제사 승인 API(토스페이먼츠) 응답으로만 된다. 금액이 다르면 승인 API 를 부르지 않는다.
웹훅은 결제사 조회 API 로 다시 확인. 상점 키가 없으면 개발 환경에서만 '모의 결제'가 켜지고 운영(`APP_ENV=production`)에서는 꺼진다.

**강사 연회비(셀프 가입)** — 강사가 공용 주소 `/start` 에서 자기 플랫폼(기관, 유형 `instructor`)을 직접 만든다.
무료 체험(요금제의 `trial_days`) 또는 바로 결제로 시작하고, 연회비·저장공간 추가는 **운영자 토스 계정**으로 받는다(`/api/saas/*`,
`app/services/saas.py`). 기간이 끝나면 14일 유예, 그 뒤에는 관리 API(`/api/admin/*` 변경)와 새 판매(`POST /api/orders`)만 막고
학습자 조회·학습은 그대로 둔다. 잠금은 요청마다 계산하고, 워커(`saas_billing`, 1시간)는 30·7·1일 전 안내와 한도 갱신만 한다.
운영자가 계약으로 만든 기관(`plan_id` 없음)은 절대 자동으로 잠그지 않는다. 요금표·결제 내역은 플랫폼 화면 '요금제'·'연회비 결제'.
환불은 플랫폼 '연회비 결제'의 '환불'에서 한다: 강사 이용약관(`/terms/instructor`) 규정대로 금액을 계산하고(결제 후 7일 안 전액, 그 뒤 남은 기간 금액 − 10%, `saas.refund_quote`), 토스 취소 뒤 그 결제의 기간·부가 기능을 지금 끝낸다.
연회비 무통장입금: 플랫폼 '요금제'의 '무통장입금 계좌'를 켜면 강사가 입금 신청(`provider=bank`, '입금 대기', 기한 기본 7일, 워커가 기한 지나면 취소) →
신청이 들어오면 운영자에게 메일·문자(`OPERATOR_ALERT_EMAIL/PHONE`, 비우면 `SITE_CONTACT`; SMTP·문자 연결 필요)와 플랫폼 화면 메뉴 숫자·탭 제목·새 신청 알림(1분마다 확인) →
운영자가 통장 확인 뒤 '연회비 결제'에서 '입금 확인'(주문 때 '오늘부터'였던 기간은 입금 확인일부터). 무통장 결제 환불은 결제사 호출 없이 기록만.
학습자가 강사에게 내는 강의 대금
(강사 계좌 무통장입금·강사 본인 PG)은 아래 '기관 직접 결제'.

**기관 직접 결제(판매 설정)** — 기관 관리 '판매 설정'(`/admin/sales`, `tenant_payment_configs`)에서 판매자 정보·무통장입금 계좌·
기관 본인 토스 키를 넣는다. 시크릿 키는 SECRET_KEY 에서 만든 키로 암호화해 저장(`core/crypto.py`, SECRET_KEY 를 바꾸면 다시 입력).
강사 기관(`plan_id`)은 운영자 토스 키로 대신 받지 않고, 유료 판매 전에 판매자 이름·연락처가 있어야 한다. 무통장입금 주문은
`awaiting_deposit` → 강사가 '입금 확인' → paid(이용권 지급), 기한(기본 3일)이 지나면 워커(`deposit_expire`, 30분)가 취소한다.
무통장입금 환불은 강사가 직접 계좌로 돌려준 뒤 승인한다(결제사 호출 없음).

**사이트 꾸미기** — 강사 기관은 부가 기능 `site-builder`(feature `site_builder`)를 산 동안만, 운영자 계약 기관은 늘 쓸 수 있다.
관리 '사이트 꾸미기'(`/admin/site`)에서 템플릿(런칭형·클래스형·프리미엄형·빈 페이지)을 골라 시작하고, 편집기(`/admin/site/:id/edit`, Puck 0.20.2 — 편집 화면에서만 불러옴)에서 블록 21종(칸 나누기·상자 안에 블록 중첩, 세 겹까지)을 배치하고, 블록마다 '디자인'(배경 색·그라데이션·사진·여백·너비·정렬·등장 효과·앵커)을 고쳐
임시 저장·게시한다. 사이트 테마(색 2가지·배경 4종·한글 구글 폰트·모서리·버튼·여백, 프리셋 6개)는 `tenants.settings.site_theme` 에 두고 모든 페이지에 입힌다(`src/site/theme.js`, `site.css`). 편집기 화면은 Puck 의 부품(`Puck.Components/Outline/Preview/Fields`)으로 한국어 틀을 직접 짰다(휴대폰·태블릿·PC 미리보기, 되돌리기, Ctrl+S). 블록마다 직접 고른 배경·글자색과 기기별 숨기기, 올린 이미지 보관함(`/api/admin/site/images`), 머리·바닥 설정(위쪽 버튼·투명 머리·바닥 문구·SNS, `settings.site_layout`), 게시 전 미리보기(`/site/<slug>?preview=1`)가 있다. 쉽게 꾸미기: 미리보기의 글을 두 번 눌러 그 자리에서 고치고(`blocks.jsx` 의 `E`, 편집기에서만), 왼쪽 블록을 누르면 고른 블록 뒤에 추가되며, 오른쪽 '디자인' 묶음은 접혀 있다. 새 페이지는 '도우미'(분야·이름·소개·대상·강점·색·넣을 것 → `site/wizard.js` 의 `buildPage`), 'AI'(`POST /api/admin/site/ai-draft`, 기관당 하루 10번, AI 는 글만 쓰고 후기·숫자는 지어내지 않음, 블록은 `buildFromAI`), '템플릿' 중에서 시작한다. 게시할 때마다 판이 남아(페이지마다 30개) 되돌릴 수 있다. 첫 화면(`home`)을 게시하면 로그인하지 않은 방문자는
`/` 에서 그 화면을, 다른 페이지는 `/site/<slug>` 에서 본다(`/api/site/*`, 로그인 불필요). 서버는 블록 종류·글 길이·주소(http(s)·사이트 안 경로,
영상은 유튜브·비메오만)를 다시 검사한다(`services/site.py`). 기능이 끝나면 페이지는 지우지 않고 공개 화면만 기본(로그인) 화면으로 돌아간다. 운영자 계약 기관은 키를 넣지 않으면 예전처럼 운영자 키를 쓴다.

## 로컬 실행(Windows)

필요: Python 3.10+, Node 20+, FFmpeg(영상 변환·자동 자막·데모 영상).

```bash
cd lms/backend
py -3.11 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m app.manage migrate
.venv/Scripts/python -m app.manage seed-demo        # 개발용 데모 기관·계정·FFmpeg 시험 영상(운영에서는 거부)
.venv/Scripts/python -m uvicorn app.main:app --port 8300
.venv/Scripts/python -m app.worker                   # 다른 창: 영상 변환·알림·스케줄
```

```bash
cd lms/frontend
npm install
npm run dev                                          # http://localhost:5200/?tenant=demo
```

데모 계정은 `backend/app/seed.py` 맨 위에 적혀 있다(개발 전용). 플랫폼 관리 화면은 `/platform`.
하위 도메인 확인: `http://demo.localhost:5200` 처럼 들어가도 된다(BASE_DOMAIN=localhost).

## 운영 배포(리눅스)

**네이버 클라우드 + udlms.ggm.kr 단계별 안내: [deploy/DEPLOY_GUIDE_naver_cloud.md](deploy/DEPLOY_GUIDE_naver_cloud.md)**
(PC 에서 `deploy/make_deploy_zip.py` → 서버에서 `deploy/setup-server.sh` 한 번이면 설치·업데이트가 됩니다.) 아래는 수동으로 할 때의 요약입니다.

1. PostgreSQL 데이터베이스와 `backend/.env`(`.env.example` 참고: `APP_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, `BASE_DOMAIN`).
2. `pip install -r requirements.txt` (S3 를 쓰면 `boto3`, 웹 푸시는 `pywebpush` 추가), `python -m app.manage migrate`.
3. `python -m app.manage create-platform-admin <아이디>` → 플랫폼 화면에서 기관 생성(첫 기관 관리자 포함).
4. `npm ci && npm run build` → `frontend/dist` 를 nginx 가 내보낸다(`deploy/nginx-lms.conf`).
5. `deploy/lms-api.service`(gunicorn + uvicorn 워커 4개), `deploy/lms-worker.service` 등록.
6. 와일드카드 인증서(`*.lms.example.com`), 자체 도메인은 플랫폼 화면에서 등록 + DNS CNAME + 인증서.
7. FFmpeg, 한글 글꼴(PDF 보고서: 나눔고딕), `pg_dump`(백업) 설치.

**운영 주의**
- `X-Forwarded-For` 를 그대로 믿으므로 API 는 반드시 nginx 뒤에 둔다(직접 노출 금지).
- 요청 수 제한·OAuth state·LTI state 는 프로세스 메모리에 있다. 여러 대로 늘리면 nginx `limit_req` 를 쓰고, 소셜 로그인·LTI 는
  sticky session 또는 공유 저장소(Redis)로 옮겨야 한다.
- 기관 삭제 정책: 화면에서는 '정지'와 '폐쇄'(데이터 보존·접속 차단)만 한다. 폐쇄 후 보관 기간이 지나면 운영자가
  `DELETE FROM tenants WHERE id=…`(외래키 CASCADE)와 저장소 `t{기관번호}/` 접두어를 지운다.
- 영상·파일 백업은 객체 저장소의 버전 관리·복제로. DB 백업은 워커가 하루 한 번(`BACKUP_DIR`, 14개 보관), 플랫폼 화면에서 복구 시험.

## 시험

```bash
cd lms/backend && .venv/Scripts/python -m pytest          # 143개
.venv/Scripts/python tools/loadtest.py --password ...       # 실행 중인 서버에 부하 시험
```

## 지원 범위 표(정직하게)

| 항목 | 상태 |
|---|---|
| 기관 격리(ORM 자동 필터·저장 차단) | 구현·시험함 |
| PostgreSQL RLS | 마이그레이션 작성, **PostgreSQL 미시험** |
| 영상 조각 업로드·이어 올리기·FFmpeg HLS·서명 URL·Range | 구현·시험함(로컬 디스크) |
| S3/NCP 저장소·CDN | 어댑터 구현, **실계정 미시험** |
| AI(Anthropic·OpenAI) | 어댑터·기능 구현, 테스트는 가짜 제공자로. **실제 API 호출은 키가 없어 미시험** |
| 이메일(SMTP)·문자·알림톡(솔라피)·웹 푸시 | 구현, **자격 증명 없어 미시험**(연결 대기로 기록됨) |
| 토스페이먼츠 | 승인·취소·조회·웹훅 구현, **상점 키 없어 미시험**(모의 결제로 흐름 시험) |
| 정기 결제(빌링키 자동 결제) | **미구현** — 구독은 기간 만료 처리만 |
| Google·Kakao·Naver 로그인 | 구현, **클라이언트 키 없어 미시험** |
| Google Calendar API 동기화 | **미구현** — ICS 구독 주소 제공(구현·시험함) |
| SCORM 1.2/2004 | 패키지 해석·실행·런타임 기록 구현·시험함, **ADL 적합성 시험 미실시** |
| xAPI | 내부 LRS(넣기·조회)·자동 문장·외부 전달 구현, 외부 LRS 미시험 |
| LTI 1.3(도구) | OIDC 로그인·id_token 검증 구현, AGS·NRPS 미구현, **실플랫폼 미시험** |
| HWP(바이너리) 본문 추출 | 미지원(업로드·다운로드는 됨) |
| 오프라인 영상 저장(PWA) | **제공하지 않음**(보호 영상 복제 위험). PWA 는 화면 껍데기·오프라인 안내만 저장 |
| 화면 녹화 차단 | 불가능(브라우저 한계). 사용자 워터마크·원본 다운로드 제한·서명 URL 만 |

## 강의 찾기(랭킹·추천·강사 프로필)

유튜브·클래스101 방식을 '강사가 자기 학습자에게 파는 곳'에 맞게 옮겼다(`app/services/discovery.py`, `recommend.py`).
- 랭킹 `GET /api/rankings?kind=popular|rising|rating|new`: 인기(누적·최근 28일 새 수강생·최근 14일 시청자·별점(후기 수만큼 믿음)·완강률),
  급상승(이번 주 새 수강생 ÷ 지난 3주 주평균), 평점(베이지안 평균, 기준은 기관 평균이되 4.0 상한), 새 강의(30일).
- 함께 들으면 좋은 강의 `GET /api/courses/{cid}/related`: 함께 들은 강의(리프트 = 함께 들은 수 ÷ √인기) → 같은 강사 → 같은 분류 → 인기.
- 개인 추천(`/api/learn/recommendations`, 홈): 기존 신호(이어 듣기·약한 분류·다음 단계·같은 부서)에 나와 비슷한 수강생이 함께 들은 강의,
  오래 본 분야(시청 시간), 좋아한 강사(완강·★4 이상)의 다른 강의, 품질·새로움 가산, 처음 온 사람은 인기 강의, 분야당 2개(다양성).
- 강사 프로필 `instructor_profiles`(0008): `GET /api/instructors`, `/api/instructors/{uid}`(후기 작성자 이름은 가림), 관리 '내 강사 프로필'(`/admin/profile`).
화면: 강의 목록 위 '전체·인기·급상승·평점 높은·새 강의·강사', 강의 상세 옆 강사 카드와 아래 '함께 들으면 좋은 강의', 학습 홈 인기 띠, `/instructors/:id`.

