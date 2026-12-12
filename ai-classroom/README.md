# AI 수업 관제 플랫폼 (MVP)

교사가 한 화면에서 학생들의 수업 참여 상태와 PC 화면을 실시간으로 보고, 학생 질문에 답하고, 학생이 플랫폼 안에서
Claude·GPT 로 AI 실습을 하도록 돕는 교육용 SaaS.

- **독립 서비스**다. hs-portal(우리동네 직업계고·기록해·준비해)이나 `clwork/lms` 와 계정·DB·배포를 공유하지 않고, 학생 기록 데이터와 연결하지 않는다.
- 학생은 별도 프로그램 설치 없이 Chrome·Edge 로 접속한다. 화면 공유는 **학생이 직접 고르고 승인해야만** 시작되며, 공유 중임이 학생 화면에 계속 표시되고 언제든 끌 수 있다. 녹화·저장하지 않는다.
- 카메라·마이크·키 입력 기록·학생 파일 수집 기능은 만들지 않았다.

화면 예시: `docs/screenshots/` (교사 관제실 12명 실시간 화면, 확대 보기, 학생 실습 화면, 관리자 화면, 다크 모드, 모바일)

---

## 1. 구현 완료 기능과 검증 방법

| 영역 | 내용 | 검증 |
|---|---|---|
| 인증 | 아이디·비밀번호 로그인(httpOnly 쿠키 JWT), CSRF 이중 제출 토큰, Argon2 해시, 계정별 실패 5회 잠금(10분), IP·계정별 요청 수 제한, 비밀번호 변경 시 다른 기기 로그인 무효, 첫 로그인 비밀번호 변경 강제 | pytest |
| 권한 | 최고 관리자·학교 관리자·교사·학생 4역할을 **서버에서** 검사. 수업은 만든 교사(owner)·보조 교사(assistant) 구분 | pytest(역할별 거부 시험) |
| 학교 격리 | 모든 조회를 사용자 school_id 로 묶음. 다른 학교 수업 코드·학생·파일·대화는 '없음'(404)으로 답해 존재도 드러내지 않음 | pytest |
| 최고 관리자 | 학교 등록(체험 이용권·학교 관리자 계정 동시 발급), 비활성화·영구 삭제(학교 코드 재입력), 라이선스(체험·학교·기간제, 기간·교사/학생 수·기능·월 AI 예산, 갱신·종료), AI 제공자 켜기/끄기·모델 가격 수정, 사용량·비용(학교·제공자·모델·일별·월 예상), 오류·장애, 최고 관리자 계정, 감사 기록 | pytest + 화면 캡처 |
| 학교 관리자 | 교사·학생 계정(단건·여러 명 붙여넣기, 임시 비밀번호, 초기화, 중지, 개인 데이터 포함 삭제), 학급·명단, AI·개인정보 정책(학교 AI 사용, 허용 모델, 교사 대화 열람 허용, 개인정보 경고/차단, 금지어, 대화·질문 보존 기간, 학생 안내문), 사용량(교사·모델·일별), 수업 운영 현황, 감사·안전 기록 | pytest + 화면 캡처 |
| 수업 | 생성(학급 명단·개별 학생·보조 교사·입장 정책·화면 공유 정책·AI 설정·실습 과제·템플릿), 시작, 참여 코드(8자, 약 40비트, 만료 시각, 재발급 시 이전 코드 무효), 승인 대기·승인·거절·내보내기, 종료(전원 퇴장·공유 종료·코드·실시간 접속권 폐기·통계 생성), 예정 종료 1시간 지나면 자동 종료, 템플릿 저장·재사용 | pytest + 브라우저 종단 시험 |
| 실시간 관제 | WebSocket(30초 1회용 티켓) 접속 상태, 화면 공유 상태, AI 사용 중 표시, 최근 활동, 탭 이탈 표시(이 플랫폼 탭만), 학생별 카드 그리드, 필터, 카드 크기 조절, 입장 승인 알림, 질문·안전 알림 | 브라우저 종단 시험 |
| 화면 공유 | `getDisplayMedia` + WebRTC(학생→교사 P2P, TURN 릴레이 지원), WebSocket 신호 중계, **화면에 보이는 카드만 구독**·안 보이면 해제, 썸네일 640px·4fps / 확대 1920px·15fps 동적 전환, 끊김 감지·자동 재접속·공유 자동 복구, 연결 품질(fps·해상도·지연·손실·릴레이 여부) 표시, 권한 거부·미지원 브라우저 안내, 교사의 공유 요청 보내기 | **학생 20명 동시 공유 실측**(아래 2절) |
| 질문 | 학생→담당 교사 1:1 질문 스레드(학생끼리 대화 없음), 미답변/확인 중/답변 완료, 미답변 필터, 실시간 알림, 학생 새 답변 표시 | pytest + 종단 시험 |
| 공지·과제 | 전체·개별 공지(링크), 실습 과제(마크다운 설명·단계·링크·첨부 파일·개별 배정·숨김), 학생 화면 즉시 반영 | pytest + 종단 시험 |
| AI 실습 | 학생 브라우저는 제공자를 직접 부르지 않고 백엔드가 스트리밍(SSE) 중계. Provider Adapter(Anthropic 공식 SDK / OpenAI 공식 SDK Responses API / Mock). 모델 선택(최고 관리자 ∩ 학교 ∩ 수업 허용), 대화 목록·새 대화·삭제, 코드 블록·복사, 답변 멈춤 | pytest, 어댑터는 SDK + 모의 HTTP 응답으로 시험, 화면은 Mock 으로 종단 시험 |
| AI 한도 | 수업 AI 일시 중지/재개, 학생별 중지/재개·질문 추가 허용, 학생별 질문 수·토큰, 답변 최대 길이, 입력 글자 수, 수업 예산(USD), 학교 월 예산, 라이선스 기능, 동시 요청 1건, 분당 12회 — **모두 서버에서 검사** | pytest |
| 사용량 기록 | 요청마다 학교·학급·수업·학생·제공자·모델·시작 시각·입력/출력 토큰·추정 비용·성공 여부·오류 코드·지연 시간. 비용 = 모델 표의 100만 토큰당 단가 × 토큰(가격은 DB, 관리자 화면에서 수정) | pytest |
| 안전 | 유해 요청 범주(자해·무기·약물·성적 내용·타인 해킹·폭력·부정행위·학교 금지어) 차단과 교사 알림, 자해 표현엔 109·1388 안내, 개인정보(주민번호·카드·전화·이메일·비밀번호·API 키) 경고→가리고 보내기(또는 학교 정책으로 차단), AI 답변 출력 검사·중단, 미성년자용 시스템 지침 + 교사 수업 지침, 제공자 거절 처리, 안전 기록 | pytest |
| 개인정보 | 수업 입장 시 화면 공유·AI 기록 안내 확인(버전 관리, 정책 바뀌면 재확인), 교사 대화 열람은 학교 정책+학생 확인 후에만 가능하고 열람마다 감사 기록, 학교별 보존 기간 지나면 대화 본문 자동 삭제(사용량은 본문 없이 유지), 계정 삭제 시 개인 데이터 삭제, 학생 식별값은 해시로만 제공자에 전달(OpenAI `store=false`) | pytest |
| 운영 | 감사 기록, 서버 오류(500)·AI 실패·WebSocket 오류 기록, 접속 환경 점검 페이지(HTTPS·API·WebSocket·STUN·TURN·화면 공유 지원), 라이트/다크 모드, 태블릿·모바일 배치 | 화면 캡처 |

