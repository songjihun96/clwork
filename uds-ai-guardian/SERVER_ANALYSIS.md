# SERVER_ANALYSIS — 우리동네소프트 운영 서버 분석

- 조사일: 2026-11-30 15:49~15:52 (KST)
- 방법: SSH 읽기 전용 명령만 썼다(`free`, `df`, `ss`, `systemctl cat/show`, `nginx -T`의 일부 줄, `journalctl` 건수 세기, `du`, DB 크기 조회). 설정 파일, 서비스, DB, 방화벽은 하나도 바꾸지 않았다.
- `.env`, 토큰, DB 안 데이터는 열지 않았다. 로그도 **건수만** 세고 내용은 보지 않았다(로그에 개인정보가 들어 있을 수 있어서).
- 표기: **[확인]** = 이번 조사에서 직접 본 것 · **[메모]** = 예전 작업 기록에 있지만 이번에 다시 보지 않은 것 · **[확인 필요]** = 아직 모르는 것

---

## 1. 서버 구성 요약

| 구분 | 서버 A (주 운영) | 서버 B (LMS) |
|---|---|---|
| 주소 | 49.50.133.46 | 49.50.141.64 |
| 클라우드 / 사양 | 네이버 클라우드 `s2-g3a_STANDARD` (KVM) [확인] | 네이버 클라우드 `s2-g3_STANDARD` [확인] |
| CPU | 2 vCPU, AMD EPYC 9454P [확인] | 2 vCPU [확인] |
| 메모리 | 7.8 GiB (사용 1.8 · 남음 5.5) + 스왑 2 GiB(거의 안 씀) [확인] | 7.8 GiB (사용 1.0 · 남음 6.4) [확인] |
| 디스크 | 50 GB 중 35 GB 사용 (**73%**, 남은 공간 13 GB) [확인] | 50 GB 중 6.9 GB 사용 (15%, 남은 공간 41 GB) [확인] |
| 부하 | load 0.01 / 0.03 / 0.01, 88일째 켜져 있음 [확인] | load 0.09, 21일째 켜져 있음 [확인] |
| OS | Ubuntu 22.04.3 LTS, 커널 5.15.0-181 [확인] | Ubuntu 22.04.3 LTS [확인] |
| 주요 서비스 | UDJ · 기록해 · 준비해 · 우리업무 · 대학전형 · 상담 · 운영실 · 메일 서버 · PostgreSQL · Redis · Ollama | udlms(LMS) · 강사잇다(운영 + 개발) · PostgreSQL |

**해석**: 지금은 CPU와 메모리가 넉넉하다(평소 부하가 거의 0). 서버 A에서 가장 빠듯한 자원은 **디스크(73%)**다.

---

## 2. 서버 A — 소프트웨어 버전 [확인]

| 항목 | 버전 |
|---|---|
| Python | 3.10.12 (시스템 기본. 3.11 이상은 없음) |
| Node / npm | v20.20.2 / 10.8.2 |
| git | 2.34.1 (설치돼 있지만 배포 폴더는 git 저장소가 아님, §7) |
| PostgreSQL | 14.20 |
| Redis | 6.0.16 |
| nginx | 1.18.0 (Ubuntu 14.16). HTTP/2 는 CVE 대응으로 꺼 둠 [메모] |
| Docker | **없음** |
| Ollama | 0.32.15, 모델 `qwen3:4b`(2.5 GB, 3달 전 받음). 127.0.0.1:11434 에서 실행 중 |

- Ollama 는 hs-portal·ops·lms·ai-classroom 의 Python 코드에서 쓰는 곳을 찾지 못했다(`11434`·`ollama` 검색 결과 없음). 메모리를 쓰고 있으니 누가 쓰는지 **[확인 필요]**.

---

## 3. 서버 A — 운영 중인 서비스와 포트 [확인]

### 3.1 바깥에 열린 포트 (0.0.0.0)

| 포트 | 프로세스 | 용도 |
|---|---|---|
| 22 | sshd | 관리자 접속 |
| 80 / 443 | nginx | 모든 웹 서비스 입구 |
| 25 / 465 / 587 | postfix | 메일 보내기·받기 |
| 143 / 993 | dovecot | IMAP |
| 111 (TCP/UDP) | rpcbind | **쓸 일이 없어 보임. 바깥에서 닿는지 [확인 필요]** |

