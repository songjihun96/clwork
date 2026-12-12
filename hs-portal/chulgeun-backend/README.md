# 출근해 백엔드 (chulgeunhae.ggm.kr)

직업계고 3학년 현장실습 ~ 졸업 후 1년. 준비해(1학년) → 기록해(2학년) → 출근해(3학년).
작업지시서·결정: `docs/출근해_작업지시서_답변초안.md`. 화면은 `frontend-chulgeun`(웹 시안 `01_출근해_웹시안.html` 그대로).

## 1차 범위 (2026-12-03 구현)

| 누가 | 무엇 |
|---|---|
| 학생 | 학교 코드로 들어오기(회사명·반·현장실습 시작일·알림·동의), 홈(출근길 한마디·이번 주 기록), 한 주 체크하기(금 0시~월 12시, 맑음/흐림), 기록 3종(업무일지·회의록·자기개발일지 + NCS 태그 '출근해에게 맡기기', Word 내려받기), 고민 게시판(AI 첫 답변·채택·답변 다시 받기) |
| 담당 선생님 | 이번 주 요약, 한 주 체크 알림(처리 상태·상담 메모·학생 휴대폰), 고민 게시판(이름 보임, 7일 뒤 교사 추천), 학생 현황(4주 체크·업무일지 일수), CSV 결과 자료, 학교 코드·담당 선생님 넣고 빼기 |
| 상담 강사 | 강사잇다 계정으로 로그인, 모든 학교 고민 글(학생 이름·학교·반·회사·전화·메일 가림), 답변, 채택 수·인증마크(30 반딧불 / 60 가로등 / 100 등대, 같은 학생은 3회까지) |
| 운영자 | 학교 열기·이용 기간·멈추기·코드 새로, 담당 선생님 이메일, 알림 조건, 강사 막기, 답변 숨기기 |

자동 작업(`app/jobs.py`, 10분마다): 금 16시 아직 체크 안 한 학생에게 알림(한 주 한 번), 답변 달리고 3일 미채택이면 채택 알림, 14일이면 종료.
알림 본문에는 학생 이름·내용을 넣지 않는다. 메일 기본, 문자는 본인이 번호를 넣고 켠 경우만.

## 계정
- 학생·선생님·운영자: 우리동네 직업계고 계정(`UDJ_API_BASE` + `PARTNER_SECRET`). 선생님은 학교 담당 선생님 목록(`staff_invites`)에 이메일이 있어야 한다. 우동직 admin 또는 `CHULGEUN_SUPER_EMAILS` = 운영자.
- 상담 강사: 강사잇다 `POST /api/bridge/chulgeun/login` (`GANGSA_API_BASE` + `GANGSA_BRIDGE_SECRET` = 강사잇다 `.env` 의 `CHULGEUN_BRIDGE_SECRET`).

## 로컬
```
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt httpx pytest
.venv/Scripts/python -m pytest -q tests          # 10개
.venv/Scripts/python dev/run_dev.py              # :8620, 가짜 계정(비밀번호 demo1234): student@ teacher@ admin@ coach@demo.kr
cd ../frontend-chulgeun && npm install && npm run dev   # :5198
```
`dev/run_dev.py` 는 시각을 2026-12-04(금) 10:00 으로 고정하고 체험 학교(코드 K7M2QD)·가짜 학생 6명을 넣는다.

## 운영에 올리기 전 남은 것
- 서버: PostgreSQL DB `chulgeun`, `.env`(env.example), gunicorn·nginx·인증서(chulgeunhae.ggm.kr), DNS A 레코드, 매일 DB 백업 목록에 넣기
- 강사잇다 운영 `.env` 에 `CHULGEUN_BRIDGE_SECRET` 넣고 강사잇다 서버 다시 올리기(bridge.py)
- 출근해 개인정보 처리방침·이용약관 화면(지금은 첫 등록 화면의 동의 문구만 있음)
- 시범학교(선일이비지니스고) 학교 열기·담당 선생님 이메일
