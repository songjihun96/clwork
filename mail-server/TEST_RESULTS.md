# 시험 결과 (2026-11-12)

표시: ✅ 실제로 시험해 통과 · ⚠ 일부만 확인/조건부 · ❌ 실패 · ⏸ **아직 시험하지 않음**(이유 기재)
"외부"는 서버 밖의 인터넷(작업 PC, 가정용 회선)에서 서버 공인 IP 로 직접 접속한 시험입니다.

## 1. DNS·네트워크

| 시험 | 결과 | 근거 |
|---|---|---|
| 권한 DNS(ns1·ns2.lrl.kr)에 3개 도메인 MX 없음 | ✅ | `dig +norec MX ... @ns1/ns2.lrl.kr` 빈 응답, 8.8.8.8 도 동일 |
| 3개 도메인 A → 49.50.133.46 | ✅ | ns1·ns2·8.8.8.8 모두 일치 |
| PTR 49.50.133.46 → udjschool.ggm.kr (정·역방향 일치) | ✅ | |
| 외부 → 서버 25번 | ✅ | 인사말 `220 udjschool.ggm.kr ESMTP` |
| 외부 → 587 / 993 | ✅ | |
| 외부 → 465 / 143 | ❌(서버 밖 원인) | 시간 초과. 서버에서는 둘 다 열려 있음 → 네이버 클라우드 ACG 에서 막힘 |
| 서버 → 외부 25번(Gmail·네이버 MX) | ✅ | 두 곳 모두 `220` 인사말 수신 |

## 2. 받기 (Implicit MX, A 레코드로 수신)

| 시험 | 결과 | 근거 |
|---|---|---|
| 외부 → contact@udjschool.ggm.kr | ✅ | 250 접수 → LMTP → `/var/vmail/udjschool.ggm.kr/contact` |
| 외부 → contact@diary.ggm.kr | ✅ | 같은 방식 |
| 외부 → contact@readyhae.ggm.kr | ✅ | 같은 방식 |
| 외부 → 기존 admin@udjschool.ggm.kr | ✅ | 예전과 같이 local 배달 → `/home/admin/Maildir/new` |
| 외부 → postmaster@diary.ggm.kr (별칭) | ✅ | admin 메일함 도착 |
| 없는 주소 거부 | ✅ | `550 5.1.1 User unknown` |
| **Gmail → 각 도메인** | ⏸ | 실제 Gmail 계정에서 보내야 함 — 관리자 시험 필요(아래 6절) |
| **네이버 → 각 도메인** | ⏸ | 실제 네이버 계정에서 보내야 함 — 관리자 시험 필요 |

※ 위 외부 시험은 "Gmail·네이버가 쓰는 방식(MX 없으면 A 로 25번 접속)"과 같은 경로이지만, Gmail·네이버 서버 자체에서 보낸 것은 아닙니다.

## 3. 보내기

| 시험 | 결과 | 근거 |
|---|---|---|
| 587 로그인 발송 diary → readyhae | ✅ | 접수·배달, `DKIM-Signature d=diary.ggm.kr s=mail` 붙음 |
| 587 로그인 발송 udjschool → diary | ✅ | `d=udjschool.ggm.kr` 서명 |
| 웹메일 발송 diary → readyhae (첨부 488KB) | ✅ | 배달, 보낸편지함 저장 |
| 465(SMTPS) | ⚠ | 서버 안에서 인증서·접속 확인. 외부는 ACG 차단 |
| **우리 도메인 → Gmail 실제 도착, 보낸이 표시** | ⏸ | SPF·DMARC·DKIM(diary·readyhae) DNS 등록 전이라 지금 시험하면 결과가 의미 없음. 등록 후 시험 필요 |
| **SPF / DKIM / DMARC PASS (받는 쪽 판정)** | ⏸ | 위와 같음. DNS_RECORDS.txt 적용 후 Gmail "원본 보기"로 확인 |

## 4. 보안

| 시험 | 결과 | 근거 |
|---|---|---|
| 오픈 릴레이 차단(외부, 25번, 로그인 없이 gmail.com 으로) | ✅ | `454 4.7.1 Relay access denied` |
| 587 로그인 없이 릴레이 | ✅ | `554 5.7.1 Client host rejected` |
| 로그인 없이 우리 주소 사칭(외부) | ✅ | `553 5.7.1 Sender address rejected: not logged in` |
| 로그인 계정과 다른 보낸이 | ✅ | `553 ... not owned by user contact@diary.ggm.kr` |
| 암호화 전 로그인(AUTH) 노출 안 함 | ✅ | 587 평문 상태에서 AUTH 미광고 |
| 틀린 비밀번호 | ✅ | SMTP 535, IMAP 거부 |
| TLS: 서버 이름별 맞는 인증서(SNI) 587·465·993 | ✅ | udjschool→udtschool(SAN 포함), diary→diary, readyhae→readyhae |
| root 등 다른 리눅스 계정 메일 로그인 차단 | ✅ | PAM 은 admin 에만 적용(debug 로그로 확인) |
| Fail2ban 감옥 4개 동작, 차단/해제 | ✅ | 시험 IP(192.0.2.77) 차단→iptables 규칙 생성→해제 확인 |
| 실제 반복 실패로 자동 차단되는지 | ⏸ | 일부러 5번 틀리는 시험은 하지 않음(필터 설정 검사 `fail2ban-client -t` 통과) |
| 스팸 표시 → 스팸함 | ✅ | GTUBE(헤더) → `X-Spam: Yes` → Junk 폴더 |
| 스팸 거부 | ✅ | GTUBE(거부) → `554 5.7.1` |
| 사칭(SPF -all·DMARC reject 도메인을 가짜로) 거부 | ✅ | example.org 위장 메일 15.3점 거부 |
| 직원끼리 메일이 스팸함으로 가지 않음 | ✅ | ggm.kr SURBL 문제 수정 후 답장이 받은편지함 도착(-4.1점) |
| 계정별 발송 제한(100/시간) 실제 초과 | ⏸ | 100통 발송 시험은 하지 않음(설정 검사 통과) |
| 메일함 용량 초과 | ✅ | 1MB 로 낮춘 계정에 1.5MB 메일 → `552 Quota exceeded` 반송, 원래 용량으로 되돌림 |

