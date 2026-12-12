# 준비해 백엔드 (readyhae-backend)

특성화고·마이스터고 예비 신입생용 서비스 **준비해**(readyhae.ggm.kr)의 API. 화면은 `../frontend-readyhae`.
기획·화면 기준: `../docs/readyhae/개발전달서.pdf`, 시제품 `../docs/readyhae/prototype.html`.

- FastAPI + SQLAlchemy, 로컬은 SQLite, 운영은 PostgreSQL(`DATABASE_URL`)
- 계정은 UDJ 계정(`app/udj.py` → UDJ `/api/partner/*`). 준비해 DB 의 `members` 는 udj_user_id 로 이어진 역할·소속만 둔다.
- 연락처·이메일은 암호화해 저장(`app/crypto.py`, `READYHAE_FIELD_KEY`), 선생님이 학생 자료를 볼 때 `access_logs` 에 남긴다.
- 학습 콘텐츠(영어단어·전공용어·자격증·직업)는 계열별(`content_sets`), 처음 켤 때 시제품 예시로 채운다(`app/data/content_seed.json`).
  기초수학 문제는 저장하지 않고 화면(`frontend-readyhae/src/math.js`)이 시제품 규칙(계열 키+세트 시드)으로 만든다.

| 파일 | 내용 |
|---|---|
| `app/routes_auth.py` | 가입 코드 확인, 가입(새 계정/기존 UDJ 계정), 로그인, 선생님 초대 비밀번호 설정, 비밀번호 찾기, 내 정보·탈퇴 |
| `app/routes_student.py` | 홈, 공지·게시판, 차시 시청률(재생 구간 합산)·작성, 첨부·영상 내려받기, 입학전 공부하기, 3년 플랜, 질문 |
| `app/routes_school.py` | 학교관리자: 시청 현황, 회원·가입 코드, 작성 내용·Word, 3년 플랜, 영상 링크, 질문 답변, 공지·게시판(알림 메일), 학교 정보, 선생님 계정 |
| `app/routes_super.py` | 최종관리자: 전체 현황, 차시 콘텐츠(유튜브/영상 파일), 학습 콘텐츠(엑셀), 학교 등록(UDJ 학교 검색 → 공공데이터), 총괄 지정, 컨설팅 신청 |

## 개발 실행

UDJ 개발 서버(개발용 SQLite, 가상 학교 3곳)와 준비해 API, 화면을 함께 띄운다. `clwork/.claude/launch.json` 의
`readyhae-udj`(8010) · `readyhae-api`(8400) · `readyhae-frontend`(5177).

```bash
python dev/run_udj.py      # 처음 켤 때 dev/data/dev_accounts.json 에 운영자(UDJ admin) 계정이 적힌다
python dev/run_api.py
python dev/seed_demo.py    # 데모 학교·총괄·학생 계정 (dev_accounts.json 에 추가)
python tests/flow_test.py  # 가입→권한 범위까지 전체 흐름 시험
```

메일은 `dev/data/outbox/*.eml` 로 저장된다(실제로 나가지 않음). 배포는 `../deploy/준비해_배포_안내.md`.
