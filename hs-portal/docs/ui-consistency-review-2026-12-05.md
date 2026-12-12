# UDJ UI 일관성 점검 (2026-12-05)

- 대상: 운영 중인 UDJ 웹 `hs-portal/frontend/src` 전체 (공개·학생 화면, 계정·약관, 학교 미리보기, 운영자·학교 관리)
- 방법: 코드 전수 집계 + 화면 영역 3갈래 정독 + 운영 사이트(udjschool.ggm.kr) 일부 화면 직접 확인
- 고친 파일 없음 (읽기 전용 점검). 줄 번호는 `frontend/src` 기준.
- 참고: 12-04 Unslop 점검 수정 14건(`ui-unslop-udj` 패치)과 일부 겹칠 수 있음 — 그 패치는 지시 전 적용 금지 상태 그대로.

---

## A. 실제로 깨져 보이거나 잘못 읽히는 것 (먼저 고칠 것)

| # | 문제 | 근거 | 맞추는 법 |
|---|---|---|---|
| A1 | **홈·대학 정보의 `.row`·`.meta`가 전역에 없음** → 줄 배치가 안 걸려 세부 검색 select가 세로로 쌓이고 gap이 무시됨. 운영 사이트에서 `.row` 계산값 `display: block` 확인 | `pages/Home.jsx:108,121,198,243,368`, `pages/UniversitiesPage.jsx:81,163` (정의는 `.dv .row` styles.css:1998, 게시판 범위 board.css:8 에만) | styles.css에 전역 `.row`/`.meta` 정의 |
| A2 | **없는 클래스 `notice-success`** → 성공 안내가 회색 기본 상자로 보임 (정의된 건 `.notice-ok`) | `pages/SchoolAccountRequest.jsx:67`, `pages/Contact.jsx:68` | `notice-ok`로 바꾸거나 별칭 정의 |
| A3 | **관리 화면 상태 배지 색이 의미와 반대** — '실패·확인 필요·비공개·취소'가 초록(`badge-dorm`), '공개·완료'가 주황 | `pages/AdminVideos.jsx:30-33, 513-515`, `pages/AdminApplications.jsx:14-16`, `pages/AdminInterviews.jsx:215` | 상태→배지 매핑 상수 하나(완료=초록, 확인 필요=주황, 실패·정지=빨강, 중립=회색). 미리보기 관리(`preview/AdminInbox.jsx:250`)가 이미 이 규칙 |
| A4 | **위험 버튼이 저장 버튼과 같은 주황 채움** — `.btn-danger`는 게시판(board.css:10)·미리보기 확인창(preview-admin.css:64) 안에서만 정의돼 있고, 회원 탈퇴는 손으로 만든 알약 버튼 | `AdminPanel.jsx:1335`(정지하기 btn-signal), `AdmissionManager.jsx:738`(통계 삭제가 저장 옆), `DeleteAccount.jsx:79-84` | styles.css에 전역 `.btn-danger` 하나, 저장과 떼어 배치 |
| A5 | **휴대폰 폭에서 인라인 grid를 모두 1열로 강제** → 진로 테스트 1~5점 버튼이 세로 5줄로 쌓이는데 그 아래 양끝 안내는 가로 그대로. 같은 통계 카드가 홈은 1열, 학교 상세는 2열 | `styles.css:1181` `[style*="grid-template-columns"] {1fr !important}`, `Quiz.jsx:380,410-413`, `Home.jsx:192` | 전역 규칙 삭제, 접혀야 할 grid만 클래스+미디어쿼리 |
| A6 | **진로 테스트 결과 카드만 학생에게 플랜 색·'추천' 배지가 보임** (학교 카드는 학생에게 플랜 표시를 숨기는 정책) | `Quiz.jsx:595,603` vs `components/SchoolCard.jsx:47` | 결과 카드를 `SchoolCard`로 교체 |
| A7 | **겹침 순서 충돌** — 비교 창 배경(z 60)·접수 완료 팝업(z 90)이 떠 있는 설명회 신청 버튼(.fab z 90)과 같거나 아래 | `CompareTray.jsx:83`, `ApplyForm.jsx:90-93`, styles.css:607-614 | 창은 모두 `Modal.jsx`(z 100)로 |
| A8 | **인증 완료 표시가 빨강** (오류처럼 보임). 미리보기 쪽은 초록 | `PhoneVerify.jsx:180`(`--signal-deep`) vs `preview/PublicSessions.jsx:243` | 완료는 `--color-success` |
| A9 | **확인 없이 바로 지우는 곳** | `AdminUniversities.jsx:325` (외부 ID 삭제) | 확인 단계 추가 |