## 5. 사용자·웹메일 (SnappyMail 3.0.1)

웹메일은 아직 DNS(webmail.udjschool.ggm.kr)가 없어서 **서버 안 전용 입구(127.0.0.1:8088)를 SSH 터널로 열어 http 로** 시험했습니다. 시험 전용 계정 mailtest@diary·mailtest@readyhae 사용(시험 후 비밀번호 새로 바꿈).

| 시험 | 결과 |
|---|---|
| 한국어 로그인 화면, 로그인 | ✅ |
| 받은편지함·보낸편지함·임시보관함·스팸·휴지통 자동 생성 | ✅ |
| 개인 서명·보내는 이름 설정, 새 메일에 서명 자동 삽입 | ✅ |
| 메일 작성·보내기 | ✅ |
| 첨부 업로드(488KB) | ✅ |
| 첨부 다운로드 — 원본과 바이트 수 동일(500,033) | ✅ |
| 답장(원문 인용) | ✅ |
| 전달(첨부 포함, Fwd:) | ✅ |
| 검색("첨부파일") | ✅ |
| 폴더 만들기("거래처", 서버에도 생성 확인) | ✅ |
| 주소록(보낸 상대 자동 저장) | ✅ |
| 읽지 않음 표시(서버 플래그 확인) | ✅ |
| 모바일 화면(375px) | ✅ |
| 같은 아이디 다른 도메인 분리 — contact@udjschool 로 전달한 메일이 contact@diary 에는 없음 | ✅ |
| 다른 계정 메일함 접근 불가 — 계정별 폴더 vmail 700, 로그인한 계정 메일함만 열림 | ✅ |
| gmail.com 등 우리 도메인이 아닌 주소로 로그인 | ✅(차단) 도메인 설정을 우리 3개만 남김 |
| https 로 접속 | ✅ | 2026-11-12 webmail.udjschool.ggm.kr 인증서 발급(만료 2027-02-10), 외부에서 https 200·http→https 301·`?admin` 404 확인 |
| **기존 admin 실제 비밀번호 로그인** | ⏸ | 비밀번호를 모름(바꾸지 않음). 인증 경로(admin@… → admin → PAM)는 확인. 관리자 확인 필요 |
| 알려진 작은 문제: 한국어 번역에서 검색창 빈칸 안내가 "연락처를 찾지 못했습니다."로 나옴, 폴더 만들기 창의 이름 칸이 "받은 편지함"으로 표기 | ⚠ SnappyMail 번역 문제(기능 정상) |

## 6. 기존 서비스·데이터 보호

| 시험 | 결과 |
|---|---|
| 기존 admin 메일 42통 모두 그대로(백업 목록과 파일 이름 비교, 없어진 것 0) | ✅ |
| 지금 admin 메일 수 44 = 42 + 수신 시험 2통 | ✅ |
| 기존 웹사이트 7개 응답(udjschool·diary·readyhae·udjcs·univ·workwoori 200, udtschool 301) | ✅ |
| postfix check / doveconf / nginx -t / rspamadm configtest / opendkim -n | ✅ |
| postfix·dovecot·opendkim·rspamd·redis·fail2ban·php8.3-fpm·nginx·백업 타이머 동작 | ✅ |
| 재부팅·OS 업그레이드·기존 패키지 업그레이드 없음 | ✅ (새 패키지만 설치, apt 시뮬레이션으로 확인) |
| 백업 → 복원(contact@diary 2통, admin 44통을 복원 폴더로) → 시험 폴더 정리 | ✅ |
| 인증서 갱신 hook 실행 | ✅ |

## 7. DNS 등록 확인 (2026-11-12)

ns1·ns2.lrl.kr 에서 SPF 3개·DMARC 3개·DKIM 3개·webmail A 모두 조회됨, DKIM 공개키 3개 모두 서버 키와 일치(`opendkim-testkey`: key OK). udjschool 루트의 google-site-verification TXT 는 SPF 로 교체됨(Search Console 인증 상태 확인 필요). 잘못 만든 udjschool.udjschool.ggm.kr TXT 는 삭제됨.

## 8. 관리자가 해야 할 남은 시험

1. Gmail·네이버에서 contact@udjschool / contact@diary / contact@readyhae 로 한 통씩 → 웹메일에서 도착 확인 (스팸함도 확인)
2. 웹메일에서 각 도메인 계정으로 Gmail 주소에 보내기 → Gmail 에서 "원본 보기" → SPF: PASS, DKIM: PASS, DMARC: PASS 확인, 스팸함에 갔는지 확인
3. 네이버 메일로도 같은 시험
4. 기존 admin 비밀번호로 웹메일(`admin@udjschool.ggm.kr`) 로그인
5. 결과를 이 표의 ⏸ 칸에 기록
