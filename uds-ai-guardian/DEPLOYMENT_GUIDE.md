# DEPLOYMENT_GUIDE — UDS AI Guardian 배포 안내

- 작성일: 2026-12-01 (PHASE 2)
- **이번 단계에서는 어떤 서버에도 배포하지 않았다.** 이 문서는 대표 승인 뒤 쓸 절차다.
- 운영 도메인 연결·외부 공개는 관리자(대표) 확인 뒤에만 한다.

## 1. 어디에 둘까 — 실제 환경 확인 결과

| 후보 | 1단계 조사 사실 | Docker | 포트 충돌(8700) | 판단 |
|---|---|---|---|---|
| 서버 A (49.50.133.46, 운영) | 디스크 73%, 세 서비스·DB·메일 모두 있음, Python 3.10, **Docker 없음** | 새로 깔아야 함 | 없음(사용 중: 22·25·80·111·143·443·465·587·993·5432·6379·8000·8010·8088·8100·8200·8300·8400·8600·11332~11334·11434) | **권하지 않음** — 운영 서버에 Docker 를 새로 까는 것도 운영 변경 |
| 서버 B (49.50.141.64, LMS) | 디스크 41 GB·메모리 6.4 GiB 남음, **Node 없음, Docker 없음** | 새로 깔아야 함 | 없음(사용 중: 22·80·443·5432·8300·8400·8401) | 차선(예산이 없을 때) |
| **서버 C (새 소형 서버)** | 아직 없음 | 처음부터 설치 | 없음 | **권장** (1단계 IMPLEMENTATION_PLAN §2.1) |

- 컨테이너가 호스트에 여는 포트는 `127.0.0.1:8700` 하나뿐이다. PostgreSQL·Redis 는 컨테이너 안 네트워크에만 있어 서버의 기존 5432·6379 와 겹치지 않는다.
- 기존 서비스의 Python(3.10)·Node(20)는 건드리지 않는다. Guardian 은 컨테이너 안의 Python 3.12·Node 22(빌드)로만 돈다.

### 버전 호환 확인

| 구성 | Guardian | 서버에 이미 있는 것 | 호환 |
|---|---|---|---|
| Python | 3.12(컨테이너), 로컬 시험 3.13 | A·B 3.10.12 | 컨테이너라 무관. 3.10 에 직접 설치는 불가(요구사항 3.12+) |
| PostgreSQL | 16(컨테이너), 로컬 시험 18.6 | A·B 14 | 별도 인스턴스. asyncpg 는 14 에서도 동작하므로 나중에 합쳐도 됨 |
| Redis | 7(컨테이너) | A 6.0.16 | 별도 인스턴스 |
| Node | 22(빌드 컨테이너) / Vite 8 은 Node 20.19+ | A 20.20.2, B 없음 | 서버에서 직접 빌드해도 A 는 가능. 컨테이너 빌드 권장 |
| nginx | 1.27(web 컨테이너) | A 1.18 | 호스트 nginx 는 새 사이트 파일만 더함 |

## 2. 구성

```
[브라우저] ─https─► 호스트 nginx(새 사이트 파일) ─► 127.0.0.1:8700
                                                     │
                     ┌────────── docker network internal(172.30.70.0/24) ──────────┐
                     │ web(nginx, 172.30.70.10) ─/api─► backend(uvicorn ×2)        │
                     │                                   │        │                │
                     │ migrate(1회: alembic + 역할 초기화) postgres:16   redis:7 ◄─ worker(celery -B) │
                     └──────────────────────────────────────────────────────────────┘
```

| 서비스 | 이미지 | 메모리 제한 | 비고 |
|---|---|---|---|
| postgres | postgres:16-alpine | 512 MB | 볼륨 `pgdata`, scram-sha-256 |
| redis | redis:7-alpine | 128 MB | 비밀번호, AOF, maxmemory 96 MB(noeviction) |
| migrate | backend 이미지 | — | 시작 때 한 번 `alembic upgrade head && python -m app.cli init` |
| backend | backend 이미지 | 512 MB | 읽기 전용 루트, 비루트 |
| worker | backend 이미지 | 384 MB | Celery worker + beat(`-B`, 60초마다 대기 알림 재전송) |
| web | nginx-unprivileged | 64 MB | 정적 화면 + /api 프록시 + 보안 머리글 |

합계 약 1.6 GB 한도 → 서버 C 권장 사양(2 vCPU · 4 GB · 50 GB)에 들어간다.

## 3. 처음 배포 (서버 C 기준)

```bash
# 0) 서버 준비(대표 승인·비용 결정 뒤): Ubuntu 22.04, 전용 사용자, ufw(22·80·443), fail2ban sshd, Docker Engine + compose plugin
# 1) 코드 받기
git clone <저장소> /opt/uds-ai-guardian && cd /opt/uds-ai-guardian/uds-ai-guardian/deploy
# 2) 비밀값
cp .env.example .env && chmod 600 .env
python3 -c "import secrets,base64,os;print('POSTGRES_PASSWORD='+secrets.token_urlsafe(24));print('REDIS_PASSWORD='+secrets.token_urlsafe(24));print('GUARDIAN_JWT_SECRET='+secrets.token_urlsafe(48));print('GUARDIAN_DATA_ENCRYPTION_KEYS='+base64.urlsafe_b64encode(os.urandom(32)).decode())"
#    → 출력값을 .env 에 붙여 넣고, GUARDIAN_DATA_ENCRYPTION_KEYS 는 서버 밖에도 안전하게 보관
# 3) 실행
docker compose up -d --build
docker compose ps            # migrate: exited (0), 나머지 healthy/running
# 4) 첫 대표 계정(비밀번호는 화면에 보이지 않게 두 번 입력)
docker compose exec backend python -m app.cli create-owner --email 대표@도메인 --name 대표
# 5) 확인(서버 안)
curl -s http://127.0.0.1:8700/api/health          # {"status":"ok"}
curl -sI http://127.0.0.1:8700/ | grep -i content-security-policy
```

