# 우리동네소프트 메일 서버 (서버 A, 2026-11-12 구축)

한 대의 서버(49.50.133.46, udt-server)에서 세 도메인의 메일을 따로따로 운영합니다.

| 도메인 | 용도 |
|---|---|
| udjschool.ggm.kr | 우리동네 직업계고 |
| diary.ggm.kr | 기록해 |
| readyhae.ggm.kr | 준비해 |

- 같은 아이디라도 도메인이 다르면 다른 계정·다른 메일함입니다.
- 웹메일 1개(SnappyMail)로 세 도메인 계정 모두 로그인합니다.
- 메일 프로그램·스마트폰(IMAP 993 / SMTP 587)도 됩니다.

## 문서 목록

| 문서 | 내용 |
|---|---|
| **MAIL_ACCOUNT_GUIDE.md** | 계정 만들기·비밀번호·막기·삭제·별칭·용량, 직원 접속 정보 |
| **DNS_RECORDS.txt** | DNS 관리자에게 요청할 SPF·DKIM·DMARC·웹메일 A 레코드 |
| **SECURITY_GUIDE.md** | 보안 장치, 차단 풀기, ⚠ ggm.kr 블랙리스트 문제, 외부 방화벽 |
| **BACKUP_RESTORE.md** | 자동 백업, 메일 되살리기, 전체 복원, 구축 전으로 되돌리기 |
| **TEST_RESULTS.md** | 실제 시험 결과와 아직 안 한 시험 |
| INITIAL_ANALYSIS.md | 구축 전 서버 분석 |
| CHANGES.log, postconf.diff, master.cf.diff | 바꾼 내용 기록(서버의 /root/mail-server 에만) |

## 구조

```
인터넷 ──25──▶ Postfix ─(Rspamd 스팸검사 → OpenDKIM 검증)─┬─▶ Dovecot LMTP ─▶ /var/vmail/<도메인>/<아이디>/Maildir
                                                        └─▶ (admin 만) 기존 방식 ─▶ /home/admin/Maildir
직원 ──587/465(로그인)──▶ Postfix ─(발송량 제한 → OpenDKIM 서명)─▶ 인터넷(서버가 직접 25번으로 배달)
직원 ──993(IMAP)──▶ Dovecot
브라우저 ──https──▶ Nginx ─▶ PHP 8.3-FPM(snappymail) ─▶ SnappyMail ─▶ Dovecot(143, 서버 안) / Postfix(587, 서버 안)
```

| 구성 요소 | 위치 |
|---|---|
| 계정 원본 데이터 | `/etc/mailserver/state.json` (root 600, 비밀번호는 해시) |
| 관리 도구 | `/usr/local/lib/mailserver/mailctl.py`, 명령 `mail-user-*`, `mail-alias-*`, `mail-domain-*`, `mail-sync` (`/usr/local/sbin`) |
| Postfix 표 | `/etc/postfix/vmail/` (domains, mailboxes, aliases, sender_login, sni) — 자동 생성, 직접 수정 금지 |
| Dovecot | `/etc/dovecot/conf.d/99-mail-server.conf`, `auth-mailserver.conf.ext`, 계정 `/etc/dovecot/vmail-users`, `legacy-login` |
| 메일 저장 | `/var/vmail` (vmail uid/gid 5000, 700) |
| DKIM 키 | `/etc/opendkim/keys/<도메인>/mail.private`, 표 `/etc/opendkim/key.table`, `signing.table` |
| 스팸 필터 | Rspamd 4.2.3 (공식 저장소), 설정 `/etc/rspamd/local.d/`, 학습 데이터 redis |
| 웹메일 | 프로그램 `/var/www/snappymail`(root 소유), 데이터 `/var/lib/snappymail`, Nginx `/etc/nginx/sites-available/webmail`, PHP `/etc/php/8.3/fpm/pool.d/snappymail.conf` |
| 백업 | `/var/backups/mail-server`, 매일 03:30 `mail-backup.timer` |
| 관리 작업 기록 | `/var/log/mailserver-admin.log` |
| 비밀 파일(자동 생성 비밀번호, 웹메일 관리자) | `/root/mail-server/secrets/` (root 700) |

## 지금 있는 계정 (2026-11-12)

`mail-user-list` 로 언제든 확인. 처음 만든 것:
- admin@udjschool.ggm.kr (기존 리눅스 계정, 메일 42통 그대로)
- contact@, support@ — 세 도메인에 각각 (비밀번호: `/root/mail-server/secrets/` 파일)
- mailtest@diary.ggm.kr, mailtest@readyhae.ggm.kr — 시험용(200MB). 필요 없으면 `mail-user-disable` 로 막아 두거나 `mail-user-delete`
- 별칭: postmaster@(세 도메인) → admin@udjschool.ggm.kr, root@udjschool.ggm.kr → 서버 root

