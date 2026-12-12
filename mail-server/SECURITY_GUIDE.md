# 메일 보안 안내

## 1. 지금 적용된 보호 장치

| 위협 | 대책 | 위치 |
|---|---|---|
| 오픈 릴레이(남의 메일을 대신 보내 줌) | 로그인 안 한 접속은 우리 3개 도메인으로만 받음. 외부 주소로는 거부(454 Relay access denied) — 외부에서 직접 시험해 확인 | Postfix `smtpd_relay_restrictions` |
| 우리 주소 사칭(밖에서 `contact@diary.ggm.kr` 인 척) | 로그인 없이 우리 계정 주소를 보낸이로 쓰면 거부(553 not logged in) | `reject_unauthenticated_sender_login_mismatch` |
| 직원끼리 사칭 | 로그인한 계정 주소(와 그 별칭)로만 보낼 수 있음 | 587/465 `reject_sender_login_mismatch` |
| 비밀번호 엿보기 | 587·465·993 모두 TLS 1.2 이상 암호화 필수, 암호화 전에는 로그인 기능 자체를 안 보여 줌 | `smtpd_tls_auth_only`, `ssl_min_protocol` |
| 비밀번호 대입 공격 | 10분 안에 5번 틀리면 그 IP 를 1시간 차단, 하루 여러 번 차단되면 1주일 차단 | Fail2ban: postfix-sasl, dovecot, snappymail, recidive |
| 계정 탈취 후 스팸 발송 | 계정당 **1시간 100통, 하루 300통** 넘으면 잠시 보류(4xx) | Rspamd ratelimit |
| 한 IP 의 과도한 접속 | IP 당 분당 접속 60, 메일 100, 로그인 20 | Postfix anvil |
| 스팸 | Rspamd 점수 6점 이상 → 받은 사람의 **스팸함(Junk)**, 15점 이상 → 거부. 그레이리스팅(지연 수신)은 꺼서 정상 메일이 늦지 않음 | Rspamd + Dovecot sieve |
| 피싱·악성 링크 | Rspamd 의 URL 블랙리스트(SURBL·URIBL 등)·피싱 링크 검사·발신자 SPF/DKIM/DMARC 검사 | Rspamd 기본 모듈 |
| 위험한 첨부파일 | .exe·.scr 등 위험 확장자에 점수 부여(Rspamd mime_types) | Rspamd 기본 |
| 웹메일 관리자 화면 노출 | 관리자 화면 꺼짐 + 웹에서 `?admin` 접근 시 404, 관리자 비밀번호도 무작위로 바꿈 | SnappyMail 설정, Nginx |
| 웹메일로 다른 메일 서버 접속(프록시 악용) | 우리 3개 도메인 외 로그인 불가(gmail 등 기본 도메인 설정 제거) | SnappyMail domains |
| 다른 리눅스 계정으로 메일 로그인 | 메일 로그인에 쓸 수 있는 리눅스 계정은 `admin` 하나로 제한(root 등 불가) | Dovecot `username_filter` |
| 메일 저장소 노출 | `/var/vmail` 은 vmail 전용(700), 웹 폴더와 분리. 웹메일 데이터도 웹 폴더 밖 `/var/lib/snappymail`(700) | |
| 비밀번호 저장 | SHA512-CRYPT(10만 회) 해시로만 저장, 명령줄·로그에 비밀번호가 남지 않음 | mailctl |

## 2. ⚠ 중요: 상위 도메인 ggm.kr 이 피싱 블랙리스트에 올라 있음

2026-11-12 확인: `ggm.kr` 이 **SURBL(유명 URL 블랙리스트)에 "피싱 + 악용"(127.0.0.72)으로 등록**돼 있습니다. 구글 DNS(8.8.8.8)로 조회해도 같습니다.
`udjschool.ggm.kr`, `diary.ggm.kr`, `readyhae.ggm.kr` 은 모두 ggm.kr 아래 주소라서 같이 걸립니다. (ggm.kr 을 같이 쓰는 다른 누군가의 악용 때문으로 보이며, 우리 서버 문제는 아님)

영향:
- 우리 메일을 받는 쪽 서버가 SURBL 을 쓰면(많은 회사·학교 스팸 필터가 씀) **보낸이·본문 링크·Message-ID 에 ggm.kr 이 있다는 이유로 큰 감점** → 스팸함으로 갈 가능성이 높습니다.
- Gmail·네이버는 자체 기준을 써서 영향이 덜할 수 있지만 보장할 수 없습니다(실제 시험 필요 — TEST_RESULTS.md).
- 우리 서버 안에서는 우리 호스트 이름 8개를 예외로 등록하고, 로그인한 직원이 보내는 메일에는 스팸 판정을 하지 않도록 해서 서로 주고받는 메일이 스팸함에 가지 않게 했습니다(`/etc/rspamd/local.d/maps.d/surbl-whitelist.inc.local`, `settings.conf`).

근본 해결(관리자 선택):
1. 회사 소유의 독립 도메인(예: 회사명.kr)을 사서 메일 주소로 쓰기 — 가장 확실
2. ggm.kr 관리자(lrl.kr)에게 SURBL 해제 요청을 부탁하기 — ggm.kr 전체가 대상이라 우리 쪽에서 직접 하기 어려움
3. 현 상태 유지 + 받는 쪽에서 스팸함 확인·"스팸 아님" 표시 안내


## 2-1. Gmail 스팸함 문제 점검 (2026-11-19)

