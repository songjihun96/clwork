# LMS — 네이버 클라우드 배포 안내 (udlms.ggm.kr)

서버 한 대에 LMS 를 올려 `https://udlms.ggm.kr` 로 공개하는 순서입니다.

```
[방문자] → udlms.ggm.kr / 회사명.udlms.ggm.kr (HTTPS)
         → nginx ┬→ /api        → API(gunicorn, 127.0.0.1:8300) ─┬→ PostgreSQL
                 │                                               └→ /srv/lms/storage (영상·자료)
                 └→ /           → 화면 파일(/srv/lms/frontend/dist)
           워커(lms-worker) : 영상 변환(FFmpeg)·AI 자막/요약·알림 발송·스케줄·DB 백업
```

- 코드 위치는 `/srv/lms`, 실행 계정은 `lms` 입니다. `/root` 아래에 두지 않습니다
  (hs-portal 때처럼 `/root/...` 권한이 잠기면 nginx 가 화면 파일을 못 읽어 500 이 납니다).
- 설치와 업데이트는 같은 명령 하나(`deploy/setup-server.sh`)로 합니다. `.env`·영상·백업·DB 는 건드리지 않습니다.

---

## 0단계 — 서버를 따로 둘지 정하기

**LMS 전용 서버를 새로 만드는 것을 권합니다.** 영상을 올리면 FFmpeg 가 CPU 를 몇 분씩 다 쓰는데,
같은 서버에 있는 UDJ·기록해 사이트까지 느려집니다. 데이터·계정도 완전히 분리됩니다.

기존 hs-portal 서버에 함께 올려도 동작은 합니다(포트 8300·DB `lms`·nginx 사이트 `lms` 가 따로라 겹치지 않음).
그럴 땐 아래 1~3단계를 건너뛰고 4단계부터 하면 됩니다. 워커는 우선순위를 낮춰(`Nice=10`) 두었지만
영상 변환 중에는 다른 사이트 응답이 느려질 수 있습니다.

---

## 1단계 — 서버 만들기 (NCP 콘솔)

1. **Services → Compute → Server → 서버 생성**
2. 이미지 **Ubuntu 22.04**
3. 사양
   | 쓰임 | 권장 |
   |---|---|
   | 영상을 자주 올림(변환 많음) | **4vCPU / 8GB** |
   | 시작·시범 운영 | 2vCPU / 8GB (최소 2vCPU / 4GB) |
4. 인증키(pem) 새로 만들기 → 잘 보관
5. 만들어지면 **공인 IP 신청 → 이 서버에 할당**
6. **관리자 비밀번호 확인**(pem 파일 올리기) → root 비밀번호

## 2단계 — 방화벽(ACG)

Server → ACG → 이 서버의 ACG → 규칙 설정 → **Inbound**

| 프로토콜 | 접근 소스 | 포트 | 용도 |
|---|---|---|---|
| TCP | 내 IP | 22 | SSH |
| TCP | 0.0.0.0/0 | 80 | HTTP(인증서 발급·자동 이동) |
| TCP | 0.0.0.0/0 | 443 | HTTPS |

8300(API)·5432(PostgreSQL)는 **열지 않습니다.** 서버 안에서만 씁니다.

## 3단계 — 영상 저장 공간(권장)

영상은 원본 + 화질별 변환본(360/720/1080p)이 함께 저장돼 금방 커집니다.
1시간짜리 강의 하나가 대략 2~4GB 입니다. 기본 디스크(50GB) 대신 **블록 스토리지를 붙이세요.**

1. 콘솔 **Server → Storage → 스토리지 생성**(SSD, 200GB 이상) → 이 서버에 연결
2. 서버에서(root):
   ```bash
   lsblk                                   # 새 디스크 이름 확인(예: xvdb)
   mkfs.ext4 /dev/xvdb                     # 새 디스크에만! 이름을 꼭 확인
   mkdir -p /srv/lms/storage
   echo "UUID=$(blkid -s UUID -o value /dev/xvdb) /srv/lms/storage ext4 defaults,nofail 0 2" >> /etc/fstab
   mount -a && df -h /srv/lms/storage      # 마운트 확인
   ```

## 4단계 — 도메인(DNS)

`ggm.kr` 을 관리하는 곳(가비아·NCP Global DNS 등)에 레코드 두 개를 넣습니다.

| 타입 | 호스트 | 값 | 용도 |
|---|---|---|---|
| A | `udlms` | 서버 공인 IP | 대표 주소 udlms.ggm.kr |
| A | `*.udlms` | 서버 공인 IP | 기관별 주소 회사명.udlms.ggm.kr |

확인(PC에서): `nslookup udlms.ggm.kr`, `nslookup test.udlms.ggm.kr` → 둘 다 서버 IP 가 나오면 됩니다.