## B. 공통 부품이 없어서 화면마다 다르게 만든 것

| # | 요소 | 현재 갈래 | 근거 (예) | 제안 |
|---|---|---|---|---|
| B1 | **창(모달)** | 공용 `Modal.jsx`, `.modal-backdrop`, `.notice-modal`, Briefing 로컬 `Modal`, 게시판 Sheet(z 3000), 길잡이 g-veil(z 1000). Esc·닫기 위치·배경 어둡기(.4/.45/.48/.55) 제각각. '후기 남기기'가 설명회·졸업생 영상에서 다른 창 | `Briefing.jsx:445-461` vs `GraduateVideo.jsx:239`, `SchoolDetailView.jsx:35`, `Board.jsx:105-120` | 모두 `Modal.jsx`, 하단 버튼용 `footer` prop |
| B2 | **확인·입력 받기** | `window.confirm` 약 46곳, `prompt`(반려 사유·새 비밀번호), 미리보기는 `InlineConfirm`. 학교 관리 한 페이지 안에서도 탭마다 다름 | `AdminPanel.jsx:32,632,1534,1820`, `SchoolAdmin.jsx:137`, `preview/AdminCommon.jsx:43` | `InlineConfirm` 공용화 + 인라인 사유 입력 |
| B3 | **저장·실패 알림** | 페이지 맨 위 notice / 토스트 / 저장 완료 모달 / alert / 버튼 옆 `<Msg>` / 게시판 자체 띠(useFlash). 학교 상세 즐겨찾기는 알림·오류 처리 없음 | `AdminVideos.jsx:177`, `SchoolAdmin.jsx:28-46`, `AdminPanel.jsx:1536-1548`, `SchoolDetailView.jsx:356-360`, `FindAccount.jsx:36` vs `:109` | 성공=토스트, 실패=버튼 옆 `<Msg>` |
| B4 | **탭·필터 칩** | 밑줄 `.tab`, `btn`/`btn-ghost` 토글, `btn-primary`/`btn-ghost` 토글, 인터뷰용 `.iv-region` 알약(공지·미리보기 관리가 빌려 씀), 게시판 `.cm-pill`. 활성색 검정(.tab) vs 주황(.cm-tab, 미리보기 칩) | `Home.jsx:221`, `Search.jsx:353`, `Events.jsx:69`, `Notices.jsx:42`, `AdmissionManager.jsx:114`, `PreviewAdmin.jsx:101` | `.tabs`(1단) + `.chip`(2단·필터), 활성색 하나 |
| B5 | **페이지 머리** | h1 24/25/26/28/기본 32px, eyebrow 색 steel vs signal, 알약 eyebrow, 손으로 만든 span, 위 여백 24/32/34. 대학 정보는 eyebrow와 h1이 같은 말 | `UniversitiesPage.jsx:20-21`, `Board.jsx:96`, `Notices.jsx:38`, `Quiz.jsx:220`, `Briefing.jsx:228`, `AdminInterviews.jsx:97-98` | `PageHead`(eyebrow·title·desc), 관리용 `AdminPageHeader` |
| B6 | **뒤로 가기** | "← 뒤로"/"← 목록으로"/"← 인터뷰 목록"/"← 숏츠로"/아이콘만/알약형. 계정 화면은 위 "← 마이페이지" vs 아래 "내 정보로 돌아가기" | `SchoolPage.jsx:30`, `Notices.jsx:98`, `VideoPage.jsx:146`, `Board.jsx:280`, `ChangePassword.jsx:54` vs `ChangeEmail.jsx:128` | `BackLink`("← {목적지}", 위쪽 고정) |
| B7 | **빈·불러오기·오류 상태** | `.empty`, `EmptyGuide`, `.lecture-empty`, `.cm-empty`, 상자 없는 글자, `p.label`, `p.meta`. 오류를 회색 빈 상자에 넣거나 돌아갈 길 없음. 한 화면(인터뷰)에서 두 종류 섞임 | `Interviews.jsx:126` vs `:132`, `Briefing.jsx:172,179`, `UniversityPage.jsx:31`, `AdminVideos.jsx:183` | `Loading`·`Empty`·`ErrorState(back)` |
| B8 | **학교 카드** | `SchoolCard`, Quiz 손수 재작성(사진·별 없음), Home 버튼+인라인 카드 | `SchoolCard.jsx`, `Quiz.jsx:595`, `Home.jsx:235-256` | 모두 `SchoolCard` |
| B9 | **카드 모양·hover** | radius 8/12/16/20, hover 2px·3px·없음 | styles.css:400(학교 12, 3px), :1703(인터뷰 8, 2px), :1915(대학 16, 없음), board.css:315(20 + 자체 그림자) | 눌리는 카드는 `--radius` + 같은 hover |
| B10 | **일정 목록** | 테두리 카드 버튼 / `.panel`+`.event-row` / `.event-row` 버튼. '참가 행사'가 기숙사용 초록 배지를 빌려 씀 | `Events.jsx:118-142,126`, `Favorites.jsx:139`, `SchoolDetailView.jsx:551` | `EventRow` 하나 |
| B11 | **회원 전용 잠금 안내** | 문구·버튼이 4가지 ("무료 회원가입"/"…하고 보기"/"…시청하기") | `Interviews.jsx:89`, `InterviewPage.jsx:65`, `Briefing.jsx:430`, `VideoPage.jsx:136` | `MembersLock` |
| B12 | **휴대폰 인증 UI** | 공용 `PhoneVerify` 와 미리보기 재구현의 배치·남은 시간·문구 다름 | `preview/PublicSessions.jsx:236-257` | `PhoneVerify` 확장 재사용 |
| B13 | **계정 화면 틀** | 폭 400/420/440/460/520/560/620, 상자 있음(Change*) vs 없음(Login·Signup), 전체 폭 버튼 인라인 반복 | `ChangePassword.jsx:93`, `ChangeEmail.jsx:98,115`, `ChangePhone.jsx:91` | `.auth-wrap`(폭 440) + `.btn-block` |
| B14 | **입력 칸 도움말·필수 표시** | 도움말 span 12px / `.label`(11px 대문자) / `.pv-sub` / `.adm-note` / 인라인 12~13px 44곳. 필수 표시 "[필수]" 앞 / "(필수)" 뒤 / placeholder에만 | `Signup.jsx:156,184`, `ChangePassword.jsx:71`, `SchoolAccountRequest.jsx:192`, `AdminPanel.jsx:669` | `Field`(label·필수·hint), `.consent-box` |
| B15 | **상단 띠 알림** | 비밀번호·휴대폰 띠가 복사본인데 배경 다름(경고색 vs 흰색), 학교 계정 띠만 `.notice-info` | `PasswordChangeNotice.jsx:18`, `PhoneSetupNotice.jsx:20` | `TopBanner(tone)` + `.notice-warning` |
| B16 | **관리 표** | 감싸개 3종(`nm-table-wrap`/`adm-table-wrap`/`pva-scroll`)+없음, 동작 버튼 왼쪽/오른쪽, 쪽 넘기기 4종, 탭 건수 표시 3종(빨간 배지/"(3)"/small) | `AdminUniversities.jsx:181`, `AdminBoard.jsx:245`, `AdminEvalModels.jsx:297`, `AdminPanel.jsx:714,2019` | `.table-wrap`, `Pager`, `.tab-count` |
| B17 | **폼 버튼 줄** | 옛 관리: 왼쪽 [저장][취소] / 새 미리보기 관리: 오른쪽 [취소][저장] | `AdminInterviews.jsx:201`, `preview/AdminNotices.jsx:67` | 폼 하단 버튼 줄 클래스 |
| B18 | **약관 3화면** | Terms만 줄바꿈 유지(pre-line), 섹션 간격 24/26, 개정 예고 상자 인라인(radius 10) vs `notice-info`, SEO는 Refund만 | `Terms.jsx:34,50`, `Refund.jsx:47`, `Privacy.jsx:45,631` | `LegalPage` 공용 |
| B19 | **옛 관리 vs 새 미리보기 관리** | 같은 '공지 관리'가 표/카드, '수정'/'고치기', 빨간 '중요'/주황 '고정', «»/「」, confirm/인라인 확인. 문의 관리도 '미답변' 회색 vs '답변 필요' 빨강 | `NoticeManager.jsx:303-337` vs `preview/AdminNotices.jsx:74-92`, `SchoolAdmin.jsx:189-199` vs `preview/AdminInbox.jsx:250` | 새 화면 패턴으로 옛 화면 맞춤 |