### 3.2 서버 안에서만 쓰는 포트 (127.0.0.1)

| 포트 | systemd 서비스 | 실행 방식 | 도메인 |
|---|---|---|---|
| 8000 | `udt-backend` | gunicorn + uvicorn worker 3개, **root** | udjschool.ggm.kr · udtschool.ggm.kr (UDJ) |
| 8010 | `udt-audio` | uvicorn, root (UDJ 코드를 같이 씀) | udjcs.ggm.kr 일부 |
| 8100 | `diary-backend` | gunicorn worker 2개, **root** (AI 작업도 같이 돔 [메모]) | diary.ggm.kr (기록해) |
| 8200 | `univ-backend` | gunicorn, root, `/root/univ-portal` | univ.ggm.kr |
| 8300 | `work-backend` | gunicorn, root (기록해의 venv 를 같이 씀) | workwoori.ggm.kr (우리업무) |
| 8400 | `readyhae-backend` | gunicorn worker 2개, **root** | readyhae.ggm.kr (준비해) |
| 8600 | `ops-hub` | uvicorn worker 1개, **사용자 ops**, MemoryMax 400M, NoNewPrivileges, ProtectSystem=full | ops.ggm.kr (운영실) |
| 8088 | nginx | 웹메일(snappymail, php8.3-fpm) | webmail.udjschool.ggm.kr |
| 5432 | postgresql@14-main | DB | — |
| 6379 | redis-server | 캐시 | — |
| 11332~11334 | rspamd | 스팸 거르기 | — |
| 11434 | ollama | 로컬 LLM | — |

- 세 대상 서비스의 프론트는 nginx 가 `root /root/hs-portal/<frontend>/dist` 정적 파일로 보낸다. `/api` 는 각 포트로 proxy 된다.
- `/root/hs-portal` 권한은 `drwx--x--x`(711)로, 정상이다(예전 700 사고 뒤 지키는 값) [확인].

### 3.3 그 밖의 systemd 서비스·타이머 [확인]

- 관련 서비스: `ops-agent`(운영실 수집기, root, MemoryMax 300M), `nsight-agent`(네이버 클라우드 모니터링 에이전트), `fail2ban`, `unattended-upgrades`, `opendkim`, `rspamd`, `dovecot`, `postfix`, `php8.3-fpm`.
- 타이머: `certbot`/`certbot-renew`, `mail-backup`, `diary-trial-reminders`(기록해 체험 종료 알림), `logrotate`, `apt-daily*`.
- root crontab: `0 4 * * * /root/backup-db.sh`(DB 4개 매일 백업).

### 3.4 DB 크기 [확인]

| DB | 크기 | 서비스 |
|---|---|---|
| udt | 78 MB | UDJ |
| diary | 16 MB | 기록해 |
| univ | 17 MB | 대학전형 |
| readyhae | 11 MB | 준비해 |

DB 는 작다. 복제나 백업을 해도 부담이 크지 않다.

---

## 4. 서버 A — 자원 사용량 [확인]

### 4.1 메모리 (RSS 상위)

| 프로세스 | 메모리 |
|---|---|
| systemd-journald | 248 MB |
| gunicorn worker (UDJ·기록해·준비해·우리업무 등 11개) | 1개당 89~183 MB, 합계 약 1.4 GB |
| uvicorn (udt-audio) | 173 MB |
| postgres (여러 프로세스) | 약 80~120 MB씩 |
| uvicorn (ops-hub) | 86 MB |
| rspamd (3개) | 약 80 MB씩 |

- 남은 메모리는 약 5.5 GiB 이다. **Claude API 만 부르는** 가벼운 Python 서비스(200~400 MB)는 메모리 면에서는 A 에도 들어간다.
- 하지만 로컬 LLM, 빌드, 테스트 실행(npm build, pytest)처럼 순간적으로 무거운 일을 A 에서 하면 운영 서비스와 CPU 2개를 나눠 쓰게 된다.