## 2. 실제로 돌려 본 시험

| 시험 | 결과 |
|---|---|
| `backend/tests` (pytest) | **72개 통과** (2차: 업로드 검사 6·배포 흐름 9·이용권 1 포함) — 인증·잠금·CSRF, 역할별 거부, 학교 격리, 수업 코드·만료·재발급·승인·내보내기·종료, WebSocket 티켓 위조·재사용·다른 수업·종료 후 거부, 신호 중계 규칙(학생↔학생 차단), 질문·공지 실시간, AI 스트리밍·사용량·비용·질문/토큰/예산 한도·중지·모델 제한·안전·개인정보 가림·출력 중단·제공자 오류, 교사 대화 열람 정책·감사, **API 키 비노출**, 라이선스 만료, 보존 기간 삭제, 파일 권한, 통계 |
| Claude·GPT 어댑터 | 공식 SDK 그대로, 네트워크만 제공자 형식의 SSE 응답으로 바꿔 시험(요청 본문·스트리밍 텍스트·토큰·오류 변환) — 통과 |
| 브라우저 종단 시험 `tools/e2e_screen_share.py --students 20` | **21/21 통과** (헤드리스 Edge, 가짜 화면 캡처). 학생 20명이 화면에서 코드 입장→안내 확인→'화면 공유 시작' 클릭→교사 화면에 영상 20개 실제 재생, 썸네일 640px·4fps, 확대 1920×1080, 질문↔답변·공지 실시간, AI 스트리밍·코드 복사, 공유 중지 즉시 반영·재개, **네트워크 끊김 27초 만에 '접속 끊김' 표시→복구 시 자동 재접속·공유 복구**, 화면 밖 카드 연결 해제, 권한 거부 안내, 수업 종료 시 학생 공유 자동 중지·통계 |

| 브라우저 종단 시험 `tools/e2e_deploy.py --students 20` | **15/15 통과** (헤드리스 Edge). 학생 20명이 화면에서 프로젝트를 만들고 **동시에** ZIP·폴더를 올림 → 12.8초 만에 20개 모두 배포 완료, 주소 20개 모두 다르고 각자 자기 사이트 표시, React 모양 사이트 JS 실행, 학생 사이트에서 관제 툴 쿠키 안 보임, 한 학생 재배포는 그 사이트만 바뀜, 빌드 전 원본·API 키 포함 업로드는 쉬운 안내와 함께 차단(기존 사이트 유지), 교사 갤러리 미리보기, 수정 요청이 학생 화면에 실시간 표시, 교사 삭제 후 주소 404·제출 기록 유지 |

시험 중 고친 실제 문제: 첫 질문 때 대화가 사라지던 문제, 동시 입장 때 참여자 목록이 옛 응답으로 덮이던 문제, 끊긴 연결 정리 중
교사 알림이 빠지던 문제(취소된 작업 안의 await), 겉으로만 열린 WebSocket(좀비 연결) 자동 재연결, 컴퓨터실 공용 IP 에서
한 반 전체 로그인이 막히던 IP 한도(5분 30회→300회, 계정별 한도·잠금은 유지).

## 3. 구현하지 않았거나 검증하지 못한 것 (사실대로)

