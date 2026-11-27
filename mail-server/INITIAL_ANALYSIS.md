# 메일 서버 최초 분석 (2026-11-12 13:20, 변경 전)

서버 A: `udt-server` / Ubuntu 22.04.3 LTS / 공인 IP 49.50.133.46 / 커널 5.15.0-181 / 가동 70일
메모리 7.9GB(가용 5.7GB, 스왑 없음) · CPU 2개 · 디스크 50GB 중 31GB 사용(여유 17GB)

> 개인키·비밀번호는 출력하지 않았다. 이 문서의 모든 값은 서버에서 실제로 확인한 결과다.

## 1. Postfix 3.6.4

| 항목 | 변경 전 값 |
|---|---|
| myhostname / mydomain | udjschool.ggm.kr / udjschool.ggm.kr |
| mydestination | `$myhostname, udjschool.ggm.kr, udt-server, localhost.localdomain, localhost` |
| local_recipient_maps | 기본값(`proxy:unix:passwd.byname $alias_maps`) → 리눅스 계정 이름이 곧 메일 주소 |
| virtual_mailbox_domains / maps / alias_maps | 없음(기본값) |
| virtual_transport | 기본값 virtual (사용 안 함) |
| home_mailbox | `Maildir/` → admin 메일은 `/home/admin/Maildir` |
| SMTP 인증 | Dovecot SASL(`private/auth`), noanonymous, `smtpd_tls_auth_only = yes` |
| TLS | `/etc/letsencrypt/live/udtschool.ggm.kr/` 인증서, `smtpd_tls_security_level = may` |
| Milter | `unix:/opendkim/opendkim.sock` (chroot 기준 → 실제 `/var/spool/postfix/opendkim/opendkim.sock`), postfix 사용자가 opendkim 그룹에 속해 연결 정상 |
| 릴레이 제한 | `permit_mynetworks permit_sasl_authenticated defer_unauth_destination` |
| 587 (master.cf) | submission: TLS 필수, SASL, `permit_sasl_authenticated,reject` |
| 465 | 없음 |
| 메일 큐 | 비어 있음 |
| `postfix check` | 정상 |
| message_size_limit | 10,240,000 (약 10MB) |

메일 로그(약 5주치) 요약: 로컬 배달 10건만 있고 **외부로 발송한 기록은 0건**, SMTP 로그인 실패 0건.
웹 서비스(UDJ·준비해 등)의 알림 메일은 이 Postfix 를 쓰지 않고 **네이버 SMTP(smtp.naver.com:465)** 를 쓴다(백엔드 `.env` 확인, 계정값은 출력하지 않음). → 메일 서버 변경이 웹 서비스 메일 발송에 영향 없음.

## 2. Dovecot 2.3.16

| 항목 | 변경 전 값 |
|---|---|
| protocols | imap 만 (LMTP 미설치: `dovecot-lmtpd` 패키지 없음) |
| passdb / userdb | PAM / passwd → 리눅스 계정 비밀번호로 로그인 |
| mail_location | `maildir:~/Maildir` |
| SSL | `udtschool.ggm.kr` 인증서, ssl = yes |
| 수신 포트 | 143(STARTTLS), 993(IMAPS) |
| 메일 사용자 | 리눅스 계정 `admin`(uid 1001) 1명. `nbpmon`(1000)은 nologin |

admin 메일함: `/home/admin/Maildir` — **메일 42통, 3,000,159바이트(3.0MB)**
(받은편지함 cur 12 + new 27, Sent 3, Trash 0)

## 3. OpenDKIM 2.11.0~beta2

- 서비스 동작 중. 단일 도메인 설정: `Domain udjschool.ggm.kr / Selector mail / KeyFile /etc/opendkim/keys/udjschool.ggm.kr/mail.private`
- SigningTable·KeyTable·TrustedHosts 파일 없음
- 키 파일 권한 opendkim 600 정상. 개인키에서 뽑은 공개키와 DNS `mail._domainkey.udjschool.ggm.kr` 공개키가 **일치**(지문 비교)
- 실제 서명 기록: 로그에 서명 기록 없음(외부 발송이 없었기 때문). 받은 메일 검증만 4건.

## 4. SSL 인증서 (Let's Encrypt)