### 4.2 디스크 — 서버 A 의 가장 큰 제약

| 경로 | 크기 | 비고 |
|---|---|---|
| `/root/deploy-backups` | **16 GB** (128개) | 배포 전 통째 백업 `before-zip-*.tar.gz` 하나가 약 335 MB |
| journald | **3.8 GB** | 보관 한도를 따로 정해 두지 않은 것으로 보임 [확인 필요] |
| `/root/hs-portal` | 1.3 GB | 세 서비스 코드 + dist |
| `/root/backups` | 98 MB | DB 백업(14일 보관) [메모] |
| `/srv/ops` · `/var/lib/ops-hub` | 90 MB · 7 MB | 운영실 |

- 남은 공간은 13 GB 이다. AI Guardian 이 로그 사본, 빌드 결과, 백업을 A 에 쌓으면 운영 디스크를 바로 압박한다.
- 배포 백업과 journald 정리는 이번 단계 범위가 아니다(삭제 금지). 정리할 거리로만 남긴다.

### 4.3 오류 발생 현황 (건수만) [확인]

| 서비스 | 최근 24시간 err 레벨 로그 | 최근 7일 `Traceback` |
|---|---|---|
| udt-backend (UDJ) | 0 | 0 |
| diary-backend (기록해) | 0 | 2 |
| readyhae-backend (준비해) | 0 | 6 |
| ops-hub / nginx / postgresql | 0 / 0 / 0 | — |

- 오늘 nginx access 로그에서 5xx 응답은 9개 사이트 모두 0건이었다(현재 로그 파일만 셈).
- 오류가 적다. 그래서 AI 분석량, 즉 API 비용은 처음에는 작을 것이다. 반대로 **시험할 실제 오류 사례도 적다** → 테스트 환경에서 일부러 오류를 만들어 시험해야 한다.

---

## 5. 서버 B — 구성 [확인]

| 포트 | 서비스 | 도메인 |
|---|---|---|
| 8300 | `lms-api` (gunicorn) + `lms-worker` | udlms.ggm.kr, *.udlms.ggm.kr |
| 8400 | `gangsa-api` | gangsaitda.ggm.kr |
| 8401 | `gangsa-dev-api` | gangsaitda-dev.ggm.kr (**운영 서버 안의 개발 환경 선례**) |
| 5432 | postgresql 14 | — |
| 80/443 | nginx | — |

- Python 3.10.12, git 2.34.1, **Node 없음**, journald 56 MB, ufw 꺼짐, `ops-agent` 실행 중(운영실로 보고).
- 디스크(41 GB 남음)와 메모리(6.4 GiB 남음)가 A 보다 훨씬 넉넉하다.

---

## 6. 네트워크·외부 연결 [확인]

| 확인 | 서버 A | 서버 B |
|---|---|---|
| `https://api.anthropic.com/v1/messages` (키 없이 GET) | 405 응답, 0.04초 → **나가는 연결 가능** | 405 → 가능 |
| `https://api.github.com` | 200 → 가능 | (확인 안 함) |
| IPv6 | 꺼짐 [메모] — nginx 에 `listen [::]` 를 넣으면 `nginx -t` 실패 | [확인 필요] |

- 405 는 "주소에는 닿았지만 GET 방식은 받지 않는다"는 뜻이다. 실제 메시지 호출(POST + 키)은 이번에 하지 않았다.

---

## 7. 배포 상태 [확인]

- `/root/hs-portal`, 그 안의 `backend`·`diary-backend`·`readyhae-backend`, `/srv/ops` 는 모두 **git 저장소가 아니다**. zip 을 올려 풀거나 파일 단위로 복사하는 방식이다.
- 롤백은 `/root/deploy-backups/<작업명>/` 에 바꾸기 전 파일과 DB 덤프를 남기는 관례에 기댄다(128개). 자동 롤백 스크립트는 없다.
- 로컬 저장소: `github.com/songjihun96/clwork`(origin), 지금 브랜치는 `lms-initial`이다. `.github/workflows` 는 **없다**(GitHub Actions 를 쓰지 않음). 최근 배포 상당수가 "미커밋"으로 기록돼 있다 → 운영본과 git 내용이 다를 수 있다.