## C. 색·아이콘·크기 체계

| # | 문제 | 근거 | 제안 |
|---|---|---|---|
| C1 | **같은 모양 버튼 이름 3개** — `.btn` = `.btn-signal` = `.btn-primary` (주 버튼 580/125/14회). 미리보기는 btn-signal로 통일, 계정 Change* 는 btn-primary | styles.css:289-325 | 하나로 정리 |
| C2 | **두 번째 버튼 체계** — 길잡이 `.g-btn`(radius 10, 15px, 높이 40)이 `.btn`(radius 8, 14px) 옆에 섞여 나옴 | `guide/guide.css:22-27` | `.btn` 값에 잇기 |
| C3 | **아이콘 3갈래** — Material Symbols(28파일) · SVG `Icon`(7파일) · 이모지/글리프(→ 54, ← 18, 🔒 10, ▶ 9, ↗ 7, 📍 4 …). 잠금 `lock` vs 🔒, 위치 `location_on` vs 📍, 외부 링크 `open_in_new` vs ↗. 게시판 화면엔 종 아이콘 두 모양(머리줄 `Icon bell`, 게시판 `IBell`) | `Board.jsx:28-49,78,217`, `UniversityCard.jsx:98`, `Events.jsx:142` | Material Symbols 하나로 |
| C4 | **즐겨찾기를 별과 하트로 동시에** — 학교 상세 한 히어로 안에 별 버튼과 하트 버튼이 둘 다. 게시판은 별을 '스크랩'에 씀 | `SchoolDetailView.jsx:369` + `:410-412`, `Board.jsx:35,566` | 즐겨찾기 = 별, 중복 버튼 제거 |
| C5 | **게시판만 별도 색 체계** — 다른 주황 `#e2501d`(사이트는 `#b52701`), 청록·노랑·남색, radius 20, 자체 토큰 `--radius-md` | board.css:3,108,138,315,327,342-352 | 사이트 토큰으로 |
| C6 | **옛 파란색 잔재** — `.notice-info` 주황 바탕에 파란 테두리 `#d3ddf7`(인터뷰 화면에 보임), 길잡이 초점 테두리만 파랑 `#2f5bd3`(전역은 주황) | styles.css:889, `guide/guide.css:18` | 토큰으로 |
| C7 | **초록·선택색이 두 가지** — `.badge-done` 하드코딩 초록 vs `.badge-dorm` 토큰 초록, `.badge-new` 범위마다 다른 색. 진로 테스트 선택 배경 노랑 `#fff9e8` vs 같은 화면 다른 선택 accent-soft. 미리보기 선택 상태 검정(탭·쪽 번호) vs 빨강(칩·척도) | styles.css:1611,2002, board.css:13, `Quiz.jsx:303,396`, preview.css:13,66,103,114 | 상태색 토큰 하나씩 |
| C8 | **정의 안 된 변수·틀린 대체값** — `--ink-2`, `--color-success-border` 없음, `--signal-deep` 대체값 `#c2410c`(실제 `#b52701`), `--raised` 대체값 다름 | preview.css:165,184,191, preview-admin.css:196, styles.css:2011 | 대체값 지우고 토큰 정의 |
| C9 | **위험·정지 배지가 인라인 채움색** — `var(--alert)`/`var(--color-danger)` 직접 칠함, 미리보기는 연한 `badge-important` | `AdminPanel.jsx:996,1521,2444,2515`, `AdminCareerGuide.jsx:92` | `.badge-danger`/`.badge-warn` |
| C10 | **글자 크기 낱개 값 과다** — 인라인 fontSize 30종(12, 12.5, 13, 13.5, 14, 14.5 …), CSS 38종. 인라인 style 총 2천여 곳(AdminPanel 263, SchoolAdmin 121, AdminVideos 121, Quiz 100) | — | 글자 크기 단계 토큰(12/13/14/16/18/22/26) |
| C11 | **모서리 둥글기 13종** — 토큰(8/12/16) 외에 3·4·5·6·7·10·11·14·18·20px | styles.css 전반, `Signup.jsx:184`(6), `GuardianConsent.jsx:89`(8 인라인) | 토큰 3개로 |
| C12 | **반응형 기준점 11종** — 400·420·480·520·560·600·640·720·900 등. 설명회·졸업생 영상은 같은 900px 규칙을 인라인 `<style>`로 중복 | styles.css:391,703,943,1018,1191,1672,1747,1969, `Briefing.jsx:292`, `GraduateVideo.jsx:231` | 560/720/900 세 단계 |
| C13 | **겹침 순서(z-index) 25가지 값** (0~3000) | 전반 | 단계 토큰(드롭다운·떠 있는 버튼·창·토스트) |

