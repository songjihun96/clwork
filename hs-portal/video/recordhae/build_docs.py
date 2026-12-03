"""기록해 영상 문서(스토리보드·대본)를 원고와 타임라인에서 만든다. 영상과 문서의 시간이 어긋나지 않게.

    python video/recordhae/build_docs.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
DOCS = HERE.parents[1] / "docs"
NARR = json.loads((SRC / "script/recordhae_narration.json").read_text(encoding="utf-8"))
TL = json.loads((SRC / "remotion/recordhae/timeline.json").read_text(encoding="utf-8"))["full"]
FPS = TL["fps"]

# 장면별 화면 구성(스토리보드). 화면 = 실제로 쓴 캡처, 연출 = 영상에서 더한 것.
BOARD = {
    "intro": ("그래픽", "기록해 로고·한 줄 소개 → 수업일지·학교생활일지·자기소개서 카드(실제 캡처 일부)", "'가상 데이터' 안내 배지"),
    "landing": ("운영 사이트 공개 화면", "diary.ggm.kr 첫 화면(로그인 전) — 위에서 '이용 방법'까지 내려갔다가 다시 위로", "'선생님께 제출하는 기능은 무료입니다' 문구 강조"),
    "roles": ("그래픽", "학생·선생님·학교 계정 3열 카드(각 계정 첫 화면 캡처)", "학생 카드에 무료/학교 이용권 표시"),
    "s_home": ("테스트 환경 · 학생", "학생 홈(rh_home)", "쓰기 버튼 → 기록 수·연속 기록·선생님 한마디 → 자기소개서 재료 순서로 강조"),
    "s_lesson": ("테스트 환경 · 학생", "수업일지 새로 쓰기(빈 양식 → 입력된 양식)", "제목 타이핑, 교과·제목/수업 내용/해결 과정/자기소개서 항목 연결 강조, 저장 클릭"),
    "s_diary": ("테스트 환경 · 학생", "학교생활일지 입력된 양식", "네 가지 질문 → 자기소개서 항목 연결 강조"),
    "s_submit": ("테스트 환경 · 학생", "내 기록 목록 → 일지 상세 → 제출 후 화면", "맞춤법 살펴보기·선생님께 제출 강조, 클릭, '제출했습니다' 알림, 공유 링크 영역 강조"),
    "s_feedback": ("테스트 환경 · 학생", "선생님 한마디가 달린 일지", "한마디 상자 강조"),
    "cl_lock": ("테스트 환경 · 이용권 없는 학생", "자기소개서 잠금 화면 → 코드 입력 → 자기소개서 목록", "코드 타이핑·등록 클릭. 개인 이용권 금액은 '금액 가림'"),
    "cl_personal": ("테스트 환경 · 학교 없는 학생", "이용권 화면 → 6개월·계좌 입금·보호자 동의 입력 → 입금 안내·개인 구매 내역", "기간·결제 방법·보호자 동의 강조, 입금 신청 클릭. 금액 전부 '금액 가림'(결제는 실행하지 않음)"),
    "cl_edit": ("테스트 환경 · 학생", "자기소개서 편집(13개 항목) → 재료 패널 → 기록 보기 → 본문에 넣기", "4번 항목·재료 패널 강조, 클릭, 팝업 알림 강조"),
    "cl_ai": ("테스트 환경 · 학생(AI 동의)", "AI로 경험 분석 결과 → 초안 재료로 고름 → AI 초안 → 본문에 넣기", "'AI 응답은 시연용 예시' 배지 상시 표시"),
    "cl_finish": ("테스트 환경 · 학생", "말투 다듬기 결과 → 전체 검토 결과 → 파일로 받기 메뉴", "고친 문장 상자·검토 결과·다운로드 메뉴 강조"),
    "t_guide": ("그래픽", "선생님의 안내 순서 4단계(가입 → 재학생 인증 → 등록 코드 → 제출·한마디)", ""),
    "t_home": ("테스트 환경 · 선생님", "선생님 홈(로그인 직후 첫 화면)", "살펴보실 것 → 내 학급 카드·최근 제출된 일지 → 이용권 좌석 순서로 강조"),
    "t_verify": ("테스트 환경 · 선생님", "재학생 인증 화면 → 검색 결과 → 인증 완료 → 신청 승인", "이름 타이핑, '재학생 인증'·'승인' 클릭. 휴대폰번호는 서버에서 가린 그대로"),
    "t_records": ("테스트 환경 · 선생님", "학생 기록 카드 목록 → 학생 상세(원문) → 한마디 입력·저장", "요약 줄·학생 카드·원문·한마디 칸 강조"),
    "t_scope": ("그래픽", "볼 수 있는 것 / 볼 수 없는 것 두 열", ""),
    "school_home": ("테스트 환경 · 학교 계정", "우리 학교 현황", "좌석 카드·학생과 선생님·기록 강조. 1명당 금액은 '금액 가림'"),
    "seats_order": ("테스트 환경 · 학교 계정", "이용권 신청 탭 → 입력 → 신청 후 입금 안내", "신청 양식·입금 계좌 상자 강조. 금액 전부 '금액 가림'"),
    "seats_codes": ("테스트 환경 · 선생님/학교 계정", "선생님 이용권 화면 → 코드 만들기 → 만든 코드 → 학교 계정 직접 배정", "좌석 현황·코드 양식·만든 코드 강조"),
    "classes": ("테스트 환경 · 학교 계정", "학급·과목 관리: 선생님 계정 → 학생 명단 → 담당 과목", ""),
    "flow": ("그래픽", "학교 도입 6단계(신청 → 승인 → 선생님 계정 → 재학생 인증 → 코드 → 기록·자기소개서)", ""),
    "outputs": ("그래픽", "결과물 카드 3개(일지 / 자기소개서 파일 / 선생님 한마디) + 학생·선생님·AI 역할", ""),
    "outro": ("그래픽", "기록해 로고·'오늘의 수업이 내일의 자기소개서가 됩니다'·https://diary.ggm.kr/", ""),
}


def tc(frames):
    s = frames / FPS
    return f"{int(s // 60)}:{s % 60:05.2f}"


def main():
    ch = TL["chapters"]
    total = tc(TL["frames"])
    # ── 대본 ──
    out = ["# 기록해 학교·교사용 통합 소개영상 — 대본", "",
           f"영상: `video/recordhae_school_teacher_intro.mp4` · 길이 {total} · 1920×1080 60fps · 나레이션 ko-KR-SunHiNeural(edge-tts, {NARR['rate']})", "",
           "자막은 나레이션과 같은 문장이다(`text`). 주소처럼 읽는 법이 다른 곳만 음성용 문장(`tts`)을 따로 두었다.",
           "원고 원본: `video/src/script/recordhae_narration.json` · 자막 파일: `video/recordhae/subtitles/recordhae_school_teacher_intro.srt`", ""]
    cur = None
    for s in TL["scenes"]:
        if s["chapter"] != cur:
            cur = s["chapter"]
            out += ["", f"## {list(ch).index(cur) + 1:02d}. {ch[cur]}", ""]
        out.append(f"**[{tc(s['from'])}] {s['id']}**")
        for l in s["lines"]:
            out.append(f"- {tc(s['from'] + l['at'])} {l['text']}")
        out.append("")
    (DOCS / "RECORDHAE_VIDEO_SCRIPT.md").write_text("\n".join(out), encoding="utf-8")

    # ── 스토리보드 ──
    out = ["# 기록해 학교·교사용 통합 소개영상 — 스토리보드", "",
           f"단일 영상 1편({total}). 파트는 영상 안의 챕터(하단 챕터 바)로만 나눈다. 별도 챕터 영상·숏폼은 만들지 않았다.", "",
           "- **화면 출처**: '테스트 환경' = 로컬에서 실제 기록해 코드를 임시 DB로 띄운 화면(가상 학교·가상 인물). 영상 속 브라우저 오른쪽 위에 '시연용 테스트 환경 · 가상 데이터' 배지를 붙인다. '운영 사이트 공개 화면' = diary.ggm.kr 로그인 전 화면.",
           "- **브라우저 주소창**에는 실제 서비스 주소(diary.ggm.kr + 경로)를 보여 준다.",
           "- **AI 응답**은 테스트 환경에서 미리 정한 예시 응답이다(실제 AI 호출·외부 전송 없음). 해당 장면에 'AI 응답은 시연용 예시' 배지.",
           "- **금액**: 테스트 환경의 이용권 금액(학교·개인)은 코드 기본값이라 운영 금액과 다를 수 있어 모두 '금액 가림'으로 덮었다. 결제·입금은 실행하지 않았다(입금 신청만 테스트 DB에 생성).",
           "- **관찰 기록**: 2026-10-09 기능을 없애 영상에서도 뺐다.",
           "- **PART 04(프로젝트·탐구·연구)는 넣지 않았다.** 연구·논문은 기록해에서 분리된 별도 서비스이고 운영에 배포되지 않았다(기능 확인 문서 2절).", ""]
    cur = None
    for s in TL["scenes"]:
        if s["chapter"] != cur:
            cur = s["chapter"]
            out += ["", f"## {list(ch).index(cur) + 1:02d}. {ch[cur]}", "",
                    "| 시간 | 장면 | 화면 출처 | 화면 | 연출 | 나레이션 요지 |", "|---|---|---|---|---|---|"]
        src, screen, fx = BOARD[s["id"]]
        gist = s["lines"][0]["text"]
        out.append(f"| {tc(s['from'])}–{tc(s['from'] + s['frames'])} | {s['id']} | {src} | {screen} | {fx} | {gist} |")
    out += ["", "## 캡처 목록", "",
            "캡처 스크립트: `video/src/capture/capture_recordhae.mjs` (테스트 DB를 새로 만든 뒤 학생 → 이용권 없는 학생 → 선생님 → 학교 계정 순서로 실제 조작하며 찍는다).",
            "원본: `video/recordhae/assets/shots/*.png` (2배 해상도). 위치 정보: `video/src/remotion/recordhae/meta.json`.", ""]
    (DOCS / "RECORDHAE_VIDEO_STORYBOARD.md").write_text("\n".join(out), encoding="utf-8")
    print("docs written")


if __name__ == "__main__":
    main()