| 인증서 이름 | SAN | 만료 |
|---|---|---|
| udtschool.ggm.kr | udtschool.ggm.kr, **udjschool.ggm.kr** | 2026-12-19 |
| diary.ggm.kr | diary.ggm.kr | 2026-12-25 |
| readyhae.ggm.kr | readyhae.ggm.kr | 2027-02-09 |
| (그 외) udjcs, univ, workwoori | 각 도메인 | 2026-12-12 ~ 2027-01-05 |

자동 갱신: `certbot.timer`, `certbot-renew.timer` 동작 중. 갱신 후 Postfix/Dovecot 를 다시 읽게 하는 hook 은 **없었음**(→ 추가함).

## 5. DNS (권한 서버 ns1/ns2.lrl.kr 및 8.8.8.8 에서 직접 조회)

| 이름 | A | MX | TXT |
|---|---|---|---|
| udjschool.ggm.kr | 49.50.133.46 | **없음** | google-site-verification 1개 (SPF 없음) |
| diary.ggm.kr | 49.50.133.46 | **없음** | 없음 |
| readyhae.ggm.kr | 49.50.133.46 | **없음** | 없음 |
| mail._domainkey.udjschool.ggm.kr | | | DKIM 공개키 있음 |
| _dmarc.(3개 모두) | | | 없음 |
| webmail.udjschool.ggm.kr | **없음** | | |

- MX 가 없으므로 다른 메일 서버는 SMTP 표준(RFC 5321 5.1절, Implicit MX)에 따라 A 레코드 주소 49.50.133.46 으로 배달한다.
- PTR(역방향): `49.50.133.46 → udjschool.ggm.kr` — 정방향 A 와 일치(FCrDNS 정상).

## 6. 네트워크·방화벽

- UFW 비활성, iptables 규칙 없음(정책 ACCEPT)
- 이 PC(외부)에서 접속 시험: **25·587·993·80·443 열림 / 143·465 차단(시간 초과)** → 서버 밖(네이버 클라우드 ACG)에서 막힘
- 서버 → 외부 25번: gmail-smtp-in.l.google.com, mx1.naver.com 모두 **연결·인사말 수신 성공**(나가는 25번 막혀 있지 않음)
- 사용 중 포트: 22, 25, 80, 443, 587, 143, 993, 111(rpcbind), 127.0.0.1 의 8000·8010·8100·8200·8300·8400(웹 백엔드), 5432(PostgreSQL), 11434(ollama)

## 7. 웹 서버

- Nginx 1.18, sites-enabled: diary, readyhae, udjcs, udt(udtschool+udjschool), univ.ggm.kr, work
- PHP / PHP-FPM: **설치 안 됨**
- conf.d 비어 있음

## 8. 판단과 설계 결정

1. `udjschool.ggm.kr` 가 myhostname 과 같고 mydestination 에 있다. 가상 메일 도메인은 mydestination 에 있으면 안 되므로 **mydestination 에서 udjschool.ggm.kr 을 빼고** 세 도메인을 모두 `virtual_mailbox_domains` 로 옮긴다. myhostname(=HELO 이름)은 PTR·인증서와 맞으므로 그대로 둔다.
2. 기존 admin 은 리눅스 계정 + PAM 인증 + `/home/admin/Maildir`. 비밀번호를 모르는 상태에서 새 저장소로 옮기면 기존 로그인(아이디 `admin`)이 예전 메일함만 보게 되어 사실상 수신이 끊긴다. → **옮기지 않고 그대로 둔다**: `admin@udjschool.ggm.kr` 로 오는 메일은 예전과 똑같이 Postfix local 이 `/home/admin/Maildir` 에 넣고, 로그인도 예전 PAM 그대로. 추가로 `admin@udjschool.ggm.kr` 형태로도 로그인되게(웹메일용) 이름만 연결.
3. 새 계정은 Postfix virtual + Dovecot LMTP, Dovecot passwd-file(SHA512-CRYPT), 저장소 `/var/vmail/<도메인>/<아이디>`, vmail(5000) 전용 사용자.
4. Ubuntu 기본 rspamd 는 2.7(지원 종료) → 공식 rspamd 저장소의 4.2.3 사용. DKIM 서명은 OpenDKIM 만 한다.
5. ClamAV 는 메모리(상시 1GB 이상) 부담과 스왑 없음 때문에 이번에는 넣지 않고, Rspamd 의 위험 첨부파일 확장자 검사로 대신한다.
