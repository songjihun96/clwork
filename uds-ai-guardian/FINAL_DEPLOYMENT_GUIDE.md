# FINAL_DEPLOYMENT_GUIDE — 운영 배포 안내 (모든 단계가 대표 승인 뒤)

- 2026-12-02. **아직 아무것도 운영에 배포하지 않았다.** 아래는 승인 뒤의 순서다. 기본 설치 절차(Docker compose·비밀값·nginx)는 [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md).
- 배포할 때마다 clwork/CLAUDE.md 규칙대로 Google 문서 '운영 배포 기록'에 적고, 이용자에게 보이는 변경이면 공지한다.

## 0. 결정할 것

| 결정 | 제안 |
|---|---|
| Guardian 서버 | 기존 서버 B(새 서버 구매·임대 안 함) |
| 주소 | 예 guardian.ggm.kr — nginx·인증서(서버 B), 관리자 화면은 IP 제한 또는 운영실 로그인 뒤에서만 |
| 첫 서비스 | 준비해(1단계 결정) |
| AI | Anthropic 키 등록 여부·방침 검토 |

## 1. Guardian 중앙(서버 B)

1. 코드·이미지: `deploy/docker-compose.yml`(127.0.0.1:8700 만 열림), `.env` 는 `python -m app.cli gen-keys` 로 만든 값(서버에만)
2. 마이그레이션 0001~**0005**(`migrate` 서비스가 `alembic upgrade head`)
3. 첫 대표 계정 → 화면 로그인 → 설정 확인(긴급 정지·AI 꺼짐 상태로 시작)
4. 서비스 등록: `onboard-service --profile onboarding/profiles/readyhae.json --ingest-key production --key-out <서버 안 파일>`

### 운영 전에 남은 구성 작업(NOT_STARTED — 이 PC 에 Docker 가 없어 시험 못 함)

| 작업 | 이유 |
|---|---|
| worker 이미지에 `git` 추가 | AI 수정은 저장소 사본 worktree 가 필요 |
| 볼륨: `repos_dir`(사본)·`workspace_dir`(작업 폴더) | worker 가 read_only + tmpfs 라 사본을 둘 곳이 없음 |
| 서비스별 시험 실행 환경(각 서비스 requirements + httpx) | 수정 전·후 시험 |
| 시험 실행을 **네트워크 없는** 컨테이너로 | AI 가 만든 코드가 시험 중 밖으로 나가지 않게 |
| beat 를 worker 와 분리(worker 2개 이상일 때) | 주기 작업 중복 방지(복구 작업은 임대 키로 안전하지만 알림 재시도 등) |
| DB 서버 밖 백업 | 감사·승인 기록 보존 |

AI 를 쓰지 않고 **수집·대시보드만** 먼저 운영하는 것은 위 작업 없이 가능하다.

## 2. 운영실

1. 브랜치 `guardian/ops-approval`(ec7d085) 검토 → 원본 병합 → 운영실 시험 31 → 운영 배포
2. 운영실 `.env`: `OPS_AI_IN_TOKEN/SECRET`(Guardian 이 보낼 때), `OPS_AI_OUT_TOKEN/SECRET`·`OPS_AI_GUARDIAN_URL`(운영실이 결과 보낼 때), `OPS_AI_IPS`(Guardian 서버 IP)
3. Guardian `.env`: `GUARDIAN_OPS_ROOM_MODE=http`·주소·토큰 짝 → 서비스 화면 '시험 이벤트 보내기' → 운영실 AI 탭 확인
4. (선택) 읽기 전용 오류 창구 a964a6f 함께 배포

## 3. 서비스(준비해부터)

1. `pilot/readyhae/readyhae-guardian.patch` 적용 + SDK 폴더 복사 → 서비스 시험 → 운영 배포(기존 배포 절차)
2. 서비스 서버 `.env` 에 수집 키 3개 → 재시작 → `python -m guardian_monitor check` → Guardian '연결 점검'
3. 1~2주 수집만 관찰 → 분석 켜기 → 수정 켜기
4. UDJ·기록해는 각 패치(`pilot/udj`, `pilot/diary`)로 같은 순서. 기록해는 AI 금지 유지

## 4. 배포 에이전트(AI 수정 배포를 쓸 때만)

1. 서비스 서버에 전용 계정(예 `guardian-deployer`), 쓰기 권한은 배포 경로만, `sudo` 는 해당 서비스 재시작 하나만
2. `deployer/guardian_deployer.py` + 설정(대상 폴더·백업 폴더·재시작 명령·허용 경로·헬스 대기) + 에이전트 키(Guardian 화면에서 발급, 서버에만)
3. systemd 타이머로 1분마다 `--once`
4. **스테이징 대상부터**. 운영 대상 켜기·자동 롤백 허용은 대표만(화면에서 강제)
5. 첫 운영 배포는 대표와 함께 지켜봄

## 5. 되돌리기

| 무엇 | 방법 |
|---|---|
| Guardian 전체 | 서비스 `.env` 의 수집 키를 지우거나 `GUARDIAN_ENABLED=0` → 서비스는 지금과 같음 |
| AI | 긴급 정지 또는 `GUARDIAN_AI_PROVIDER=disabled` |
| 운영실 AI 탭 | 운영실 이전 커밋으로(새 표만 추가했으므로 데이터 영향 없음) |
| Guardian DB | `alembic downgrade 20261201_0004`(0005 는 되돌림 가능, 서비스 점검 기록만 지움) 또는 백업 복원 |