- **Claude 실제 호출은 확인했다(2026-11-20)** — `tools/ai_live_check.py` 로 Opus 5.5·Sonnet 5.5·Haiku 5.5 각 1회 성공, 학생 화면에서 Haiku 로 연속 질문 3회(스트리밍·교사 지침 반영·프롬프트 캐시 쓰기/읽기·비용 기록) 성공. **OpenAI 는 시험하지 못했다** — API 키가 없다(ChatGPT 무료 계정은 API 로 쓸 수 없음). OpenAI 모델명(`gpt-5`, `gpt-5-mini`)과 가격도 확인하지 못해 관리자 화면에 '가격 확인 필요'로 표시된다. Claude 는 `effort: low` 와 서버 측 fallback(`server-side-fallback-2026-07-01`, `fallbacks: "default"`)을 기본으로 켰다.
- **PostgreSQL 실서버 미시험** — 개발·시험은 SQLite. 스키마는 Alembic `0001` 하나이며 PostgreSQL(asyncpg)용 주소만 바꾸면 되도록 만들었지만 실제 적용은 해 보지 않았다.
- **TURN(coturn) 미시험** — 자격 증명 발급 코드는 있으나 실제 coturn 서버로 릴레이를 확인하지 않았다. 학교 방화벽이 UDP 를 막으면 TURN 없이는 화면이 안 보인다.
- **실제 학교 컴퓨터실·여러 PC 시험 미실시** — 20명 시험은 PC 한 대에서 브라우저 21개로 했다(그때 CPU 88~99%). 실제 교실에서 학생 PC 각각·학교망 대역폭으로 다시 확인해야 한다(아래 6절).
- **HTTPS 배포 미실시** — 배포 파일만 있다. 서버에 올리지 않았다.
- **유해 콘텐츠 필터는 규칙 기반**이다. 모든 위험을 막지 못한다. 제공자 자체 안전 장치와 교사 지도에 기대는 보조 장치다. 제공자 모더레이션 API 연동은 하지 않았다.
- **각 제공자의 교육용·미성년자 이용 정책·API 약관 검토는 운영 전에 사람이 해야 한다.** 개인 계정 약관과 API 약관은 다르다. 개인정보 처리·미성년자(법정대리인) 동의는 학교 파일럿 전 법률·학교 정책 검토가 필요하다.
- 화면 녹화(별도 권한·정책 필요), 별도 관제 에이전트, OS 원격 잠금, 다른 프로그램 실행 확인은 범위 밖이다(브라우저로는 할 수 없거나, 해서는 안 된다).
- 결제·구독 청구(`subscriptions`)는 만들지 않았다. 라이선스는 최고 관리자가 직접 발급한다.
- 브라우저 알림(Notification API)·이메일 알림 없음. 화면 안 알림만 있다.
- 한 학생은 한 학교에만 속한다(`school_members` 다대다 표 대신 `users.school_id`).

## 3-1. AI 비용 절감 설정

- **기본 모델 = 허용된 모델 중 가장 저렴한 모델.** 교사가 기본 모델을 고르지 않으면 단가(입력+출력)가 가장 낮은 모델을 쓴다. Claude 키가 있으면 Claude Haiku 5.5(입력 0.1달러·출력 0.5달러/100만 토큰). 교사가 수업 설정에서 Sonnet·Opus 를 기본으로 바꿀 수 있다.
- **프롬프트 캐싱.** Claude 요청에 자동 캐싱(`cache_control: ephemeral`, 5분 유지)을 켰다. 시스템 지침·이전 대화를 캐시에 쓰고, 다음 질문에서 싼 값으로 다시 읽는다(Opus·Sonnet 5.5 는 입력가의 0.05배). 앞부분이 512토큰보다 짧은 첫 질문은 캐시되지 않는다. 쓰기는 입력가의 1.25배라, 같은 학생이 5분 안에 다시 묻지 않으면 오히려 25% 더 든다.
- 이전 대화는 10개 단위로만 잘라 내 앞부분이 매 질문마다 바뀌지 않게 했다(한 개씩 밀어내면 캐시가 매번 깨진다).
- 사용량에 캐시 쓰기·읽기 토큰을 따로 기록하고 모델별 캐시 단가(관리자 화면에서 수정, 비우면 쓰기 1.25배·읽기 0.1배)로 비용을 계산한다. 최고 관리자 '사용량·비용' 화면에 캐시로 아낀 금액이 나온다. 학생별 토큰 한도에는 캐시 입력도 포함된다.
- 실측(Haiku 5.5, 학생 1명 연속 질문 3회): 입력 498 → 캐시 쓰기 1,187 → 캐시 읽기 1,187, 합계 약 0.0011달러(약 1.6원).
- OpenAI 는 1,024토큰 이상 반복되는 앞부분을 자동으로 캐시하므로 읽은 토큰만 따로 기록한다.

## 3-2. 실험 기능: 어려운 질문만 Opus 에게 자문 (Anthropic advisor 도구, 베타)

교사가 수업 설정에서 '어려운 질문은 더 똑똑한 모델에게 자문'에 Claude Opus 5.5(또는 Sonnet 5.5)를 고르면, 학생이 Haiku·Sonnet 으로 물을 때
모델이 스스로 어렵다고 판단한 질문에서만 자문 모델의 조언을 1번(`max_uses: 1`, 자문 출력 최대 1,024토큰) 받아 답한다.
학생 화면에는 "어려운 질문이라 Claude Opus 5.5에게 확인하고 있어요…"가 뜬다.

