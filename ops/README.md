# 운영실 (ops.ggm.kr)

clwork 로 운영하는 모든 플랫폼(우리동네 직업계고·기록해·준비해·udlms·강사잇다·메일)의
**장애·오류·통계·처리할 일·받은 메일**을 휴대폰 한 화면에서 보고, 중요한 일은 **문자(SENS)** 와 **앱 알림(Web Push)** 으로 받는다.
휴대폰 홈 화면에 추가해 앱처럼 쓰는 웹앱(PWA). 2026-11-29 운영 배포.

```
[서버 A 49.50.133.46]  ops-agent ──http──▶ ops-hub(127.0.0.1:8600) ◀── nginx ── https://ops.ggm.kr ── 휴대폰
                                              │  └ 1분마다 사이트 11곳 바깥 주소 확인
[서버 B 49.50.141.64]  ops-agent ──https──────┘
                         └ 운영실이 3분 넘게 응답 없으면 B 수집기가 직접 SENS 문자(메인 서버 다운 대비)
```

| 폴더 | 무엇 |
|---|---|
| `agent/ops_agent.py` | 수집기. 표준 라이브러리만. 서버 상태·systemd·내부 주소·nginx 로그(방문·5xx)·journal 오류 묶기·인증서·백업·메일 대기열·Maildir 새 메일·DB 통계/처리할 일(읽기 전용) |
| `agent/config.server-*.json` | 서버별 설정(토큰은 서버의 /etc/ops-agent/config.json 에만) |
| `backend/` | 관제 서버(FastAPI + SQLite). 알림 판단·문자 묶음·하루 한도·조용한 시간·로그인(휴대폰 인증번호)·초대 |
| `frontend/` | 휴대폰 화면(React/Vite PWA, 서비스 워커로 앱 알림) |
| `deploy/` | systemd·nginx·설치 스크립트 |

## 사람·로그인
- 비밀번호 없음. 등록된 번호로 받은 인증번호 6자리로 로그인(90일 유지).
- 새 사람: 앱 **설정 → 사람 → 초대**(대표만) 또는 서버에서
  `cd /srv/ops/backend && sudo -u ops .venv/bin/python -m app.manage invite 이름 [--owner]` → 72시간짜리 링크.
- 알림 종류마다 문자/앱 알림을 사람별로 켜고 끔. 기본: 멈춤·오류 급증·디스크/인증서/백업·새 문의/신청 = 문자+앱.

## 알림 규칙(요약)
| 종류 | 언제 |
|---|---|
| 사이트·서버 멈춤 | 바깥 주소 2번 연속 실패, systemd 서비스 꺼짐, 내부 주소 2번 연속 실패, 수집기 3분 넘게 보고 없음 |
| 오류 급증 | 5분에 Traceback 5건 또는 500 응답 20건(`OPS_ERR_TRACE_5MIN`, `OPS_ERR_5XX_5MIN`) |
| 디스크·인증서·백업 | 디스크 90%, 인증서 7일 이하, 백업 26시간 넘음, 메일 못 보냄 20통 |
| 새 문의·신청 | 각 DB 의 처리 대기 목록에 새 줄(10분마다 확인) |
| 처음 보는 오류·메일·가입·학교 몫 문의·CPU/메모리·아침 요약(08:30) | 앱 알림 위주(문자는 기본 꺼짐) |

같은 장애는 열릴 때 한 번, 복구될 때 한 번만. 15초 안에 몰린 문자는 한 통으로 묶고, 하루 한도(기본 40통)를 넘으면 앱 알림만.

## 운영
- 서비스: A `ops-hub`, `ops-agent` / B `ops-agent`. 로그 `journalctl -u ops-hub -u ops-agent`.
- 데이터: A `/var/lib/ops-hub/ops.db`(SQLite), VAPID 키 `vapid_private.pem`(지우면 모든 기기 알림 다시 켜야 함).
- 설정: A `/srv/ops/backend/.env`(OPS_AGENT_TOKENS, SENS_* — UDJ .env 에서 옮김), `/etc/ops-agent/config.json`. B `/etc/ops-agent/config.json`, `/etc/ops-agent/sms.env`.
  SENS 키를 바꾸면 세 곳(UDJ .env, A ops .env, B sms.env) 모두.
