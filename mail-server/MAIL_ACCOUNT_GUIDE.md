# 메일 계정 관리 안내 (관리자용)

모든 명령은 서버에 **root 로 접속한 뒤** 입력합니다. (SSH 접속 → `sudo -i` 또는 root 로그인)
명령은 어느 폴더에서 실행해도 됩니다. 비밀번호는 화면에 보이지 않게 입력되고, 서버에는 해시(복원 불가능한 암호화 값)로만 저장됩니다.

## 한눈에 보기

| 하고 싶은 일 | 명령 |
|---|---|
| 계정 만들기 | `mail-user-add contact@diary.ggm.kr` |
| 계정 목록 | `mail-user-list` (도메인별: `mail-user-list diary.ggm.kr`) |
| 비밀번호 바꾸기 | `mail-user-password contact@diary.ggm.kr` |
| 계정 잠시 막기(퇴사·휴직) | `mail-user-disable contact@diary.ggm.kr` |
| 다시 켜기 | `mail-user-enable contact@diary.ggm.kr` |
| 계정 삭제(메일 데이터는 남김) | `mail-user-delete contact@diary.ggm.kr` |
| 메일함 용량 보기/바꾸기 | `mail-user-quota contact@diary.ggm.kr` / `mail-user-quota contact@diary.ggm.kr 2G` |
| 별칭(다른 주소로 받기) 만들기 | `mail-alias-add help@diary.ggm.kr support@diary.ggm.kr` |
| 별칭 지우기 | `mail-alias-delete help@diary.ggm.kr` |
| 별칭 목록 | `mail-alias-list` |
| 관리 도메인 목록 | `mail-domain-list` |

## 1. 계정 만들기

```
mail-user-add contact@diary.ggm.kr
```
1. 비밀번호를 두 번 입력합니다(화면에 안 보임, 10자 이상).
2. 끝. 바로 웹메일·메일 프로그램에서 쓸 수 있습니다. 기본 메일함 용량은 1GB.

비밀번호를 서버가 만들어 주게 하려면:
```
mail-user-add contact@diary.ggm.kr --random
```
→ 비밀번호는 화면에 나오지 않고 `/root/mail-server/secrets/` 안의 파일에 저장됩니다(root 만 열람).
```
cat /root/mail-server/secrets/contact@diary.ggm.kr-날짜-시각.txt
```
직원에게 전달한 뒤에는 그 파일을 지우세요: `shred -u 파일경로`

용량을 정해서 만들기: `mail-user-add sales@readyhae.ggm.kr --quota 5G` (무제한은 `--quota 0`)

- 같은 아이디라도 도메인이 다르면 **완전히 다른 계정**입니다. `contact@diary.ggm.kr` 과 `contact@readyhae.ggm.kr` 은 비밀번호도 메일함도 따로입니다.
- 아이디는 영문 소문자·숫자·점·밑줄·하이픈만 됩니다.

## 2. 비밀번호 바꾸기

```
mail-user-password contact@diary.ggm.kr          (직접 입력)
mail-user-password contact@diary.ggm.kr --random (자동 생성 → 파일 저장)
```
바꾸면 그 계정으로 접속 중이던 메일 프로그램은 끊기고, 새 비밀번호로 다시 로그인해야 합니다.

### ⚠ contact@ 계정은 사이트 메일 발송에도 쓰입니다 (2026-11-12부터)

| 사이트 | 보내는 주소 | 설정 파일(서버) | 서비스 |
|---|---|---|---|
| 우리동네 직업계고 | contact@udjschool.ggm.kr | `/root/hs-portal/backend/.env` | udt-backend |
| 기록해 | contact@diary.ggm.kr | `/root/hs-portal/diary-backend/.env` | diary-backend |
| 준비해 | contact@readyhae.ggm.kr | `/root/hs-portal/readyhae-backend/.env` | readyhae-backend |

문의 답변·비밀번호 재설정·공지 알림 등 사이트가 보내는 메일이 모두 이 주소로 나가고, 받은 사람이 회신하면 이 계정 받은편지함으로 옵니다.

**사이트가 보낸 메일 확인:** 각 contact@ 계정의 **"시스템 발송"** 폴더에 사이트가 보낸 메일 사본이 읽음 상태로 쌓입니다(2026-11-22부터, 웹메일·PC 프로그램에서 보임). 직원이 직접 보낸 메일은 예전처럼 보낸편지함에만 남습니다. 오래된 사본은 폴더에서 지우면 됩니다(계정 용량 1GB 에 포함).
(구조: 서버 공인 IP 49.50.133.46 에서 contact@ 로 로그인해 보낸 메일에만 `contact+sysout@` 숨은 참조를 붙이고, Dovecot `05-sysout.sieve` 가 그 폴더로 분류. 설정 파일 `/etc/postfix/vmail/sysout_clients`, `sysout_sender`)
**contact@ 비밀번호를 바꾸거나 막으면(disable) 사이트 메일이 멈춥니다.** 바꾼 뒤에는 꼭:
```
nano /root/hs-portal/diary-backend/.env        # SMTP_PASSWORD= 줄을 새 비밀번호로
systemctl restart diary-backend                # (UDJ 는 udt-backend, 준비해는 readyhae-backend)
```
계정당 발송 제한(1시간 100통·하루 300통)이 사이트 메일에도 적용됩니다. 공지를 한 번에 수백 명에게 보내게 되면 SECURITY_GUIDE.md 의 발송 제한 값을 먼저 올리세요.

## 3. 계정 막기 / 다시 켜기 (퇴사·휴직·해킹 의심)

