# NEW_SERVICE_ONBOARDING_GUIDE — 새 웹사이트·앱을 Guardian 에 붙이는 순서

- 갱신: 2026-12-02 (PHASE 10). 예전 판 [SERVICE_ONBOARDING_GUIDE.md](SERVICE_ONBOARDING_GUIDE.md) 를 대신한다.
- 서비스마다 DB·인증·권한·코드·운영 환경이 다르다 → Guardian 은 **합치지 않고 등록만** 한다. 서비스 원본은 Guardian 이 바꾸지 않는다.
- 한 서비스의 데이터·키·권한은 다른 서비스와 섞이지 않는다: 수집 키는 서비스·환경 하나에만, 관리자는 서비스별 보기/관리 권한, 오류·분석·작업·승인·배포는 모두 service_id 로 나뉜다.

## 0. 한눈에

```
① 프로필 쓰기 → ② 등록(화면/CLI/API) → ③ 수집 키 → ④ SDK 붙이기(서비스 담당 검토) → ⑤ 연결 점검
→ ⑥ 1~2주 수집만 → ⑦ 저장소 사본 + 시험 환경 점검 → ⑧ AI 분석 켜기 → ⑨ AI 수정 켜기 → ⑩ 배포 대상(스테이징 먼저)
```

## 1. 프로필(JSON)

`onboarding/profiles/template-fastapi-react.json` 을 복사해 고친다. 칸:

| 칸 | 필수 | 뜻 |
|---|---|---|
| `service.key` | ✅ | 영소문자·숫자·`-`, 운영실 platform id 와 같게 |
| `service.name`, `service.data_sensitivity` | ✅ | 민감도 low/medium/high/very_high — **very_high 면 기본으로 AI 전송 금지** |
| `environments[]` | | production/staging/development, 주소·헬스 주소 |
| `repo` | | 수정 허용 경로(glob)·보호 경로(특별 위험)·AI 에 보내지 않을 경로 |
| `test_profile` | | 시험 명령·연기 시험·재현 주소·기능 목록(시험 없는 기능은 BLOCKED 로 표시됨) |
| `deploy` | | 배포 경로, 자동 롤백 허용(기본 false) |
| `ai_policy` | | `ai_allowed`·`auto_analyze`·`fix_enabled`·`paused` |
| `collect_policy` | | §6 (GUARDIAN_SDK_GUIDE) — 추가 가림 낱말 등 |

## 2. 등록 — 세 가지 방법(결과 같음)

| 방법 | 명령 | 누가 |
|---|---|---|
| CLI(서버 안) | `python -m app.cli onboard-service --profile X.json [--repo <Guardian 사본>] [--python <시험용 python>]` | 운영자 |
| API | `POST /api/services/onboard {"profile": {...}, "repo_path": null}` | `services:create` 권한(대표·관리자) |
| 화면 | 서비스 → 새 서비스 → 이후 환경·키·설정 | 관리자 |

여러 번 해도 같은 결과(고침). 등록은 감사 로그에 남는다.

## 3. 수집 키

화면 → 서비스 → 수집 키 발급(비밀값은 이때 한 번만 보임) 또는 CLI `--ingest-key production --key-out <파일>`(화면에 찍지 않음). 키는 그 서비스·그 환경에만 쓸 수 있다.

## 4. SDK 붙이기

[GUARDIAN_SDK_GUIDE.md](GUARDIAN_SDK_GUIDE.md) §2·§4. 서버 3줄 + 화면 몇 줄. 이 변경은 **서비스 원본 변경**이므로 서비스 담당이 검토·배포한다. 세 서비스용 패치는 `pilot/<key>/<key>-guardian.patch`.

## 5. 연결 점검

1. 서비스 서버에서 `python -m guardian_monitor check` → `ok: true`
2. Guardian 화면 → 서비스 → **연결 점검**: 14개 항목(환경·수집 키·SDK 보고·시험 이벤트·수신 거절·Git 사본·시험 환경·시험 결과·배포 대상·AI 정책·AI 제공자·운영실·수집 설정) 정상/확인/문제/막힘
3. API: `POST /api/services/{id}/connection-check`

## 6. 저장소 사본·시험 환경(AI 수정을 쓸 때만)

- Guardian 은 서비스 원본 저장소에 쓰지 않는다. **사본**을 Guardian 폴더(`repos_dir`) 안에 두고 그것만 등록할 수 있다(밖의 경로는 거부 — 원본에 브랜치·worktree 가 생기는 것을 막음).
- 사본 만들기(이 PC): `python pilot/make_repo_copy.py udj|diary` — git 에 있는 파일 + 아직 안 올린 파일 중 `.gitignore` 에 안 걸린 것, 비밀·DB·업로드 제외, 복사 뒤 비밀 패턴을 다시 훑고 걸리면 사본을 지움.
- 시험 환경 점검: 화면 '시험 환경 점검' 또는 `POST /api/services/{id}/service-tests` — 기준 커밋을 임시 worktree 로 꺼내 시험 설정대로 돌리고 지운다. 여기서 실패하는 시험은 AI 수정 때 '이전부터 실패'로 표시된다.

## 7. 서비스별로 켜는 순서

| 단계 | 켜는 것 | 조건 |
|---|---|---|
| 1 | 수집만 | SDK 연결 점검 정상 |
| 2 | AI 분석(`auto_analyze`) | 민감도 검토·개인정보처리방침의 위탁·국외 이전 항목 확인, 실제 키 |
| 3 | AI 수정(`fix_enabled`) | 저장소 사본 + 시험 환경 점검에서 대부분 통과 |
| 4 | 배포 대상(스테이징) | 에이전트 설치(서비스 서버, 전용 계정), 헬스체크 |
| 5 | 운영 배포 대상 | **대표 승인**. 운영 배포는 매번 운영실 승인 |

## 8. 지금 세 서비스(2026-12-02, 이 PC 의 로컬 Guardian)

| 서비스 | 등록 | 저장소 사본 | 시험 환경 점검(기준 커밋) | AI 정책 | 배포 대상 | 운영 SDK |
|---|---|---|---|---|---|---|
| 준비해 | ✅ | ✅ `.local/repos/readyhae`(운영본 읽기 복사) | 통과 20 · 실패 1(dormant, 운영본에 기능 없음) · 미실행 1 | 분석·수정 | 스테이징 사본 | ❌ 패치 미적용 |
| UDJ | ✅ | ✅ `.local/repos/udj`(로컬 작업 트리 사본) | 통과 6(회귀 110개 모두 OK) · 미실행 1(회원가입 시험 없음) | 분석만(수정 끔) | 없음 | ❌ |
| 기록해 | ✅ | ✅ `.local/repos/diary`(로컬 작업 트리 사본) | 통과 8 · 실패 2(회귀의 PDF — Windows 에 한글 글꼴 없음, 운영 Linux 는 fonts-nanum) · 미실행 1 | **AI 금지** | 없음 | ❌ |

주의: UDJ·기록해 사본은 **로컬 작업 트리**(미커밋 변경 포함)에서 만들었다 → 운영본과 다를 수 있다. 실제 수정에 쓰기 전에 운영본 기준으로 다시 만들어야 한다(준비해처럼 운영 서버에서 읽기 복사 — 대표 승인 필요).
