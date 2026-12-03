# UDJ(우리동네 직업계고) 서비스 소개영상

실제 운영 사이트 https://udjschool.ggm.kr/ 화면을 캡처해 만든 서비스 소개·홍보 영상과 그 제작 소스.
기존 서비스 코드(frontend/backend)는 건드리지 않는다. 배포 zip(`scripts/build_deploy_zip.py`)에도 들어가지 않는다.

| 파일 | 길이 | 용도 |
|---|---|---|
| main/udj_intro_90s.mp4 | 90초 | 서비스 소개영상 |
| main/udj_intro_60s.mp4 | 60초 | 홍보영상 |
| shorts/udj_intro_30s.mp4 | 30초 | 짧은 홍보영상 |
| shorts/udj_intro_15s.mp4 | 15초 | 숏폼 |

공통 규격: 1920×1080, 60fps, H.264 High(yuv420p, BT.709), AAC 48kHz 192kbps, -16 LUFS, faststart.
자막 파일: `src/subtitles/*.srt` (영상에는 자막이 이미 입혀져 있다 — 플랫폼 자막용으로 따로 올릴 때 사용)

문서: `../docs/UDJ_SERVICE_FEATURES_FOR_VIDEO.md`, `UDJ_VIDEO_STORYBOARD.md`, `UDJ_VIDEO_SCRIPT.md`, `UDJ_VIDEO_ASSETS.md`

## 다시 만들기

```bash
cd video/src
npm install
python -m pip install edge-tts numpy
npm run capture                # 실제 사이트 다시 캡처 (Edge 사용)
python script/build_audio.py   # 나레이션 TTS + 장면 타이밍 + SRT
python script/build_bgm.py     # BGM 합성
node render.mjs                # 4개 버전 렌더 → main/, shorts/
```

- 미리보기·수정: `npm run studio` (Remotion Studio)
- 검수용 정지 화면: `node render.mjs --stills 90s` → `src/review/90s/`
- 사이트 화면이 바뀌면 `npm run capture` 후 `src/remotion/scenes/Scenes.tsx` 의 카메라 좌표(CSS px)를 확인한다.

## 주의

- **취업/진학 정보 장면은 가상 데이터 예시**다(현재 공개된 학교 자료가 임의 입력값). 실제 학교 자료가 공개되면 `capture.mjs` 의 학교명 치환을 빼고 다시 캡처한다.
- 나레이션은 TTS(Microsoft Edge 신경망 음성)다. 방송·유료 광고로 송출하기 전에는 성우 녹음으로 바꾸는 것을 권한다 → `../docs/UDJ_VIDEO_SCRIPT.md` 끝부분 참고.
- BGM 은 직접 합성한 음원이라 저작권 문제가 없다.

---

## 학교·교사용 기능 소개영상 (2026-10-02)

| 파일 | 길이 | 내용 | 상태 |
|---|---|---|---|
| full/udj_school_teacher_full.mp4 | 7:04 | 통합본(챕터 바 포함) | 2026-10-06 특성화고신문 보도자료 장면 추가 |
| school/udj_school_intro.mp4 | 1:47 | 학교 도입 전체 흐름 | 필요할 때 `node render_school.mjs school_intro` |
| school/udj_school_admin.mp4 | 2:20 | 학교 관리자 기능(학교 계정) | ⚠ 화살표 수정 전 버전 — `node render_school.mjs school_admin` 으로 다시 |
| teacher/udj_teacher_guide.mp4 | 2:31 | 담당 선생님 업무 가이드(학교 계정으로 하는 일) | 필요할 때 `node render_school.mjs teacher_guide` |
| student/udj_student_service.mp4 | 1:55 | 학생 서비스 | 필요할 때 `node render_school.mjs student_service` |

렌더는 2분 단위 구간으로 나눠 하고(`src/.render_chunks/`), 중간에 끊겨도 다시 실행하면 남은 구간부터 이어서 한다.

- UDJ에서는 선생님(teacher) 권한을 없애기로 해서 `/teacher` 화면은 다루지 않는다.
- 학교 계정 화면은 **시연 환경**(`school-demo/` — 실제 UDJ 코드 + 테스트 DB + 가상 데이터)에서 실제로 조작하며 찍었다. 운영 사이트에는 로그인하지 않는다.
- 문서: `../docs/UDJ_SCHOOL_TEACHER_FEATURES.md`, `UDJ_SCHOOL_VIDEO_STORYBOARD.md`, `UDJ_SCHOOL_VIDEO_SCRIPT.md`, `UDJ_TEACHER_VIDEO_SCRIPT.md`, `UDJ_VIDEO_SCREEN_LIST.md`

```bash
# 1) 시연 환경 (처음 한 번)
cd video/school-demo && python -m venv .venv && .venv/Scripts/python.exe -m pip install -r ../../backend/requirements.txt
# 2) 시연 서버: .claude/launch.json 의 udj-demo-backend(8800) · udj-demo-frontend(5190)
# 3) 캡처 → 음성 → BGM → 렌더
cd ../src
node capture/capture_school.mjs
python script/build_school_audio.py
python script/build_bgm.py
python script/build_school_docs.py
node render_school.mjs                 # 5개 영상 (8코어 약 1시간 30분)
node render_school.mjs --stills school_teacher_full   # 검수용 정지 화면
```

---

## 세 서비스 홍보영상 — 우리동네 직업계고 → 준비해 → 기록해 (2026-11-19)