---

## 8. 보안 관점 관찰 [확인]

| 항목 | 상태 | 의미 |
|---|---|---|
| ufw | 꺼짐 (A·B 모두) | 서버 안 방화벽이 없다. 네이버 클라우드 ACG 로 막고 있는지 **[확인 필요]** |
| fail2ban | 메일용 jail 4개(dovecot, postfix-sasl, recidive, snappymail) | **sshd jail 이 목록에 없다** → SSH 무차별 대입을 막는지 [확인 필요] |
| 앱 포트 | 모두 127.0.0.1 바인딩 | 좋다. nginx 를 거쳐야만 닿는다 |
| 백엔드 실행 계정 | UDJ·기록해·준비해·우리업무·대학전형 모두 **root** | 한 서비스가 뚫리면 서버 전체가 넘어간다. AI 가 코드를 만지는 구조라면 특히 위험하다 |
| 운영실 | 전용 사용자 `ops`, 메모리 제한, 권한 상승 막음 | 새 서비스의 모범 사례 |
| 운영실 DB 파일 | `/var/lib/ops-hub/ops.db` 권한 644 (누구나 읽기) | 서버 안 다른 계정이 읽을 수 있다. 640/600 권장(이번엔 안 바꿈) |
| SSH | root 키 로그인 (clwork-deploy 키) [메모] | AI 배포 에이전트에 이 키를 주면 안 된다 |
| rpcbind 111 | 0.0.0.0 | 쓰지 않으면 끄는 것이 좋다(이번엔 안 바꿈) |

---

## 9. AI Guardian 관점 결론

1. **서버 A 에 중앙 AI 서버를 두는 것은 권하지 않는다.** 디스크가 73% 찼고, 세 대상 서비스와 DB, 메일이 모두 A 에 있다. 감시하는 쪽과 감시받는 쪽이 같은 서버에 있으면, A 가 죽을 때 Guardian 도 같이 죽는다.
2. **서버 A 에 둘 것은 가벼운 수집 에이전트뿐이다.** 운영실 `ops-agent` 가 이미 서비스 상태, 헬스체크, nginx 로그, 백업을 60초·600초 주기로 모은다. 새로 깔기보다 이 수집기를 넓히는 편이 영향이 가장 작다.
3. **중앙 서버 후보**: (가) 새 네이버 클라우드 소형 서버(권장. 운영과 완전히 분리) 또는 (나) 서버 B(디스크·메모리 여유. 단 LMS 운영과 같이 산다). 자세한 비교는 IMPLEMENTATION_PLAN.md.
4. Claude API 는 두 서버 모두에서 나가는 연결로 닿는다. 서버 Python 이 3.10 이므로 `anthropic` SDK 버전 호환은 설치 때 확인해야 한다 **[확인 필요]**.

## 10. 확인이 필요한 사항 목록

| # | 내용 | 확인 방법 |
|---|---|---|
| S1 | 네이버 클라우드 ACG(바깥 방화벽) 규칙: 22·111·IMAP 이 어디까지 열려 있는지 | 네이버 클라우드 콘솔(대표가 확인) |
| S2 | fail2ban 에 sshd 보호가 없는 이유 | `fail2ban-client status sshd`, jail.local |
| S3 | Ollama(qwen3:4b)를 누가 쓰는지 | 다른 프로젝트·크론 확인, 대표에게 질문 |
| S4 | journald 보관 한도 | `/etc/systemd/journald.conf` |
| S5 | `/root/deploy-backups` 16 GB 정리 기준 | 대표 결정 |
| S6 | 서버 B 의 IPv6·nginx 세부 | 다음 조사 |
| S7 | 서버 밖 백업 사본: 강사잇다만 A 의 `offsite` 계정에 있고, A 의 DB 백업은 서버 밖 사본이 없음 [메모] | 백업 정책 정리 때 |
| S8 | 서버 Python 3.10 에서 최신 `anthropic` SDK 설치 가능 여부 — 문서상 1.x 는 Python 3.10 이상을 요구하므로 3.10 은 하한선에 딱 맞다. 실제 설치는 안 해 봄 | 테스트 서버에서 설치 시험 |
