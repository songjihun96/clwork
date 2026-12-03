# SECURITY_IMPLEMENTATION — UDS AI Guardian 보안 구현

- 작성일: 2026-12-01 (PHASE 2)
- 1단계 [SECURITY_ASSESSMENT.md](SECURITY_ASSESSMENT.md)의 원칙을 중앙 관리 시스템에 적용한 내용이다.
- 표기: **[시험]** 자동 시험으로 확인 · **[화면]** 브라우저로 확인 · **[미검증]** 이번에 확인하지 못함

## 1. 요구사항별 구현

| 요구 | 구현 | 확인 |
|---|---|---|
| JWT 인증 | access token = JWT HS256, 15분, `iss`·`aud`·`exp`·`nbf`·`jti`·`typ` 검사, 비밀은 `GUARDIAN_JWT_SECRET`(32자 이상, 없으면 시작 안 함). 요청마다 DB 에서 사용자·`is_active`·`token_version` 을 다시 확인 → 끄거나 강등하면 즉시 무효 | [시험] |
| refresh | 불투명 토큰 48바이트, DB 에는 sha256 만, HttpOnly·Secure·SameSite=Strict·Path=/api/auth, 7일, **매번 회전**, 옛 토큰 재사용 시 그 사용자의 모든 세션 폐기 | [시험] |
| RBAC | 역할 4개 × 권한 13개(`app/rbac.py`). 엔드포인트마다 `require("권한")`, 서비스 단위는 `get_service_for()` 로 접근 수준까지 확인 | [시험] |
| 서비스별 권한 분리 | `user_service_access`(read/manage). 목록·통계·상세 모두 볼 수 있는 서비스로만 거름. 못 보는 서비스는 404 | [시험] |
| 비밀번호 해싱 | argon2id(argon2-cffi 기본값 t=3, m=64 MiB, p=4), 매개변수가 바뀌면 로그인 때 다시 해시. 없는 계정도 가짜 해시로 비교해 응답 시간 차이를 줄임 | [시험] |
| 비밀번호 규칙 | 12~128자, 영문 대·소문자·숫자·기호 중 3종 이상, 이메일 아이디 포함 금지, 같은 글자 반복 제한 | [시험] |
| 로그인 실패 제한 | 계정당 5번 실패 → 15분 잠금(감사 로그), IP·계정별 분당 10회, 실패 메시지는 한 가지 | [시험] |
| API Rate Limiting | Redis 고정 창. IP 당 분당 300(전체), 로그인 10, 운영실 창구 120, 비밀번호 변경 10. Redis 장애 때 전체 제한은 통과시키고 로그만 남김(서비스 유지 우선), **운영실 창구의 nonce 확인은 실패로 처리**(재전송 공격 방지 우선) | [시험] |
| CSRF | API 는 Bearer 머리글로만 인증(쿠키 인증 없음 → CSRF 대상 아님). 쿠키를 쓰는 refresh·logout 은 이중 제출 토큰(`X-CSRF-Token` = `guardian_csrf` 쿠키) + `Origin` 허용 목록 + SameSite=Strict | [시험][화면] |
| XSS | access token 을 메모리에만 둠(localStorage 안 씀). React 가 모든 값을 글자로 그림(`dangerouslySetInnerHTML` 없음). 스택 등은 `<pre>` 텍스트. CSP `default-src 'self'; script-src 'self'; style-src 'self'; ... frame-ancestors 'none'` — 인라인 스크립트·스타일 없이 빌드 | [화면] CSP 를 건 미리 보기에서 위반 0건 |
| SQL Injection | SQLAlchemy ORM·바인드 매개변수만 씀(문자열 SQL 조립 없음). 검색어의 `%`·`_` 는 이스케이프. 정렬·필터 값은 Literal 로 제한 | [시험] `' OR 1=1 --%_` 검색 → 0건 |
| CORS | 기본 **꺼짐**(같은 출처). `GUARDIAN_CORS_ORIGINS` 에 적은 출처만, 운영에서 `*` 금지(시작 거부) | [시험] |
| 비밀정보 환경 변수 | 모든 키·비밀번호는 `GUARDIAN_*` 환경 변수 / `deploy/.env`(git 제외). 코드·저장소에 기본 비밀번호 없음. `GUARDIAN_ENV=production` 에서 쿠키 Secure 꺼짐·CORS `*`·운영실 http 모드의 빈 비밀 → **시작 거부** | 코드 확인 |
| 민감정보 암호화 | 서비스 자격 증명은 Fernet(MultiFernet, 키 교체 가능), 응답에는 끝 4자리만, 감사 로그에도 값 없음 | [시험] DB 원문에 평문 없음 |
| 감사 로그 | 로그인·잠금·로그아웃·탈취 감지·서비스·자격 증명·계정·설정·운영실 연동 동작. 비밀 키 이름의 값은 `[가림]`. **DB 트리거로 UPDATE·DELETE·TRUNCATE 금지** | [시험] |
| 초기 관리자 | 코드에 기본 계정 없음. `python -m app.cli create-owner` 가 비밀번호를 화면에 보이지 않게 두 번 입력받거나 표준 입력으로 받음. 이미 owner 가 있으면 거절, 이메일·비밀번호 규칙 검사 | [시험] |