> 지금 쓰는 도메인 관리 화면(lrl.kr)은 `*`(와일드카드)를 받지 않습니다. 그럴 땐 대표 주소(`udlms`)만 먼저 만들고,
> 기관을 추가할 때마다 그 기관 주소(예: `company-a`)를 A 레코드로 하나씩 만듭니다(10단계).

## 5단계 — 배포 파일 만들어 올리기 (PC)

`lms` 폴더에서(PowerShell):
```powershell
backend\.venv\Scripts\python deploy\make_deploy_zip.py
scp lms-deploy.zip root@서버IP:/root/
```
화면(frontend)을 PC에서 빌드해 함께 넣으므로 서버에는 Node.js 가 필요 없습니다.

## 6단계 — 서버 설치

```bash
ssh root@서버IP
rm -rf /tmp/lms-new && unzip -q /root/lms-deploy.zip -d /tmp/lms-new
bash /tmp/lms-new/deploy/setup-server.sh
```

스크립트가 하는 일: 프로그램 설치(Python·nginx·PostgreSQL·FFmpeg·나눔글꼴·certbot) → `/srv/lms` 로 복사 →
DB 와 `backend/.env` 생성(DB 비밀번호·SECRET_KEY 는 무작위로 만들어 `.env` 에만 기록) → 패키지 설치 →
DB 마이그레이션 → 권한 정리 → `lms-api`·`lms-worker` 서비스 등록 → nginx 설정.

마지막에 이렇게 나오면 성공입니다.
```
API 상태: {"ok":true,"db":true,"env":"production"}
권한 확인: drwxr-xr-x lms
```

## 7단계 — HTTPS 켜기

DNS 가 퍼진 뒤(보통 몇 분):
```bash
certbot --nginx -d udlms.ggm.kr
```
이메일을 넣고 안내대로 하면 HTTPS 가 켜지고 http 는 https 로 넘어갑니다. 인증서는 자동 갱신됩니다.

## 8단계 — 플랫폼 관리자 만들기

```bash
cd /srv/lms/backend
sudo -u lms .venv/bin/python -m app.manage create-platform-admin 관리자아이디
```
비밀번호를 두 번 묻습니다(8자 이상, 영문·숫자·기호 중 두 가지 이상). 데모 데이터(`seed-demo`)는 운영에서 실행되지 않습니다.

## 9단계 — 첫 기관 만들고 대표 주소 연결

1. `https://udlms.ggm.kr/platform` → 8단계 계정으로 로그인
2. **기관 → 기관 만들기**: 기관명, 주소(예: `ggm`), 첫 기관 관리자 아이디·비밀번호
3. 방금 만든 기관 **관리 → 도메인**에 `udlms.ggm.kr` 추가
   → 이제 `https://udlms.ggm.kr` 이 이 기관의 홈페이지입니다(로그인 화면이 나옴).
4. 기관 관리자로 로그인 → **관리 → 기관 설정**에서 로고·색·문구, 가입 방식(초대/누구나) 정하기

> 도메인을 등록하지 않은 상태에서 `udlms.ggm.kr` 에 들어가면 "기관을 찾을 수 없습니다"가 나옵니다. 정상입니다.

## 10단계 — 다른 기관 추가하기(회사명.udlms.ggm.kr)

1. 플랫폼 → 기관 만들기 → 주소 `company-a`
   (와일드카드 레코드가 없다면 도메인 관리 화면에서 `company-a` A 레코드 → 서버 IP 를 먼저 만들기)
2. 인증서에 주소 추가(이미 있는 이름을 모두 함께 적어야 합니다 — `certbot certificates` 로 확인):
   ```bash
   certbot --nginx --expand -d udlms.ggm.kr -d company-a.udlms.ggm.kr
   ```
3. `https://company-a.udlms.ggm.kr` 접속 → 그 기관 로그인 화면

기관마다 데이터는 완전히 분리됩니다. 초대 링크·출석 QR 은 각 기관 주소로 만들어집니다.

**기관 자체 도메인**(예: `learn.company.co.kr`)을 쓰려면:
기관 쪽 DNS 에 `CNAME learn → udlms.ggm.kr` → 플랫폼에서 그 기관 도메인에 등록 →
`/etc/nginx/sites-available/lms` 의 `server_name` 줄에 도메인 추가 → `nginx -t && systemctl reload nginx`
→ `certbot --nginx -d learn.company.co.kr`.

## 11단계 — 외부 서비스 연결(필요한 것만)

`/srv/lms/backend/.env` 에 값을 넣고 `systemctl restart lms-api lms-worker`.
값이 없는 연동은 관리 화면 **외부 연동**에서 '연결 대기'로 보이고, 나머지 기능은 그대로 돕니다.