## D. 문구·말투

| # | 문제 | 근거 | 제안 |
|---|---|---|---|
| D1 | **해요체/합니다체 섞임** — 학생 화면 빈 상태 "없습니다" vs "없어요", 같은 상자 안 "넓어집니다…준비하고 있어요", 같은 동작 토스트 "뺐어요"/"뺐습니다". 관리 화면은 옛=합니다체·새=해요체, AdminPanel 한 파일 안에서도 섞임 | `Search.jsx:163,445-450`, `Favorites.jsx:41,64,80`, `AdminPanel.jsx:1326,1501,1708` | 학생 화면은 해요체(첫 이용자 UX 기준), 관리 화면 기준 하나 정하기 |
| D2 | **즐겨찾기 용어** — 즐겨찾기 / 관심 있는 학교 / 관심 학교 / 담은 학교, 빼기 / 해제 | `App.jsx:218`, `Favorites.jsx:41,62,79`, `SchoolDetailView.jsx:370`, `SchoolCard.jsx:56` | '즐겨찾기'+'빼기' |
| D3 | **메뉴 이름 ≠ 화면 제목** — "학교 일정"→"전체 일정/학교 일정 모아보기", "학교 인터뷰"→"학교 탐방/학교 홍보 인터뷰", "내 즐겨찾기"→"관심 있는 학교", 설명회 vs 특강, "직업계고설명회"(붙여 씀) | `App.jsx:202,206,218`, `Events.jsx:40`, `Interviews.jsx:81`, `Briefing.jsx:232`, `Shorts.jsx:295` | 메뉴 이름을 제목으로 |
| D4 | **같은 동작 버튼 이름** — 수정/고치기, 삭제/지우기(버튼 '삭제'인데 확인문 '지울까요?'), 저장/저장하기/변경사항 저장 | `AdminInterviews.jsx:228-229`, `NoticeManager.jsx:324`, `AdminPanel.jsx:1820,1896` | 문구표 하나 |
| D5 | **인증 문구** — 인증번호/인증코드, 재발송/다시 받기, 발송 중/보내는 중, 비밀번호 확인/한 번 더, 규칙 "8자 이상" vs "영문+숫자 8자 이상" | `PhoneVerify.jsx:145`, `ChangeEmail.jsx:100`, `FindAccount.jsx:145,159`, `PreviewLinks.jsx:51,53` | 문자=인증번호, 메일=인증코드, "다시 받기", "보내는 중…", 실제 서버 규칙 문구 |
| D6 | **진로 테스트 버튼** 같은 이동이 ghost/채움, 문구 3가지 | `Home.jsx:113,352`, `Search.jsx:211` | 문구·강도 고정 |
| D7 | **서비스 이름** — 화면 문구에 줄임말 "우동직", "우리동네직업계고"(붙여 씀) | `preview/AdminCommon.jsx:21`, `AdminDepts.jsx:195`, `AdminHome.jsx:178`, `SeniorArea.jsx:73`, `InquiryForm.jsx:83` | "우리동네 직업계고" |
| D8 | 공지 목록에 분류 칩("업데이트")과 제목 머리표("[새 기능]")가 겹침 | 운영 /notices 화면 | 둘 중 하나 |

## 손볼 순서 제안

1. **A1~A9** — 실제로 깨지거나 잘못 읽히는 것. 대부분 한두 줄 수정.
2. **공용 부품 5개** — `Modal`(B1) · `InlineConfirm`(B2) · `StatusBadge`(A3·C9) · `PageHead`/`BackLink`(B5·B6) · `Loading/Empty/ErrorState`(B7). 이것만으로 B항목 절반 이상 정리됨.
3. **토큰 정리** — 버튼 이름(C1·C2), 아이콘(C3·C4), 게시판 색(C5), 글자·모서리·기준점 단계(C10~C12).
4. **문구표** — D1~D7 일괄 교체(학생 화면 해요체, 용어 하나씩).