## 2. 그 밖의 방어

| 항목 | 내용 |
|---|---|
| 보안 머리글(API) | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy`, `Permissions-Policy`, `CSP: default-src 'none'`, `Cache-Control: no-store` |
| 보안 머리글(화면) | web 컨테이너 nginx 가 모든 location 에 같은 머리글을 넣음(`nginx-security.conf` include — location 의 add_header 가 상속을 끊는 nginx 동작 대응) |
| 요청 크기 | 1 MB, 압축 본문 거부(1단계 O3 압축 폭탄 대응) |
| 입력 검증 오류 | 입력값을 응답에 되돌리지 않음(비밀번호가 응답·로그에 남지 않게) |
| 처리하지 못한 오류 | 내부 내용 없이 "서버 오류" + 요청 ID |
| API 문서 | 운영에서는 `/api/docs`·`openapi.json` 꺼짐 |
| 실제 IP | web 컨테이너 고정 IP(172.30.70.10)에서 온 `X-Real-IP` 만 믿음. 호스트 nginx 는 `$remote_addr` 로 덮어씀 |
| 서버 사이 창구 | Bearer + HMAC-SHA256 서명 + 시각 ±300초 + nonce 재사용 금지 + IP 허용 목록 + 상수 시간 비교(1단계 O1·O2 대응). 관리자 JWT 로는 못 씀 |
| 승인 결과 | 운영실에서 인증번호 재확인을 거치지 않은 결정(`reauthenticated=false`)·만료·이미 처리된 요청은 거절, 모두 감사 로그 |
| 긴급 정지 | 설정 하나로 운영실 이벤트 전송 중지(이후 단계 AI·배포도 이 값을 보게 함) |
| 컨테이너 | 비루트 사용자(uid 10001), `no-new-privileges`, `cap_drop: ALL`, backend·worker·web 루트 파일시스템 읽기 전용, 메모리 제한, 로그 크기 제한. DB·Redis 는 호스트 포트 없음, Redis 비밀번호 |

## 3. 운영실 인증 체계와의 관계

- 운영실의 사람 로그인(휴대폰 인증번호·초대제·owner/member·세션 쿠키)은 **바꾸지 않았다.**
- Guardian 관리자 화면은 요청대로 별도의 JWT 로그인을 쓴다. 두 시스템의 사람 계정은 아직 따로다.
- 운영 단계에서는 **"승인은 운영실에서만"** 원칙으로 위험한 결정을 운영실 쪽 강한 인증(휴대폰 + 재확인)에 맡긴다.
- 나중에 계정을 하나로 합칠지(운영실 로그인으로 Guardian 에 들어오기 등)는 대표가 결정할 사항이다(아래 §5).

## 4. 남은 위험·한계 (숨기지 않음)

| # | 내용 | 대응 |
|---|---|---|
| L1 | 관리자 로그인이 비밀번호 한 가지 요소다(2단계 인증 없음) | 외부 공개 전 호스트 nginx IP 제한 권장. 2단계 인증(TOTP 또는 운영실 휴대폰 인증 연동)은 다음 단계 후보 |
| L2 | DB 소유자 계정은 감사 로그 트리거를 끌 수 있다 | 앱 접속 계정과 소유자 계정 분리(다음 단계) |
| L3 | Redis 비밀번호가 컨테이너 명령줄 인자로 들어가 `ps` 에 보인다(서버 안에서만) | 서버 C 를 Guardian 전용으로 쓰면 영향 작음. 필요하면 redis.conf 파일 방식으로 |
| L4 | `GUARDIAN_DATA_ENCRYPTION_KEYS` 를 잃으면 자격 증명을 복구할 수 없다 | 서버 밖 안전한 곳에 따로 보관(배포 안내에 적음) |
| L5 | 화면 CSP 는 Vite 미리 보기 서버로 확인했다. 컨테이너 nginx 설정은 이 PC 에 nginx·Docker 가 없어 실행해 보지 못했다 | [미검증] 서버 C 첫 배포 때 `curl -I` 로 머리글 확인 |
| L6 | 시험의 Redis 는 fakeredis 이다(Redis 프로토콜 흉내). 실제 Redis 7 의 `requirepass`·영속성은 확인하지 않았다 | [미검증] 배포 때 확인 |
| L7 | 횟수 제한은 고정 창이라 창 경계에서 최대 2배까지 몰릴 수 있다 | 로그인은 계정 잠금이 따로 있어 영향 작음 |
| L8 | 개인정보 2차 가림(오류 원문 → Claude 전송 전)은 아직 없다 | PHASE 3 수집 때 저장 전에 가림. `error_events.masked` 칸 준비됨 |

## 5. 대표가 정할 것 (보안 관련)

| # | 결정 |
|---|---|
| S-1 | 관리자 화면 외부 공개 여부와 방식(IP 제한 / VPN / SSH 터널만) |
| S-2 | 관리자 2단계 인증 방식(TOTP / 운영실 휴대폰 인증 연동) |
| S-3 | Guardian 관리자 계정과 운영실 계정을 합칠지 |
| S-4 | 암호화 키 보관 위치(서버 밖) |