| 기능 | .env 항목 | 비고 |
|---|---|---|
| AI 학습 도우미·요약·문제 생성 | `ANTHROPIC_API_KEY` | 기본 모델 claude-opus-5-5. 기관별 월 한도는 관리 화면에서 |
| AI 자동 자막(음성 인식) | `OPENAI_API_KEY` | Anthropic 은 음성 인식이 없음 |
| 이메일 알림 | `SMTP_HOST` `SMTP_PORT` `SMTP_USER` `SMTP_PASSWORD` `SMTP_FROM` | 관리 → 외부 연동 → '이메일 시험 발송'으로 확인 |
| 문자·알림톡 | `SMS_PROVIDER=solapi` `SMS_API_KEY` `SMS_API_SECRET` `SMS_SENDER` (+ 알림톡 `KAKAO_*`) | 발신번호 등록·알림톡 템플릿 승인 필요 |
| 결제 | `TOSS_SECRET_KEY` `TOSS_CLIENT_KEY` | 먼저 `test_` 키로 시험. 운영에서 모의 결제는 자동으로 꺼짐 |
| 소셜 로그인 | `GOOGLE_*` `KAKAO_*` `NAVER_*` | 리디렉션 주소 `https://udlms.ggm.kr/oauth/google` 등. **지금은 대표 주소 기관에서만 동작** |

## 운영

**새 버전 올리기** — 5·6단계를 그대로 다시 합니다(`setup-server.sh` 가 데이터는 지키고 코드만 바꾸고 마이그레이션까지 합니다).
nginx 설정은 처음 한 번만 깔고 이후엔 그대로 둡니다(certbot 이 넣은 HTTPS 설정을 지키기 위해).

| 하고 싶은 것 | 명령 |
|---|---|
| 상태 | `systemctl status lms-api lms-worker` |
| API 로그 | `journalctl -u lms-api -f` |
| 워커 로그(영상 변환·알림) | `journalctl -u lms-worker -f` |
| 재시작 | `systemctl restart lms-api lms-worker` |
| DB 접속 | `sudo -u postgres psql lms` |
| 디스크 | `df -h /srv/lms/storage` |
| 수동 백업 | 플랫폼 화면 → 백업 → 지금 백업 (또는 `sudo -u postgres pg_dump -Fc lms > lms_$(date +%F).dump`) |

**백업** — 워커가 하루 한 번 DB 를 `/srv/lms/backups` 에 받아 14개를 보관합니다. 같은 서버 안이므로
**NCP 서버 이미지/스토리지 스냅샷**이나 Object Storage 로 서버 밖에도 한 벌 두세요. 영상(`/srv/lms/storage`)은
DB 백업에 들어가지 않으니 블록 스토리지 스냅샷으로 보호합니다. 플랫폼 화면의 '복구 시험'은 최신 백업 목록을 읽어 봅니다.

**서버 상태·로그·점검 모드** — `https://udlms.ggm.kr/platform` → 서버 상태(CPU·메모리·디스크·DB·API 응답·작업 큐·스케줄러),
로그, 점검 모드(켜면 기관 사용자 요청이 '점검 중'으로 막힘).

## 문제 해결

| 증상 | 확인 |
|---|---|
| 502 Bad Gateway | `journalctl -u lms-api -n 50` — 대개 .env 오타 |
| "기관을 찾을 수 없습니다" | 9단계 도메인 등록 / 하위 도메인 주소가 기관 주소와 같은지 |
| 화면이 500 | `stat -c '%A %U' /srv/lms` 가 `drwxr-xr-x lms` 인지(아니면 `chmod 755 /srv/lms`) |
| 영상이 계속 '변환 중' | `journalctl -u lms-worker -n 50`, 관리 → 파일·작업에서 작업 오류 보기 |
| 큰 파일 업로드가 413 | 자료는 100MB, SCORM 은 500MB 까지(.env `MAX_FILE_MB` 와 nginx `client_max_body_size` 함께 조정) |
| PDF 보고서 오류 | `ls /usr/share/fonts/truetype/nanum/NanumGothic.ttf`(fonts-nanum) |

## 공개 전 확인

- [ ] 플랫폼·기관 관리자 비밀번호를 강하게, 공유하지 않기
- [ ] `.env` 의 `APP_ENV=production`, `DEFAULT_TENANT=` (비어 있음)
- [ ] 개인정보처리방침·이용약관 페이지 — **아직 LMS 에 없습니다.** 가입 화면에 요약만 있으니, 공개 전에 기관(운영 주체)
      정보·보호책임자를 담은 방침 페이지를 만들어야 합니다(만들어 드릴 수 있습니다).
- [ ] 이 LMS 가 **PostgreSQL 에서 처음 도는 것**입니다(개발·시험은 SQLite). 6단계 마이그레이션과 첫 기관 생성·영상 업로드·
      시청까지 한 번 직접 해 보고 공개하세요. 행 수준 보안(`DB_ENFORCE_RLS`)은 시험 전이라 끈 채(0)로 둡니다.