- B nginx: `/etc/nginx/conf.d/ops-hostlog.conf` 가 도메인이 남는 로그 `/var/log/nginx/ops-hosts.log` 를 추가로 씀.
- 갱신 배포: release 묶음을 /tmp/ops-release 에 풀고 `bash deploy/setup-server-a.sh`(코드·화면만 바꾸고 재시작, .env·DB 유지). B 는 `ops_agent.py` 만 바꾸고 `systemctl restart ops-agent`.
- 플랫폼을 더하면: `backend/app/platforms.json`(바깥 주소) + 수집기 설정(units·logs·backups·stats·accounts).
- 회원 목록(2026-11-30, '회원' 탭): 수집기 설정 `accounts`(source 별 SQL, 비밀번호·휴대폰은 안 읽음)를 10분마다 통째로 보내고
  운영실 `app/accounts.py` 가 합친다. UDJ·기록해·준비해는 계정 하나를 같이 쓰므로 '가입한 곳'은 UDJ 계정 생성 시각과
  기록해 users·준비해 members 가 생긴 시각 차이(3분 안, 만 14세 미만은 보호자 동의 뒤 6시간 안)로 판정하고,
  학교·운영자·상담·학교가 만든 선생님 계정은 '발급 계정'으로 따로 센다. udlms·강사잇다는 자체 계정.
- 영업(2026-11-30, '영업' 탭): 수집기 설정 `sales`(A 만)가 UDJ·기록해·준비해의 학교 단위 집계만 읽어 보내고(학생 개인 정보 없음)
  `app/sales.py` 가 UDJ 학교 번호로 묶어 계약 상태·영업 신호(연장 시기 60일·연장 안 함 180일·학생이 먼저 씀 3명·관심 많은 무료 학교
  조회 상위 10%·추가 제안·이용 저조)·학교에 보낼 지표 문구·CSV(`/api/sales/export.csv`)를 만든다. 기준 값은 sales.py 맨 위.
- 문의 처리(2026-11-30): '남은 일'의 문의하기·개발자에게 보내기를 눌러 운영실에서 바로 답변 메일·처리 메모·처리 완료.
  운영실 `app/bridge.py` 가 각 서비스의 운영실 전용 창구(`/api/ops-bridge/inquiries/{id}`, 각 서비스 `app/ops_bridge.py`)를
  127.0.0.1 로 부른다. 설정: 운영실 .env `OPS_BRIDGE=udj|http://127.0.0.1:8000|토큰;diary|http://127.0.0.1:8100|토큰;readyhae|http://127.0.0.1:8400|토큰`,
  각 서비스 .env `OPS_BRIDGE_TOKEN=토큰`(짝). 창구는 토큰이 없거나 nginx 를 거친 요청이면 404. 개발: `devake_bridge.py`(기록해 흉내, run_dev.bat 이 연결).
- 바로 알림(2026-11-29 '문의하기'): 기록해·UDJ 서버가 새 문의를 `POST /api/event/task`(Bearer 토큰)로 바로 넣는다.
  토큰은 A `/srv/ops/backend/.env` 의 `OPS_EVENT_TOKENS=diary:…,udj:…` 와 각 서비스 `.env` 의 `OPS_EVENT_TOKEN` 이 짝.
  받는 종류는 `ingest.EVENT_KINDS`(지금 `contact`)뿐이고, 열림·닫힘은 수집기의 같은 kind SQL 이 10분마다 맞춘다.
- Guardian 읽기 전용 오류 창구(2026-12-01 대표 승인, `app/guardian.py`): UDS AI Guardian 중앙 서버가 `GET /api/guardian/errors`(·`/{sig}`)로
  오류 목록을 가져간다. 읽기만 하고(nonce 기록 표 `guardian_nonce` 만 씀), 보내기 전에 이메일·전화번호·주민번호 모양·토큰을 한 번 더 가린다.
  Bearer 토큰 + HMAC 서명(query 포함)·±300초·nonce 10분·IP 당 분당 120회. 설정(A `.env`, 없으면 창구가 404 로 꺼짐):
  `OPS_GUARDIAN_TOKEN`·`OPS_GUARDIAN_SECRET`(32자 이상, Guardian 쪽과 짝), `OPS_GUARDIAN_PLATFORMS=readyhae`(`*` 전부), `OPS_GUARDIAN_IPS=서버C주소`.
  계약: `uds-ai-guardian/OPS_ROOM_API_CONTRACT.md` §3.1~3.3. 시험 `tests/test_guardian.py`.

## 개발
```
cd backend && python -m venv .venv && .venv\Scripts\pip install -r requirements.txt pytest
.venv\Scripts\python -m pytest tests -q          # 시나리오 19개(문자는 dry 로그로)
set OPS_DATA_DIR=data-dev && .venv\Scripts\python dev\seed_demo.py   # 예시 데이터, 대표 번호 01000000001
cd ..\frontend && npm install && npx vite build  # dist 를 백엔드가 같이 냄(127.0.0.1:8600)
```