`trio/trio_promo.mp4` (약 2:02, 1080p60, -16 LUFS). 학교를 찾고(우리동네 직업계고) → 합격 → 입학을 준비하고(준비해) → 입학 후 기록해 자기소개서·면접 질문까지 완성하는 흐름. 자막 파일 `src/subtitles/trio_promo.srt`.

- 우리동네 직업계고: 운영 사이트 공개 화면(로그인 안 함, 방문·조회수 집계 요청은 막음). 학교 상세는 앞선 영상과 같은 25번 학교.
- 준비해: 개발 서버(readyhae-udj 8010 · readyhae-api 8400)의 가상 학교·학생(가상정보산업고 · 김준비). 질문은 입력만 하고 올리지 않음. 개발용 차시 영상 자리는 '1차시 강의 영상' 그림으로 바꿔 찍음.
- 기록해: `recordhae/demo` 시연 환경을 캡처 스크립트가 직접 시드·실행·종료. 같은 학생으로 보이게 시연 DB 의 이름·학교·학과만 준비해와 맞춤. AI 는 `run_diary.py` 예시 응답(면접 질문 30개 포함) — 화면에 "AI 응답 예시" 표시.

```bash
cd video/src
node capture/capture_trio.mjs            # all | udj | udj:school,quiz | readyhae | recordhae
python script/build_trio_audio.py        # 원고 script/trio_narration.json → 음성·타이밍·자막·BGM
node render_trio.mjs --stills            # 검수용 정지 화면 → src/review/trio/
node render_trio.mjs                     # → ../trio/trio_promo.mp4
```
장면 코드: `src/remotion/trio/Main.tsx` (캡처 좌표·높이는 `remotion/trio/meta.json`).

---

## 사용법 영상 — 준비해 · 기록해 (2026-11-22)

| 파일 | 길이 | 내용 |
|---|---|---|
| howto/readyhae_howto.mp4 | 약 4:11 | 준비해 학생 사용법 11단계(로그인·가입(학교 코드·학과·학년)·홈(입학 전 외부활동/학습일지 안내)·공지·우리 기수 게시판·영상 요약·추천 영상·입학 전 공부·3년 플랜·질문·내 기록) |
| howto/recordhae_howto.mp4 | 약 4:34 | 기록해 학생 사용법 11단계(로그인·개인 가입(첫 달 무료·유료 신청·입금)·학교 코드·홈·일지 쓰기·제출·하루 일기·자기소개서·면접 질문·게시판·내 기록(모두 한꺼번에 zip)) |
| howto/readyhae_recordhae_howto.mp4 | 약 7:21 | **합본**(2026-11-25): 준비해 11단계 → '입학한 뒤에는 기록해' → 기록해 10단계(개인 가입은 빼고, 준비해 계정으로 로그인). 원고는 `script/make_howto_both.py` 가 두 원고에서 만든다 |

2026-11-25 갱신: 준비해 가입이 '학교 코드 하나 + 학과·학년 고르기'로 바뀐 것(2026-11-24)을 다시 찍고, 준비해 '우리 기수 게시판'·기록해 '게시판'(전국·지역 익명) 단계를 넣었다(준비해 약 3:51 · 11단계). 같은 날 22:30 메뉴가 바뀌어(준비해 '게시판' 하나 안에 학교정보·학과별·우리 기수 탭, 기록해 '소통게시판'·순서 변경, 두 게시판 학생 공개) 다시 찍었다. 시연 DB 에서 기록해 community_visible=on 을 캡처 시작 때 켠다.

"최대한 쉽게": 왼쪽에 단계 번호와 따라 할 순서, 오른쪽 화면은 누를 곳을 확대·강조하고 커서로 누르는 모습과 말풍선을 보여 준다.
모두 시연 환경의 가상 학생(가상정보산업고 · 김준비)으로 실제로 눌러 가며 찍었다.
- 준비해: `readyhae-backend/dev/data` 를 `howto/rdy_demo/data` 로 복사해 8810·8410·5192 로 띄운다(개발 DB 는 건드리지 않음).
- 기록해: `recordhae/demo` 를 다시 시드하고 이름·학교를 준비해와 맞추고, AI 도우미(하루 일기)를 켠다. AI 는 `run_diary.py` 예시 응답.

```bash
cd video/src
node capture/capture_howto.mjs rdy      # 준비해 화면(시연 서버를 직접 띄웠다 끈다)
node capture/capture_howto.mjs rh       # 기록해 화면
python script/make_howto_both.py        # 합본 원고 howto_both.json (rdy·rh 원고를 고쳤으면 다시)
python script/build_howto_audio.py rdy rh both  # 원고 script/howto_<이름>.json → 음성·타이밍·자막·BGM
node render_howto.mjs rdy --stills      # 검수용 정지 화면(문장마다 한 장) → src/review/howto_rdy/
node render_howto.mjs rdy               # → ../howto/readyhae_howto.mp4 (rh → recordhae_howto.mp4, both → readyhae_recordhae_howto.mp4)
```
2026-11-29 갱신: 따로 된 두 영상을 지금 화면(학교 코드 가입·게시판·메뉴 개편 반영)으로 다시 찍고, 아직 운영 미배포였던 준비해 홈 '입학 전 외부활동/학습일지' 안내와 기록해 '모두 한꺼번에 받기'를 사용자 결정으로 넣었다. 합본은 다시 만들지 않았다(11-26 판).

원고의 `beat`(shot·focus·hl·click·tip)를 고치면 화면 움직임이 바뀐다. 키 목록은 `src/remotion/howto/meta.json`. 장면 코드: `src/remotion/howto/Howto.tsx`.