- **원인 1 (고침):** 사이트(준비해 등)가 보내는 메일에 `Message-ID`·`Date` 머리글이 없었음 → Gmail 이 강하게 스팸 처리. 이제 메일 서버가 로그인 발송 메일에 빠진 머리글을 자동으로 붙임(`local_header_rewrite_clients = permit_inet_interfaces, permit_sasl_authenticated`).
- **원인 2 (서버 밖):** 상위 도메인 ggm.kr 의 SURBL 등록(위 2절), 새 도메인이라 발송 평판이 아직 없음.
- **서버 IP 블랙리스트:** Barracuda(b.barracudacentral.org)에 등록됨 — 무료 해제 신청: https://www.barracudacentral.org/rbl/removal-request (관리자가 직접 신청). **2026-11-19 해제 신청 접수, 확인 번호 BBR21795020006-11182-20233** — 접수 즉시 48시간 동안 평판이 '보통'으로 올라가고 그사이 조사 후 결정. UCEPROTECT 2단계는 네이버 클라우드 대역 전체 등록이라 우리가 풀 수 없음(영향 작음). Spamhaus·SpamCop 등은 등록 안 됨.
- **받는 쪽에서 할 일:** Gmail 에서 스팸함의 우리 메일을 열고 "스팸 아님" → 보낸 주소를 연락처에 추가. 여러 번 반복되면 평판이 쌓임.
- **Gmail Postmaster Tools**(https://postmaster.google.com)에 세 도메인을 등록하면 Gmail 이 보는 평판을 볼 수 있음. lrl.kr 은 이름당 TXT 1개만 되므로(루트에 SPF 가 있음) 인증은 CNAME 방식으로.
- **자리표시 메일 주소:** UDJ 학교 일괄 계정은 `@udjschool.kr`(실제로 없는 도메인) 주소를 씀. 이 주소로는 보내지 않고 즉시 거부해 반송 메일이 생기지 않게 함(`/etc/postfix/vmail/recipient_access`).

## 3. 외부 방화벽(네이버 클라우드 ACG) — 서버 밖 조치 필요

| 포트 | 지금 | 필요 여부 |
|---|---|---|
| 25 | 열림 | 필수(메일 받기) |
| 587 | 열림 | 필수(메일 프로그램 보내기) |
| 993 | 열림 | 필수(메일 프로그램 받기) |
| 80/443 | 열림 | 웹메일 |
| **465** | **막힘** | 선택. 일부 프로그램이 465(SSL)만 지원하면 ACG 에서 TCP 465 인바운드 허용 |
| 143 | 막힘 | 불필요(993 사용). 열지 않는 것을 권장 |

## 4. 자주 쓰는 보안 명령

차단된 IP 보기 / 풀기:
```
fail2ban-client status                    # 감옥 목록
fail2ban-client status postfix-sasl       # SMTP 로그인 차단 IP
fail2ban-client status dovecot            # IMAP 로그인 차단 IP
fail2ban-client status snappymail         # 웹메일 로그인 차단 IP
fail2ban-client set dovecot unbanip 1.2.3.4
fail2ban-client unban 1.2.3.4              # 모든 감옥에서 풀기
```
로그인 실패 기록:
```
grep "authentication failed" /var/log/mail.log | tail           # SMTP
grep "auth failed" /var/log/mail.log | tail                     # IMAP
tail /var/lib/snappymail/_data_/_default_/logs/fail2ban/auth-fail.log   # 웹메일
```
스팸 판정 기록: `tail -f /var/log/rspamd/rspamd.log | grep rspamd_task_write_log`
계정이 해킹된 것 같으면: `mail-user-disable 주소` → `mail-user-password 주소 --random` → `mail-user-enable 주소`

발송 제한 값 바꾸기: `/etc/rspamd/local.d/ratelimit.conf` 수정 후 `systemctl reload rspamd`
스팸 기준 바꾸기: `/etc/rspamd/local.d/actions.conf` (add_header = 스팸함 기준, reject = 거부 기준) 수정 후 `systemctl reload rspamd`

SSH 무차별 대입 차단(fail2ban sshd)은 이번 범위가 아니어서 **꺼 두었습니다**. 켜려면 `/etc/fail2ban/jail.d/zz-mail-server.local` 의 `[sshd] enabled = true` 로 바꾸고 `systemctl restart fail2ban`. 관리자 IP 를 `ignoreip` 에 먼저 넣으세요.

## 5. 검토했지만 이번에 넣지 않은 것

- **ClamAV(바이러스 검사)**: 상시 메모리 1GB 이상 사용, 이 서버는 스왑이 없고 웹 서비스가 같이 돌아 위험. 필요하면 메모리 증설 후 `clamav-daemon` + Rspamd antivirus 모듈 연동 권장.
- **Rspamd 관리 웹 화면**: 서버 안(127.0.0.1:11334)에서만 열려 있음. 외부 공개하지 않음.
- **SnappyMail 3.0.1 의 PHP 8.2 요구**: Ubuntu 22.04 기본 PHP 는 8.1 이고, 2.x 최신판(2.38.2)에는 인증 우회→원격 코드 실행 취약점(GHSA-96vj-h5r9-46qw, critical)이 있어 사용 불가. 그래서 `ppa:ondrej/php` 에서 PHP 8.3 을 따로 설치했고, 이 저장소는 우선순위 100 으로 고정해 **기존 패키지는 Ubuntu 것이 유지**되게 했습니다(`/etc/apt/preferences.d/ondrej-php-pin`). php8.3-gd 는 Nginx 가 쓰는 libgd3 를 올려야 해서 설치하지 않았습니다(웹메일 기본 기능에는 불필요).