- 짝 규칙: 답하는 모델 Haiku 5.5 → 자문 Opus·Sonnet 5.5, Sonnet 5.5 → 자문 Opus 5.5. 맞지 않거나 자문 모델 키가 없으면 자문 없이 답한다.
- **비용 기록 주의:** 자문 모델 사용량은 응답의 기본 `usage` 에 포함되지 않고 `usage.iterations` 의 `advisor_message` 로만 온다(실측 확인). 이 플랫폼은 그것을 자문 모델 단가로 별도 행(`ai_usage_logs.kind = 'advisor'`)에 기록한다. 질문 수에는 세지 않지만 토큰·예산에는 포함된다.
- 자문 내용은 암호화되어 와서(Opus 5.5) 교사도 볼 수 없다. 학생에게 보이는 것은 Haiku 의 최종 답뿐이다.
- 자문 여부는 모델이 판단한다. 같은 어려운 질문에서도 자문하지 않은 경우가 있었다(실측 2회 중 1회).

실측(2026-11-20, 같은 수업 지침, 학생 화면에서 실제 호출):

| | 쉬운 질문(print 설명) | 어려운 질문(재귀 오류 + 개선 방법 비교) |
|---|---|---|
| Haiku + Opus 자문 | 0.0005달러, 4.9초(자문 안 함) | 0.0356달러(Haiku 0.0011 + Opus 0.0340), 19.8초(자문 1회) |
| Opus 단독 | 0.0172달러, 7.7초 | 0.0364달러, 15.6초 |

→ 아끼는 돈은 **쉬운 질문**에서 나온다(약 34분의 1). 어려운 질문은 Opus 단독과 비용이 비슷하고 4초쯤 더 걸린다.
예: 학생 20명 × 질문 30개, 그중 10%가 어렵다면 대략 Haiku+자문 2.4달러, Opus 단독 11달러, Haiku 단독 0.5달러(답 품질 차이는 측정하지 않음).
자문을 받은 답은 길어지는 경향이 있어 답변 상한(기본 1,500토큰)에서 끊길 수 있다 — 끊기면 학생에게 "'계속'이라고 보내세요" 안내가 뜬다.

## 3-3. 학생 프로젝트 임시 배포 (2차 확장)

학생은 자기 PC 에서 Claude Code·VS Code 로 웹사이트를 만들고(관제 툴이 개발 도구를 대신하지 않음), 실습 화면의 **프로젝트** 탭에서
결과물 폴더(dist·build 등)나 ZIP 을 직접 골라 올린다 → 서버가 검사 → 대기열 → 배포 → 학생별 무작위 주소 발급. 교사는 관제실의
**프로젝트·결과물** 버튼으로 갤러리(사이트 미리보기)·목록·제출 검토·보관 연장·삭제·추가 배포 허용·라이선스 현황을 본다.

**배포 인프라 선택(공식 문서 확인, 2026-11-20):**
- Cloudflare Pages: 계정당 프로젝트 100개, 배포 보존 최소 30일(더 짧게 설정 불가), Direct Upload 는 Wrangler·드래그만 문서화되어 REST 만으로 파일을 올리는 절차가 문서에 없음 → 학생별 독립 배포·짧은 만료에 부적합.
- **선택: R2(파일 저장, S3 호환 API) + Worker 1개(와일드카드 라우트 `*.미리보기도메인/*`)**. 사이트마다 `site_id/v<판>/` 에 파일, `site_id/_meta.json` 에 현재 판·만료 시각. 새 판을 다 올린 뒤 _meta 를 바꾸고 옛 판을 지우므로 다시 배포해도 깨지지 않고 다른 학생 사이트와 겹치지 않는다. R2 무료 구간 10GB·쓰기 100만·읽기 1,000만/월, Workers 무료 10만 요청/일(계정 전체).
- 개발·시험은 `LocalProvider` + `app.preview_server`(별도 포트 8590, `http://<site>.preview.localhost:8590`). 같은 규칙.
- 제공자 교체: `app/deploy/providers.py` 의 `DeployProvider` 를 상속해 추가.

**주소·보안:** 주소는 16자 무작위(`secrets.token_hex(8)`), 이름·학번 없음. 학생 사이트는 운영 서비스와 **다른 도메인**의 서브도메인(사이트마다 다른 origin)에서 열려 관제 툴 쿠키·저장소에 닿지 않는다(종단 시험에서 확인). 교사·학생 화면의 미리보기는 sandbox iframe, CSP `frame-src` 는 미리보기 도메인만 허용.
**공개 범위: 배포 사이트는 주소를 아는 누구나 볼 수 있다.** 교사 전용 비공개 배포(Cloudflare Access 등 실제 인증)는 아직 없다.

**업로드 검사(`app/deploy/validate.py`):** ZIP 경로 탐색(`../`, 절대 경로)·심볼릭 링크·압축 폭탄 차단, `.git`·`node_modules`·`.env`·키 파일·서버 코드·실행 파일 제외, 정적 웹 형식만 허용, 파일 수·파일 크기(25MB)·전체 용량 제한, index.html 위치로 결과물 폴더 자동 선택, 빌드 전 원본(package.json 만, `src/main.tsx` 를 부르는 index.html)이면 `npm run build` 안내, API 키·개인 키·주민등록번호가 보이면 배포 차단(학교 정책으로 경고만으로 바꿀 수 있음), 전화번호·이메일은 경고. 학생 코드는 서버에서 실행하지 않는다.