## 바로 해야 할 일 (서버 밖)

1. ~~DNS 등록~~ — 2026-11-12 완료·확인
2. ~~웹메일 https 켜기~~ — 2026-11-12 완료(https://webmail.udjschool.ggm.kr). 참고용 명령:
   ```
   dig +short A webmail.udjschool.ggm.kr @8.8.8.8          # 49.50.133.46 이 나와야 함
   certbot --nginx -d webmail.udjschool.ggm.kr             # 새 인증서(기존 인증서와 별개)
   sed -i 's/^cookie_default_secure = Off/cookie_default_secure = On/' /var/lib/snappymail/_data_/_default_/configs/application.ini
   nginx -t && systemctl reload nginx
   ```
   그 다음 https://webmail.udjschool.ggm.kr 로 접속
3. **Gmail·네이버로 실제 주고받기 시험** — TEST_RESULTS.md 7절
4. (선택) 네이버 클라우드 ACG 에서 TCP 465 인바운드 허용
5. (권장) ggm.kr 블랙리스트 문제 대응 검토 — SECURITY_GUIDE.md 2절

## PC 메일 프로그램

PC 설치용 "우리동네 메일"(여러 계정 통합 받은편지함·새 메일 알림·답장 문구): 저장소 `udj-mail-desktop/`, 설치 파일 `udj-mail-desktop/dist/UDJMail-Setup-1.0.0.exe`. 서버 설정 변경 없이 IMAP 993 / SMTP 587 로 붙습니다.

## 새 도메인 추가 (나중에 회사 도메인이 생기면)

1. 그 도메인의 A 레코드가 49.50.133.46 인지 확인
2. `mail-domain-add 새도메인.kr` → DKIM 키를 만들고 넣을 DNS 값(SPF·DKIM·DMARC)을 보여 줌
3. 웹메일에 도메인 등록:
   ```
   cd /var/lib/snappymail/_data_/_default_/domains
   cp diary.ggm.kr.json 새도메인.kr.json && chown snappymail:snappymail 새도메인.kr.json && chmod 600 새도메인.kr.json
   ```
4. (서버 이름으로 쓰려면) 그 도메인 인증서를 발급하고 `/etc/postfix/vmail/sni` 에 한 줄 추가 → `postmap -F hash:/etc/postfix/vmail/sni`, Dovecot `99-mail-server.conf` 에 `local_name` 블록 추가
5. `mail-user-add contact@새도메인.kr`

## 웹메일 관리자 화면

평소에는 꺼져 있습니다(직원에게 노출 안 됨). 필요할 때만:
1. `/var/lib/snappymail/_data_/_default_/configs/application.ini` 의 `allow_admin_panel = Off` → `On`
2. Nginx 가 `?admin` 을 막고 있으므로 서버 안에서만 접속: 작업 PC 에서 `ssh -L 18080:127.0.0.1:8088 root@49.50.133.46` 후 브라우저로 `http://127.0.0.1:18080/?admin`
3. 아이디 admin, 비밀번호는 `/root/mail-server/secrets/snappymail-admin.txt`
4. 작업 후 다시 `Off`

## 상태 확인 명령

```
systemctl status postfix dovecot opendkim rspamd fail2ban php8.3-fpm nginx
postfix check; postconf -n; doveconf -n
ss -lntp | grep -E ':(25|465|587|143|993) '
mailq                                       # 보내지 못하고 쌓인 메일
tail -f /var/log/mail.log                   # 메일 기록
```

## 바꾼 설정 요약 (자세한 차이: /root/mail-server/postconf.diff, master.cf.diff, CHANGES.log)

- Postfix: mydestination 에서 udjschool.ggm.kr 제외 → 세 도메인 가상 도메인화, LMTP, 보낸이 확인, 도메인별 인증서(SNI), 메일 크기 10MB→25MB, TLS 1.2 이상(인증 포트), 접속 제한, Rspamd 연결, 465 추가, 587 강화
- Dovecot: LMTP·sieve·quota, 가상 계정(passwd-file) + 기존 admin(PAM) 유지, 도메인별 인증서, TLS 1.2 이상
- OpenDKIM: 단일 도메인 → 도메인별 키 표(기존 udjschool 키 그대로 재사용)
- 새로 설치: dovecot-lmtpd, dovecot-sieve, rspamd(공식 저장소), redis-server, fail2ban, php8.3-fpm 등(ppa:ondrej/php, 우선순위 고정). 기존 패키지 업그레이드 없음
- Nginx: `sites-available/webmail` 새 파일만 추가(기존 사이트 설정 변경 없음)
- certbot: 갱신 후 메일 서버가 새 인증서를 읽게 하는 deploy hook 추가
- 바꾸지 않은 것: 기존 인증서, 기존 웹사이트, DB, 방화벽, admin 계정·비밀번호·홈 디렉터리·SSH, DNS