- 외부 공개 전에는 SSH 터널로 본다: `ssh -L 8700:127.0.0.1:8700 사용자@서버C` → 브라우저 `http://127.0.0.1:8700`
  - 이때는 `.env` 의 `GUARDIAN_PUBLIC_BASE_URL=http://127.0.0.1:8700` 로 둔다. 쿠키 Secure 가 켜져 있어 **http 로는 로그인이 유지되지 않는다** → 터널 시험 동안만 문제. 외부 공개(https) 뒤에는 정상.
  - 터널로 계속 쓰려면 호스트에 자체 서명 인증서로 https 를 붙이는 편이 낫다.

## 4. 외부 공개 (관리자 확인 뒤)

1. 도메인 결정(예: guardian.○○.kr), DNS A 레코드
2. `deploy/nginx/guardian.host.conf.example` 를 **새 파일** `/etc/nginx/sites-available/uds-ai-guardian` 로 복사해 고침. 기존 사이트 파일은 건드리지 않는다.
3. 스니펫 `/etc/nginx/snippets/uds-ai-guardian-proxy.conf` 새로 만듦(예시 파일 아래쪽)
4. `certbot certonly --nginx -d 도메인` → `nginx -t` → 링크 → `systemctl reload nginx`
5. `.env` 의 `GUARDIAN_PUBLIC_BASE_URL` 을 https 주소로 → `docker compose up -d`
6. 권장: 관리자 화면 IP 제한(`allow`/`deny`)

## 5. 운영실 연결 (운영실 쪽 작업 뒤)

지금은 `GUARDIAN_OPS_ROOM_MODE=mock`(실제로 보내지 않음). 운영실에 `POST /api/event/ai` 가 생기면([OPS_ROOM_API_CONTRACT.md](OPS_ROOM_API_CONTRACT.md) §5):

1. 운영실이 발급한 토큰·서명 비밀 → `GUARDIAN_OPS_ROOM_TOKEN`, `GUARDIAN_OPS_ROOM_SIGNING_SECRET`
2. Guardian 이 발급한 값(`python3 -c "import secrets;print(secrets.token_urlsafe(32))"` 두 번) → `GUARDIAN_OPS_ROOM_INBOUND_TOKEN/SECRET`, 운영실 `.env` 에도
3. `GUARDIAN_OPS_ROOM_BASE_URL=https://ops.ggm.kr`, `GUARDIAN_OPS_ROOM_ALLOWED_IPS=49.50.133.46`
4. `GUARDIAN_OPS_ROOM_MODE=http` → `docker compose up -d` (운영 모드는 빈 값이 있으면 시작을 거부한다)
5. 관리자 화면 → 서비스 → "시험 이벤트 보내기" → 설정 화면에서 '보냄' 확인

## 6. 업데이트·되돌리기

```bash
cd /opt/uds-ai-guardian && git pull
cd uds-ai-guardian/deploy
docker compose exec postgres pg_dump -U guardian guardian | gzip > ~/guardian-$(date +%F).sql.gz   # 먼저 백업
GUARDIAN_VERSION=0.2.1 docker compose up -d --build      # migrate 가 새 마이그레이션 적용
# 되돌리기: 이전 커밋으로 checkout → GUARDIAN_VERSION=0.2.0 docker compose up -d --build
#   DB 를 되돌려야 하면: docker compose run --rm migrate alembic downgrade <revision>  (또는 백업 복원)
```

## 7. 백업·감시

| 항목 | 방법 |
|---|---|
| DB | 매일 `pg_dump`(위 명령)를 서버 밖으로. 서버 A 의 기존 `backup-db.sh` 와는 별개 |
| 암호화 키 | `.env` 의 `GUARDIAN_DATA_ENCRYPTION_KEYS` 를 서버 밖에 |
| 감시 | 운영실 수집기 `ops-agent` 를 서버 C 에도 깔고 probes 에 `http://127.0.0.1:8700/api/health` 를 더하면 운영실에서 함께 본다(운영실 설정 변경 — 승인 필요) |
| 로그 | `docker compose logs -f backend worker`. 컨테이너 로그는 10 MB × 3개로 제한 |

## 8. 로컬 개발(Windows, Docker 없음)

```powershell
cd uds-ai-guardian\backend
py -3.13 -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python scripts\local_stack.py pg-start     # PostgreSQL 18 (127.0.0.1:55432)
.venv\Scripts\python scripts\local_stack.py env          # .env.local (무작위 비밀값)
.venv\Scripts\python scripts\local_stack.py redis        # 다른 창: fakeredis (127.0.0.1:56379)
$env:PYTHONUTF8=1; .venv\Scripts\alembic upgrade head; .venv\Scripts\python -m app.cli init
.venv\Scripts\python -m app.cli create-owner --email 나@example.com --name 나
.venv\Scripts\python -m uvicorn app.main:app --port 8710                  # API
.venv\Scripts\celery -A app.tasks worker --pool=solo -l info             # 다른 창: worker
cd ..\frontend; npm install; npm run build; npm run preview              # 화면 http://localhost:5181 (CSP 적용)
```

- `local_stack.py env` 가 `.env.local` 에 `GUARDIAN_ALLOWED_ORIGINS`(localhost 5180·5181)를 넣는다(refresh 의 Origin 검사).
- Claude 데스크톱 앱에서는 `.claude/launch.json` 의 `guardian-api`, `guardian-web` 으로 띄울 수 있다.