**한도·만료:** 학교 정책(보관 1·3·7·14·30일, 기본 7일 / 프로젝트 최대 용량·파일 수 / 학생 하루 배포 횟수 / 수업당 학생 프로젝트 수 / 학교 전체 저장 용량 / 비밀 정보 차단), 수업 설정(수업 전체 프로젝트 수), 교사의 학생별 추가 배포 허용. 만료 24시간 전 학생·교사 화면 알림(접속 중일 때)과 '만료 예정' 표시, 만료 시각이 지나면 Worker·미리보기 서버가 즉시 410 화면 → 백그라운드 작업이 저장소에서 삭제(실패 시 최대 5회 재시도, 끝내 실패하면 최고 관리자 '오류·장애'와 '배포 서비스'에 표시·다시 시도 버튼). 배포 실패는 30초·2분 뒤 재시도.
**제출 기록 분리:** 제출(`project_submissions`)은 배포가 만료·삭제돼도 남는다(제출 당시 주소·학생 메시지·교사 의견·메모·평가).

## 3-4. Claude Code 이용권·비용 관리 (2차 확장)

관제 툴은 이용권을 **기록·배정·집계만** 한다. Claude 계정 비밀번호·로그인 세션·API 키·쿠키를 받거나 대신 로그인하지 않는다.
- 이용 방식: 학교·조직 공식 좌석 / Anthropic Console API 과금 / 학생 개인 구독(배정 기록만).
- **미성년자 정책 잠금:** 최고 관리자가 방식별로 '공식 정책 확인함' + '허용' + 근거를 기록하기 전에는 학교가 이용권을 만들거나 배정할 수 없다(기본 모두 잠김). 조사 요약(원문 링크 포함)이 최고 관리자 화면에 있다.
  - 개인 구독(Pro/Max): 소비자 약관상 만 18세 이상 → 중·고등학생 불가로 판단.
  - 팀 좌석: 1인 전용, 공유 금지. 미성년자 배정 가능 여부는 공식 문서에 없음 → Anthropic 서면 확인 필요.
  - Console API: 미성년자 대상 서비스는 '미성년자 대상 조직 가이드라인'의 안전 조치 조건으로 허용되나, 학생 PC 에서 Claude Code 를 직접 쓰게 하는 경우가 포함되는지는 명시되지 않음.
- 학교 관리자: 이용권 등록(좌석·기간·월 예산·예상 월 비용), 학생 배정·회수(좌석 초과 차단, 중복 배정 방지), 이용권 종료 시 배정 일괄 회수, 월별 비용 기록(**실제**=청구서·공식 데이터, **예상**=계약 기준을 구분).
- 최고 관리자: 학교별 이용권·좌석·월별 실제/예상 비용·예산 초과 표시. 교사: 수업 학생별 배정 상태. 학생: 내 이용권 상태와 안내.
- **공식 사용량 자동 연동은 구현하지 않았다.** Console 조직은 Admin API(사용량·비용 분석 API, 베타)로 받을 수 있지만 Admin 키가 없어 시험할 수 없어 청구서 금액을 직접 입력하게 했다.

## 3-5. 채팅으로 사이트 만들기 (2026-11-29)

학생 PC 에 Claude Code 를 깔거나 개인 계정·이용권을 주지 않고, **플랫폼의 AI 채팅(서버의 API 키)으로 웹사이트를 만들고 바로 배포**한다.

- 학생: 프로젝트 탭에서 이름을 적고 + → 'AI 로 만들기' 화면(왼쪽 채팅, 오른쪽 미리보기·코드). 말로 부탁하면 AI 가 HTML·CSS·JS 파일을 쓰고 서버가 프로젝트 작업본(`student_projects.site_files`)에 저장한다. 코드 탭에서 직접 고쳐 저장할 수도 있다. '배포하기'는 올리기 없이 작업본을 기존 임시 배포 흐름(검사·비밀 정보 차단·대기열)으로 보낸다. 내 컴퓨터 폴더·ZIP 올리기도 그대로 남겨 두었다.
- AI 형식: 바꾼 파일만 `<file path="…">전체 내용</file>`, 지울 파일 `<delete path="…"/>` (`app/ai/site_builder.py`). 경로는 영문·숫자 + .html/.css/.js/.json/.svg/.txt/.md, 파일 20개·한 파일 20만 자·전체 60만 자까지.
- 토큰 절약: 지금 파일은 매 요청의 마지막 학생 메시지 앞에만 붙이고, 대화 기록에는 파일 본문 대신 '파일 저장: index.html' 표시만 남긴다. 답 길이 한도는 `SITE_BUILDER_MAX_OUTPUT_TOKENS`(기본 12000). 질문 수·학생별 토큰·수업/학교 예산·안전 필터는 일반 AI 실습과 똑같이 적용된다.
- 미리보기는 학생 브라우저의 sandbox iframe(srcdoc, allow-same-origin 없음)이라 사이트 코드가 관제 툴 쿠키·데이터에 닿지 못한다. CSS·JS·SVG 는 안에 넣어 보여 주고, 사이트 안 링크는 페이지 선택으로 바꾼다.
- 사이트 만들기 대화는 일반 '대화' 목록에 나오지 않고 프로젝트에 묶인다(`ai_conversations.project_id`). 교사 대화 열람·보존 기간 삭제는 일반 대화와 같다.
- 시험: `tests/test_site_builder.py` 6개(해석·한도·저장·압축 기록·직접 고치기·배포·비밀 키 차단·다른 학생 차단). 화면: 실제 Claude Haiku 5.5 로 '우리 반 소개' 사이트 생성(파일 3개) → 미리보기 → 배포 → 배포 주소에서 버튼 JS 동작 → 수정 요청 때 style.css 만 다시 씀까지 확인(2026-11-29). 두 번 요청에 학생 토큰 약 8,500 사용 — 기본 학생별 한도 60,000 이면 열몇 번 정도라 사이트 수업은 수업 설정에서 토큰 한도를 넉넉히 잡아야 한다.