```
mail-user-disable contact@diary.ggm.kr
mail-user-enable  contact@diary.ggm.kr
```
막으면:
- 웹메일·메일 프로그램 **로그인 불가**, 메일 **발송 불가**
- 이 주소로 오는 새 메일은 "없는 주소"로 반송
- **받은 메일은 그대로 보존**. 다시 켜면 예전 메일이 다 보입니다.

## 4. 계정 삭제

```
mail-user-delete contact@diary.ggm.kr
```
- 확인을 위해 주소를 한 번 더 입력합니다.
- **메일 데이터는 지우지 않습니다.** `/var/vmail/diary.ggm.kr/contact/` 에 남습니다.
- 같은 주소로 다시 만들면 남아 있던 메일함을 그대로 이어서 씁니다.
- 데이터까지 완전히 지워야 할 때만(되돌릴 수 없음, 먼저 백업 확인):
  ```
  mail-backup                                   # 지우기 직전 백업 한 번 더
  rm -rf /var/vmail/diary.ggm.kr/contact        # 계정을 삭제한 뒤에만
  ```

> 차이 정리: **disable = 잠금(데이터·주소 유지)**, **delete = 계정 제거(데이터는 남김)**, 데이터 삭제는 별도 수동 작업.

## 5. 메일함 용량

```
mail-user-quota contact@diary.ggm.kr        # 지금 쓰는 양 보기
mail-user-quota contact@diary.ggm.kr 3G     # 한도 바꾸기 (500M, 2G, 0=무제한)
```
한도를 넘으면 새 메일이 반송됩니다(10% 여유분까지는 받음). 웹메일 왼쪽 아래에 사용률(%)이 보입니다.

## 6. 별칭 (한 주소로 온 메일을 다른 계정이 받기)

```
mail-alias-add help@diary.ggm.kr support@diary.ggm.kr
mail-alias-add team@readyhae.ggm.kr contact@readyhae.ggm.kr,support@readyhae.ggm.kr   # 여러 명
mail-alias-delete help@diary.ggm.kr                       # 별칭 전체 삭제
mail-alias-delete team@readyhae.ggm.kr support@readyhae.ggm.kr   # 받는 사람 한 명만 빼기
```
별칭을 받는 계정은 웹메일에서 그 별칭 주소로 **보내기**도 할 수 있습니다(설정 → 신원에서 추가).
기본 별칭(지우지 마세요): 세 도메인의 `postmaster@` → `admin@udjschool.ggm.kr`, `root@udjschool.ggm.kr` → 서버 root.

## 7. 기존 admin 계정 (특별 계정)

- `admin@udjschool.ggm.kr` 은 예전부터 있던 **서버 리눅스 계정 admin** 의 메일입니다. 구축 때 옮기지 않고 그대로 두었습니다.
- 메일함: `/home/admin/Maildir` (기존 메일 42통 그대로)
- 로그인 아이디: `admin` 또는 `admin@udjschool.ggm.kr` (둘 다 같은 메일함), 비밀번호: 리눅스 계정 admin 의 비밀번호
- 비밀번호 변경은 `passwd admin` (SSH 비밀번호도 같이 바뀌므로 주의). `mail-user-password` 로는 바꾸지 않습니다.
- `mail-user-disable admin@udjschool.ggm.kr` 는 주소 수신과 `admin@...` 로그인만 막습니다. 아이디 `admin` 로그인까지 막으려면 리눅스 계정을 잠가야 하므로 신중히.

## 8. 직원에게 알려 줄 접속 정보

### 웹메일
- 주소: **https://webmail.udjschool.ggm.kr** (DNS 등록·인증서 발급 후 사용 가능 — README.md 참고)
- 아이디: 전체 이메일 주소(예: `contact@diary.ggm.kr`), 비밀번호: 계정 비밀번호
- 세 도메인 모두 같은 웹메일 주소를 씁니다.

### 메일 프로그램·스마트폰 (Outlook, Thunderbird, iPhone 메일, Gmail 앱 등)

| 항목 | 값 |
|---|---|
| 계정 종류 | IMAP |
| 받는 서버 | `udjschool.ggm.kr` (diary 직원은 `diary.ggm.kr`, 준비해 직원은 `readyhae.ggm.kr` 도 가능) |
| 받는 포트 | **993**, 보안 **SSL/TLS** |
| 보내는 서버 | 받는 서버와 같은 이름 |
| 보내는 포트 | **587**, 보안 **STARTTLS** (465 SSL/TLS 는 외부 방화벽 개방 후 사용 가능) |
| 사용자 이름 | 전체 이메일 주소 |
| 비밀번호 | 계정 비밀번호 (보내는 서버도 같은 정보로 인증) |

143(STARTTLS)은 서버에서는 켜져 있지만 외부 방화벽이 막고 있습니다. 993 을 쓰면 됩니다.

## 9. 문제가 생겼을 때

| 증상 | 확인 |
|---|---|
| 로그인이 안 됨 | `mail-user-list` 에서 상태가 '사용 중'인지. 5번 넘게 틀리면 그 IP 가 1시간 차단됨 → SECURITY_GUIDE.md "차단 풀기" |
| 메일을 못 받음 | `grep 받는주소 /var/log/mail.log | tail` |
| 보내기가 "not owned by user" | 로그인한 계정과 다른 주소로 보내려 함. 별칭이면 `mail-alias-add` 로 연결 |
| 발송이 잠시 보류됨 | 계정당 1시간 100통·하루 300통 제한 (SECURITY_GUIDE.md) |

모든 관리 작업 기록: `/var/log/mailserver-admin.log` (비밀번호는 기록하지 않음)
