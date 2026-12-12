# 백업과 복원

## 1. 자동 백업

- **매일 새벽 3시 30분쯤**(최대 10분 늦게) 자동 실행: `mail-backup.timer`
- 보관 위치: `/var/backups/mail-server/<날짜-시각>/` — root 만 접근(700/600), 웹에서 접근 불가
- **14일** 지난 백업은 자동 삭제
- 디스크 여유가 (메일 크기 + 3GB)보다 적으면 백업을 건너뛰고 오류 기록(`journalctl -t mail-backup`)

백업 하나에 들어 있는 것:

| 파일 | 내용 |
|---|---|
| `vmail.tgz` | 세 도메인 모든 가상 계정 메일 (`/var/vmail`) |
| `admin-maildir.tgz` | 기존 admin 메일 (`/home/admin/Maildir`) |
| `config.tgz` | Postfix·Dovecot·OpenDKIM 설정과 **DKIM 개인키**, 계정·별칭 원본(`/etc/mailserver`, 비밀번호는 해시), 관리 도구, Rspamd·Fail2ban 설정, 웹메일 설정·주소록(`/var/lib/snappymail`), Nginx 웹메일 설정, PHP 풀 설정, Let's Encrypt 인증서·갱신 설정, 백업 타이머 |
| `redis-dump.rdb` | 스팸 학습 데이터 |
| `accounts.txt`, `aliases.txt` | 사람이 읽는 계정·별칭 목록 |
| `SHA256SUMS` | 무결성 확인용 |

⚠ `config.tgz` 에는 DKIM 개인키와 인증서 개인키가 들어 있습니다. 서버 밖으로 옮길 때는 암호화해서 보관하세요.

## 2. 자주 쓰는 명령

```
mail-backup                         # 지금 바로 백업
mail-restore list                   # 백업 목록과 크기
systemctl list-timers mail-backup.timer   # 다음 자동 백업 시각
journalctl -t mail-backup --since today   # 백업 기록
cd /var/backups/mail-server/20261112-135207 && sha256sum -c SHA256SUMS   # 무결성 확인
```

보관 기간 바꾸기: `systemctl edit mail-backup.service` 에서
```
[Service]
Environment=KEEP_DAYS=30
```

## 3. 메일 일부 되살리기 (실수로 지운 메일)

지금 메일함을 **덮어쓰지 않고**, 백업 속 메일을 `복원-날짜` 폴더 아래로 추가합니다.
```
mail-restore list
mail-restore mailbox 20261112-135207 contact@diary.ggm.kr
mail-restore mailbox 20261112-135207 admin@udjschool.ggm.kr      # 기존 admin 도 가능
```
웹메일에서 `복원-20261112` 폴더(그 아래 INBOX·Sent 등)를 열어 필요한 메일을 옮기고, 다 쓰면 폴더를 지우면 됩니다.
명령줄로 지우기: `doveadm mailbox delete -u contact@diary.ggm.kr -r -s 복원-20261112`

(2026-11-12 실제 시험: contact@diary 2통, admin 44통 복원 성공 → 시험 폴더 삭제, admin 원본 42통 그대로 확인)

## 4. 전체 복원 (서버 재설치·설정 고장)

1. 백업 풀기(현재 설정을 건드리지 않고 따로 풀어 봄):
   ```
   mail-restore extract 20261112-135207
   ```
   → `/var/backups/mail-server/restore-20261112-135207-시각/` 아래에 원래 경로 그대로 풀림
2. 필요한 패키지 설치(새 서버일 때): postfix dovecot-core dovecot-imapd dovecot-lmtpd dovecot-sieve opendkim opendkim-tools rspamd(공식 저장소) redis-server fail2ban nginx php8.3-fpm(ppa:ondrej/php, 고정 설정 포함)
3. 서비스 멈춤: `systemctl stop postfix dovecot`
4. 풀어 둔 폴더에서 필요한 경로를 원래 자리로 복사(소유자·권한 유지):
   ```
   R=/var/backups/mail-server/restore-...
   cp -a $R/etc/postfix/. /etc/postfix/
   cp -a $R/etc/dovecot/. /etc/dovecot/
   cp -a $R/etc/opendkim/. /etc/opendkim/ && cp -a $R/etc/opendkim.conf /etc/
   cp -a $R/etc/mailserver /etc/ && cp -a $R/usr/local/lib/mailserver /usr/local/lib/
   cp -a $R/var/vmail /var/ ; cp -a $R/home/admin/Maildir /home/admin/
   ```
   (vmail 사용자·그룹은 uid/gid 5000 이어야 함: `groupadd -g 5000 vmail; useradd -u 5000 -g vmail -d /var/vmail -M -s /usr/sbin/nologin vmail`)
5. `mail-sync` → `postfix check` → `systemctl start postfix dovecot` → `systemctl restart opendkim rspamd`
6. 확인: `mail-user-list`, TEST_RESULTS.md 의 시험 몇 가지

## 5. 이번 구축 직전의 원래 상태로 되돌리기

구축 전 백업: `/root/mail-server-backup/20261112-132455/` (Postfix·Dovecot·OpenDKIM·Nginx·Let's Encrypt 설정, admin 메일함, 계정 파일, 그때의 `postconf -n`/`doveconf -n`)
설정 파일마다 바꾸기 전 사본도 남겨 두었습니다: `/etc/postfix/main.cf.pre-multidomain`, `master.cf.pre-multidomain`, `main.cf.pre-rspamd`, `/etc/opendkim.conf.pre-multidomain`, `/etc/dovecot/conf.d/10-auth.conf.pre-multidomain`

되돌리는 순서(메일 데이터는 지우지 않음):
```
cp -a /etc/postfix/main.cf.pre-multidomain /etc/postfix/main.cf
cp -a /etc/postfix/master.cf.pre-multidomain /etc/postfix/master.cf
postfix check && systemctl reload postfix
cp -a /etc/opendkim.conf.pre-multidomain /etc/opendkim.conf && systemctl restart opendkim
cp -a /etc/dovecot/conf.d/10-auth.conf.pre-multidomain /etc/dovecot/conf.d/10-auth.conf
mv /etc/dovecot/conf.d/99-mail-server.conf /root/mail-server/99-mail-server.conf.off
systemctl restart dovecot
```
이렇게 하면 admin 단일 계정 구조로 돌아갑니다. 새 계정들의 메일은 `/var/vmail` 에 그대로 남습니다.
변경 내역 전체: `/root/mail-server/CHANGES.log`, `postconf.diff`, `master.cf.diff`