## 4. 사용 기술

- 백엔드: Python 3.11, FastAPI 0.165, SQLAlchemy 2.1(비동기), Alembic, Pydantic 2, PyJWT, argon2-cffi, Anthropic Python SDK 2.11, OpenAI Python SDK 3.57, aiosqlite(개발)·asyncpg(운영)
- 화면: React 19, TypeScript 7, Vite 8, react-router 7, lucide-react, react-markdown(+remark-gfm, HTML 원문 렌더링 안 함)
- 실시간: WebSocket(신호·상태), WebRTC(화면), SSE(AI 스트리밍)
- 시험: pytest, Playwright(Edge)

## 5. 구조

```
ai-classroom/
  backend/
    app/
      main.py            앱·미들웨어(요청 수 제한·CSRF·보안 헤더)·오류 기록·운영 시 화면(dist) 제공
      config.py db.py models.py security.py deps.py ratelimit.py audit.py errors.py seed.py manage.py
      routers/           auth · super_admin · school_admin · teacher · student · files · realtime(WebSocket)
      services/          ai_service(한도·안전·스트리밍·사용량) · sessions(시작·종료·통계) · policy(학교 정책·라이선스) · maintenance(보존 기간·자동 종료)
      ai/                base · anthropic_provider · openai_provider · mock_provider · registry · safety
      realtime/hub.py    수업별 연결·학생 상태(프로세스 메모리)
    migrations/          Alembic (0001 초기 스키마)
    tests/               pytest 72개 (tests/fixtures/advisor_stream.sse = 실제 API 에서 녹화한 자문 응답)
    tools/               e2e_screen_share.py · screenshots.py · ai_live_check.py
  frontend/src/
    lib/                 api(CSRF·SSE) · auth · realtime(재접속·좀비 감지) · rtc(StudentSharer·TeacherViewer) · format
    pages/               Login · Account · NetworkCheck · SuperAdmin · SchoolAdmin · TeacherHome · SessionForm · ControlRoom · SessionResult · StudentHome · Workspace
  deploy/                nginx · systemd · coturn
  docs/screenshots/
```

### 화면 공유 구조와 SFU 판단

MVP 는 **학생 → 교사 P2P(별 모양)** 다. 학생 1명은 보는 교사 수만큼 영상을 올리고(썸네일 약 250kbps, 확대 시 2.5Mbps), 교사 PC 는
보이는 카드 수만큼 받는다(20명 × 250kbps ≈ 5Mbps). 학교 1곳·수업 1개·학생 20~30명·교사 1~2명이면 서버 대역폭 없이 동작한다.

SFU 가 필요한 경우: 학생 40명 이상, 보조 교사·관리자 등 보는 사람이 여럿, 학교망 업로드가 좁은 경우, 녹화가 필요해지는 경우.
그때는 **LiveKit**(Go 단일 바이너리, simulcast·TURN 내장, 토큰 권한)을 권장한다. mediasoup 은 Node 로 SFU 를 직접 짜야 해서 운영 부담이 크다.
교체 범위는 `frontend/src/lib/rtc.ts`(StudentSharer·TeacherViewer)와 `/rtc` 엔드포인트(LiveKit 접속 토큰 발급: 학생은 화면 트랙 게시만,
교사는 구독만)이며, 접속 상태·질문·AI 는 그대로 쓴다.

### 실시간 메시지(WebSocket `/ws/sessions/{id}?ticket=`)

| 보내는 쪽 | type | 설명 |
|---|---|---|
| 둘 다 | `ping`/`pong` | 10초마다. 서버는 30초 무응답이면 끊고, 화면은 25초 무응답이면 새로 연결 |
| 학생 | `share_state` `{sharing, surface, reason}` | 공유 시작·중지(시작·종료 시각만 DB 기록) |
| 학생 | `activity` `{visible}` | 플랫폼 탭이 보이는지 |
| 교사 | `watch`/`unwatch`/`quality` `{student_id, quality: thumb|focus}` | 화면 구독·해제·화질 |
| 둘 다 | `signal` `{to, data:{kind: offer|answer|ice}}` | WebRTC 신호. 학생→교사, 교사→학생만 중계 |
| 교사 | `request_share` | 학생에게 공유 요청 |
| 서버 | `welcome` `snapshot` `student_state` `watch_request` `viewer_left` `participants_changed` `question_new` `question_update` `announcement` `assignments_changed` `ai_status_changed` `ai_usage` `safety_alert` `settings_changed` `kicked` `session_ended` | 상태·알림 |

종료 코드: 4001 수업 종료, 4003 내보냄, 4009 다른 창에서 접속, 4401/4403 접속권 오류, 4408 무응답.

## 6. 데이터베이스

| 표 | 내용 |
|---|---|
| `schools` | 학교, 정책(JSON)·정책 버전 |
| `users` | 계정(역할, school_id, 학번, 잠금, token_version) |
| `school_licenses` | 이용권(종류·기간·인원·기능·월 AI 예산·상태) |
| `classes` / `class_members` | 학급·명단 |
| `session_templates` | 수업 템플릿(설정·과제) — 커리큘럼 상품화 단위 |
| `class_sessions` | 수업(상태·참여 코드·만료·rtc_epoch·화면 공유 정책·AI 설정·종료 통계) |
| `session_staff` | 수업 담당 교사(owner/assistant) |
| `session_participants` | 학생 참여(상태·입퇴장·안내 확인 버전·AI 중지·추가 허용) |
| `screen_share_logs` | 공유 시작·종료 시각(영상 저장 안 함) |
| `questions` / `question_messages` | 학생-교사 질문 스레드(요구사항의 chat_rooms/chat_messages 역할) |
| `announcements` / `assignments` / `attachments` | 공지·과제·자료 |
| `ai_providers` / `ai_models` | 제공자 스위치, 모델·가격(100만 토큰당 USD)·옵션 |
| `ai_conversations` / `ai_messages` | 대화(보존 기간 지나면 삭제) |
| `ai_usage_logs` | 요청별 사용량·비용(본문 없음) — 학교·수업·학생·시각 인덱스 |
| `safety_events` | 안전 필터 기록(가린 발췌만) |
| `audit_logs` / `error_logs` / `system_settings` | 감사·오류·시스템 설정(환율 등) |

AI 사용 한도는 별도 `ai_usage_limits` 표 대신 수업(`class_sessions.ai_*`)·참여자(`ai_paused`, `ai_extra_messages`)·라이선스(월 예산)에 두었다.

## 7. API

`/api/docs` (개발 환경에서만)에서 전체 87개 HTTP 경로를 볼 수 있다. 묶음:
`/api/auth/*` 로그인·로그아웃·내 정보·비밀번호 · `/api/super/*` 최고 관리자 · `/api/school/*` 학교 관리자 ·
`/api/teacher/*` 수업·참여자·질문·공지·과제·템플릿·AI 통제·실시간 접속권 · `/api/student/*` 입장·안내 확인·질문·AI 대화(SSE) ·
`/api/files/*` 자료 올리기·내려받기 · `/api/realtime/ice-probe` · `/api/health` · WebSocket `/ws/sessions/{id}`

## 8. 환경변수

`backend/.env.example` 참고. 필수: `APP_ENV`, `DATABASE_URL`, `SECRET_KEY`(32자 이상), `COOKIE_SECURE=1`, `ANTHROPIC_API_KEY`/`OPENAI_API_KEY`(쓸 제공자만),
`TURN_URLS`·`TURN_SECRET`(학교 방화벽 대응), `TRUST_PROXY_HEADERS=1`(nginx 뒤). 운영 모드는 약한 키·HTTP 쿠키면 시작을 거부한다.

## 9. 로컬 실행(Windows)

```bash
cd ai-classroom/backend
py -3.11 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m app.manage migrate
.venv/Scripts/python -m app.manage seed-demo          # 데모 학교 2곳·계정(비밀번호 demo-pass-2026)
.venv/Scripts/python -m uvicorn app.main:app --port 8510

cd ai-classroom/frontend
npm install
npm run dev                                           # http://localhost:5210 (API·WebSocket 은 8510 으로 프록시)
```

데모 계정: `super`(최고 관리자), `demo-admin`(학교 관리자), `demo-teacher`·`demo-teacher2`(교사), `demo-s01`~`demo-s24`(학생),
격리 시험용 다른 학교 `other-admin`·`other-teacher`·`other-s01`~`03`. 키가 없으면 'Mock 튜터' 모델로 AI 실습이 동작한다.
`clwork/.claude/launch.json` 에 `aiclass-backend`·`aiclass-frontend` 실행 설정이 있다.

## 10. 시험 방법

```bash
cd ai-classroom/backend
.venv/Scripts/python -m pytest                                   # 72개
.venv/Scripts/python -m uvicorn app.preview_server:app --port 8590   # 개발용 학생 사이트 미리보기 서버(따로 실행)
E2E_BASE=http://localhost:8510 .venv/Scripts/python tools/e2e_deploy.py --students 20
# 개발 서버와 데모 데이터가 떠 있을 때(운영과 같은 구성으로 하려면 화면을 빌드하고 8510 으로)
cd ../frontend && npm run build && cd ../backend
E2E_BASE=http://localhost:8510 .venv/Scripts/python tools/e2e_screen_share.py --students 20
E2E_BASE=http://localhost:8510 .venv/Scripts/python tools/screenshots.py
ANTHROPIC_API_KEY=… OPENAI_API_KEY=… .venv/Scripts/python tools/ai_live_check.py   # 실제 키 점검
```

종단 시험은 Edge 를 쓰며 가짜 화면 캡처 옵션으로 브라우저 선택 창을 대신한다(실사용에서는 학생이 직접 고른다).
Vite 개발 서버를 거치면 학생 20명 규모에서 WebSocket 중계가 밀릴 수 있어, 큰 시험은 8510(빌드된 화면)으로 한다.
로그인 IP 한도(5분 300회) 때문에 연달아 여러 번 돌릴 때는 API 서버를 다시 켠다.

## 11. 배포(Ubuntu 22.04+ 예)

1. PostgreSQL: `createuser aiclass`, `createdb -O aiclass aiclass`
2. `/srv/aiclass` 에 `backend`, `frontend/dist`(로컬에서 `npm run build`) 복사. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
3. `backend/.env` 작성(`.env.example`), `.venv/bin/python -m app.manage migrate`, `.venv/bin/python -m app.manage create-super-admin 아이디`
4. `deploy/aiclass.service` → `/etc/systemd/system/`, `systemctl enable --now aiclass` (**워커 1개 유지**)
5. `deploy/nginx-aiclass.conf` → 도메인 바꿔 적용, `certbot --nginx`
6. 학생 사이트 배포: 운영 서비스와 **다른 도메인**을 Cloudflare 에 추가하고 `deploy/preview-worker/wrangler.toml` 안내대로 R2 버킷·와일드카드 DNS(`*` AAAA 100::, 프록시)·Worker 배포(`npx wrangler deploy`). `.env` 에 `DEPLOY_PROVIDER=cloudflare_r2`, `PREVIEW_URL_TEMPLATE`, `R2_*`. (Universal SSL 은 한 단계 와일드카드만 덮는다 — `*.preview.example.kr` 처럼 두 단계면 별도 인증서 필요)
7. TURN: `apt install coturn`, `deploy/turnserver.conf` 적용(secret 을 `.env` 의 `TURN_SECRET` 과 같게), 방화벽 3478/udp·tcp, 5349/tcp, 49152-65535/udp
8. 최고 관리자로 로그인 → 모델 가격 확인·수정 → 학교 등록·이용권 발급 → 학교 관리자에게 임시 비밀번호 전달

## 12. 학교 컴퓨터실 시험 방법

1. 교사 PC·학생 PC 2~3대에서 Chrome/Edge 로 `https://도메인/network-check` → 모든 항목 확인(특히 WebSocket·STUN·TURN). TURN 은 로그인 후 다시 점검.
2. 교사: 수업 만들기(학급 선택) → 수업 시작 → 참여 코드를 칠판에 적기.
3. 학생: 로그인 → 코드 입력 → 안내 확인 → '화면 공유 시작' → 브라우저 창에서 '전체 화면' 선택 → 공유. 상단 빨간 띠로 공유 중 표시 확인.
4. 교사 화면: 카드에 화면이 4fps 로 보이는지, 카드를 눌러 확대(15fps·고해상도)되는지, 카드 오른쪽 위 fps·'릴레이' 표시 확인(릴레이면 TURN 경유).
5. 학생 PC 랜선 뽑기 30초 → 교사 화면 '접속 끊김' → 다시 꽂기 → 자동 재접속·공유 복구 확인.
6. 질문·답변, 공지, AI 질문(수업 지침 반영), AI 전체 멈춤·학생별 멈춤, 개인정보 입력 경고를 차례로 확인.
7. 반 전체(20~30명)로 늘려 교사 PC CPU·학교망 사용량을 확인. 교사 PC 가 버거우면 카드 크기를 키워(한 화면 카드 수 감소) 구독 수를 줄인다.
8. 수업 종료 → 학생 화면 공유가 자동으로 꺼지는지, 결과 화면 통계 확인.

## 13. 남은 기술적 제약

- **Cloudflare R2 + Worker 실제 배포는 시험하지 못했다** — Cloudflare 계정·키가 없다. R2 호출 모양은 botocore Stubber 로, Worker 는 같은 규칙의 로컬 미리보기 서버로만 확인했다. 운영 전 실제 버킷에 두 사이트를 동시에 올리고 하나를 지워 보는 시험이 필요하다(와일드카드 DNS·인증서 포함).
- 서버 기능이 있는 학생 프로젝트(Node·Python·DB)는 지원하지 않는다. 격리 컨테이너(학생별 CPU·메모리·실행 시간·네트워크 제한, 자동 종료·초기화)를 따로 만든 뒤 `DeployProvider` 와 다른 실행 제공자로 붙일 수 있게 작업·상태 표를 나눠 두었다. GitHub 연동도 아직 없다.
- 만료 알림은 접속 중인 화면에만 간다(이메일·푸시 없음).
- 배포 대기열은 DB 표 + API 프로세스 안의 작업자다(워커 1개 구조와 같은 제약).

- 실시간 허브가 프로세스 메모리에 있어 **API 서버 1프로세스** 만 가능. 여러 대로 늘리려면 Redis pub/sub(또는 NATS)로 허브를 옮기고 WebSocket 고정 라우팅이 필요하다.
- 요청 수 제한·WebSocket 티켓도 메모리 저장(재시작 시 초기화).
- P2P 구조라 보는 교사가 늘면 학생 업로드가 비례해 늘어난다(→ SFU, 5절).
- 브라우저 제약: 학생이 공유를 거부·중지하면 볼 수 없고(의도된 동작), Safari·모바일 브라우저는 화면 공유를 지원하지 않거나 제한적이다.
- '최근 활동'은 이 플랫폼 탭 안의 활동만 안다. 다른 프로그램 사용 여부는 알 수 없다(알려고 하지 않는다).
- 비용은 단가표 기반 추정치이며 실제 청구액(캐시 할인·서버 측 fallback 재과금 등)과 다를 수 있다.
