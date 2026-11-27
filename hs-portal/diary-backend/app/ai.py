"""학교생활 일지/수업 일지 → 자소서·생기부 요약 변환 모듈.

동작 방식(2단계 폴백):
  1) AI_SUMMARIZER=kobart 이고 transformers/torch가 설치돼 있으면 KoBART 요약 모델 사용
  2) 그렇지 않으면 의존성 없는 '추출 요약'(문장 점수화)으로 동작

서버 메모리가 작을 수 있으므로 모델은 최초 요청 때 한 번만 지연 로딩(lazy load)한다.
gunicorn 워커가 여러 개면 워커마다 모델이 올라가므로, KoBART를 켤 때는
워커 수를 1로 줄이는 것을 권장한다(README 참고).
"""

from __future__ import annotations

import os
import re
from typing import Dict, List, Optional

# ---------------------------------------------------------------- 설정
MODEL_NAME = os.getenv("AI_MODEL_NAME", "gogamza/kobart-summarization")
USE_KOBART = os.getenv("AI_SUMMARIZER", "").strip().lower() == "kobart"

_pipe = None          # 로드된 요약 파이프라인
_load_failed = False  # 로드 실패 시 재시도하지 않는다


def _get_pipe():
    """KoBART 요약 파이프라인을 지연 로딩. 실패하면 None(추출 요약으로 폴백)."""
    global _pipe, _load_failed
    if _pipe is not None or _load_failed or not USE_KOBART:
        return _pipe
    try:
        from transformers import pipeline  # 무거우므로 함수 안에서 import

        _pipe = pipeline("summarization", model=MODEL_NAME)
    except Exception:
        _load_failed = True
        _pipe = None
    return _pipe


def backend_name() -> str:
    """현재 요약 엔진 이름(관리자 확인용)."""
    if USE_KOBART and _get_pipe() is not None:
        return f"kobart:{MODEL_NAME}"
    return "extractive"


# ---------------------------------------------------------------- 문장 처리
_SENT_END = re.compile(r"(?<=[.!?。])\s+|\n+")
_STOPWORDS = {
    "그리고", "그래서", "하지만", "그러나", "정말", "너무", "매우", "조금", "다시",
    "우리", "저는", "제가", "나는", "내가", "것을", "것이", "때문에", "통해", "대해",
    "있다", "했다", "한다", "된다", "이다", "이런", "저런", "그런", "많이", "같은",
}


def split_sentences(text: str) -> List[str]:
    """한국어 문장 분리(마침표가 없어도 줄바꿈 기준으로 나눈다)."""
    if not text:
        return []
    parts = [s.strip() for s in _SENT_END.split(text) if s and s.strip()]
    # 마침표 없이 길게 쓴 경우 대비: 너무 긴 문장은 쉼표 기준으로 한 번 더 분리
    out: List[str] = []
    for p in parts:
        if len(p) > 160 and "," in p:
            out.extend([q.strip() for q in p.split(",") if q.strip()])
        else:
            out.append(p)
    return [s for s in out if len(s) >= 5]


def _keywords(text: str) -> Dict[str, int]:
    words = re.findall(r"[가-힣A-Za-z]{2,}", text)
    freq: Dict[str, int] = {}
    for w in words:
        if w in _STOPWORDS:
            continue
        freq[w] = freq.get(w, 0) + 1
    return freq


def extractive_summary(text: str, max_sentences: int = 2) -> str:
    """의존성 없는 추출 요약: 단어 빈도로 문장을 점수화해 핵심 문장을 고른다."""
    sents = split_sentences(text)
    if not sents:
        return ""
    if len(sents) == 1:
        return sents[0]
    # 문장이 적어도 최소 한 문장은 덜어내어 '요약'이 되도록 한다
    max_sentences = max(1, min(max_sentences, len(sents) - 1))

    freq = _keywords(text)
    scored = []
    for i, s in enumerate(sents):
        words = re.findall(r"[가-힣A-Za-z]{2,}", s)
        if not words:
            continue
        score = sum(freq.get(w, 0) for w in words) / (len(words) ** 0.5)
        if i == 0:  # 첫 문장 가산점(주제 문장인 경우가 많음)
            score *= 1.15
        scored.append((score, i, s))

    scored.sort(key=lambda x: -x[0])
    picked = sorted(scored[:max_sentences], key=lambda x: x[1])
    return " ".join(s for _, _, s in picked)


def summarize(text: str, max_sentences: int = 2) -> str:
    """요약 진입점. KoBART가 있으면 생성 요약, 없으면 추출 요약."""
    text = (text or "").strip()
    if len(text) < 40:  # 너무 짧으면 원문 그대로
        return text

    pipe = _get_pipe()
    if pipe is not None:
        try:
            result = pipe(text[:1024], max_length=128, min_length=20, do_sample=False)
            summary = (result[0].get("summary_text") or "").strip()
            if summary:
                return summary
        except Exception:
            pass  # 실패 시 추출 요약으로 폴백
    return extractive_summary(text, max_sentences=max_sentences)


def pick_quotes(text: str, limit: int = 2) -> List[str]:
    """학생이 실제로 쓴 문장 중 인용하기 좋은 문장을 원문 그대로 고른다.
    (요약과 달리 문장을 변형하지 않으므로 '인용문'으로 쓸 수 있다)"""
    sents = split_sentences(text)
    if not sents:
        return []
    freq = _keywords(text)
    scored = []
    for s in sents:
        if len(s) < 12:  # 너무 짧은 문장은 인용 가치가 낮다
            continue
        words = re.findall(r"[가-힣A-Za-z]{2,}", s)
        if not words:
            continue
        score = sum(freq.get(w, 0) for w in words) / (len(words) ** 0.5)
        scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:limit]]


# ---------------------------------------------------------------- 양식 정의
# 일지 종류별 입력 항목. (키, 라벨, 자소서에서의 역할)
# 수업일지는 "오늘 무엇을 배웠나"보다 "어디서 막혔고 어떻게 풀었나"를 남긴다.
# 그래야 나중에 자기소개서의 문제 해결 경험으로 바로 쓸 수 있다.
#
# 라벨은 자소서 재료·AI·선생님 화면에서 칸 하나만 떼어 보여도 무엇인지
# 알 수 있게 소제목까지 붙여 둔다. 작성 화면에서는 소제목 아래에
# 짧은 안내(LESSON_UI)를 대신 보여 준다.
LESSON_FIELDS = [
    ("content", "수업 내용"),
    # 예전 양식의 칸을 다시 살렸다(2026-09-28). 같은 키라 예전에 써 둔 글이 그대로 이어진다.
    ("feeling", "수업을 통해 느낀 점"),
    ("problem", "해결하지 못한 내용 — 어려웠던 부분과 해결 방법·계획"),
    ("result", "해결하지 못한 내용 — 문제해결 과정 및 결과"),
    ("unsolved_lesson", "해결하지 못한 내용 — 느낀 점·교훈"),
    ("solved_problem", "해결한 내용 — 이해되지 않거나 어려웠던 내용"),
    ("solved_process", "해결한 내용 — 문제를 해결한 과정"),
    ("solved_lesson", "해결한 내용 — 느낀 점·교훈"),
]

# 작성 화면에서 칸을 묶는 소제목과 안내.
LESSON_SECTIONS = [
    {"key": "unsolved", "title": "수업시간에 해결하지 못한 내용", "hint": ""},
    {"key": "solved", "title": "수업시간에 해결 했던 내용",
     "hint": "이해가 되지 않거나 어려웠던 내용을 해결 작성하고 문제를 해결한 과정을 기록해 주세요."},
]
LESSON_UI = {
    "content": {"section": "", "label": "수업내용"},
    "feeling": {"section": "", "label": "수업을 통해 느낀 점"},
    "problem": {"section": "unsolved",
                "label": "1) 이해가 되지 않거나 어려웠던 부분을 작성하고, "
                         "문제를 해결하기 위한 방법과 계획을 기록해주세요."},
    "result": {"section": "unsolved",
               "label": "2) 문제해결 과정 및 결과 (이해하지 못 했거나 어려웠던 문제를 해결했을 경우 작성해주세요)"},
    "unsolved_lesson": {"section": "unsolved", "label": "3) 문제를 해결하면서 느낀점 또는 교훈"},
    "solved_problem": {"section": "solved", "label": "1) 이해되지 않거나 어려웠던 내용"},
    "solved_process": {"section": "solved", "label": "2) 문제를 해결한 과정"},
    "solved_lesson": {"section": "solved", "label": "3) 문제를 해결하면서 느낀점 또는 교훈"},
}

# 예전 수업일지 양식에만 있던 칸. 새로 쓰는 화면에는 없지만, 이미 써 둔
# 글은 읽기·자소서 재료·AI·선생님 화면에서 그대로 쓰인다(field_labels).
LESSON_LEGACY_FIELDS = [
    ("objective", "학습 목적"),
    ("goal", "학습 목표"),
    ("solution", "해결하기 위한 방법"),
]

DIARY_FIELDS = [
    ("memorable", "가장 기억에 남는 수업/활동/사건"),
    ("reason", "기억에 남는 이유"),
    ("lesson", "얻게 된 교훈 또는 깨달은 부분"),
    ("apply", "실천 및 적용할 수 있는 부분"),
]

# 외부 활동·자격증 공부 일지(2026-11-21 추가). 학교 밖 대회·봉사·캠프·현장 체험이나
# 자격증 공부를 적는다. 칸 이름이 다른 일지와 겹치지 않게 act_ 를 붙였다.
ACTIVITY_FIELDS = [
    ("act_name", "활동 또는 학습 이름(자격증 등)"),
    ("act_detail", "한 일·공부한 내용"),
    ("act_result", "결과·성과"),
    ("act_feeling", "느낀 점·배운 점"),
    ("act_plan", "앞으로의 계획"),
]

FIELDS = {"lesson": LESSON_FIELDS, "diary": DIARY_FIELDS, "activity": ACTIVITY_FIELDS}

KIND_LABEL = {"lesson": "수업일지", "diary": "학교생활일지", "activity": "외부활동/학습일지"}
# 작성 화면·목록에서 쓰는 순서
KIND_ORDER = ("diary", "lesson", "activity")

# 자소서 항목. 화면·내려받기·AI 재료찾기가 모두 이 순서를 따른다.
RESUME_TEMPLATES = {
    "strength": "자신의 강점을 강화시키고 약점을 관리했던 경험",
    "problem_solving": "직무와 관련된 역량을 키우던 중 자신이 맡았던 역할과 "
                       "문제 발생 시 해결했던 경험",
    "teamwork": "팀 활동에서 본인의 역할을 책임감 있게 수행했던 경험",
    "conflict": "팀/개인적으로 사람과의 관계에서 힘들었던 갈등 상황과 극복 경험",
    "rule": "팀/조직의 중요한 규정이나 지침, 원칙을 지키기 위해 노력한 경험",
    "sacrifice": "팀/조직의 이익을 위해 자신이 희생했던 경험",
    "challenge": "팀/개인적으로 도전과 목표를 성취했던 경험",
    "failure": "계획대로 되지 않았거나 실패했던 경험과, 그 과정에서 배웠던 경험",
    "weakness": "자신의 부족한 점과 이를 보완하기 위해 현재 하고 있는 노력",
    "learning": "새로운 지식이나 기술을 배우기 위해 스스로 노력했던 경험",
    "job_motive": "해당 직무(분야)를 선택하게 된 계기와 그 직무를 위해 준비해 온 것",
    "apply_motive": "회사에 지원한 이유(지원동기)",
    "future_goal": "입사 후 이루고 싶은 목표 (단기 1~3년 / 장기 5년 이후)",
}

# 예전 양식에만 있던 항목. 이미 쓴 학생의 글을 잃지 않으려고 이름만 남겨 둔다.
# 새로 고를 수는 없고, 내용이 있는 학생에게만 화면과 내려받기에 나타난다.
LEGACY_TEMPLATES = {
    "growth": "성장과정",
    "personality": "성격의 장/단점",
    "school_life": "학교생활",
}

ALL_TEMPLATES = {**RESUME_TEMPLATES, **LEGACY_TEMPLATES}

# 첫 항목. 어디선가 항목을 안 정하고 부를 때 쓴다.
DEFAULT_TEMPLATE = next(iter(RESUME_TEMPLATES))

# 자소서 항목별로 일지를 골라내는 단서 낱말.
# 형태소 분석기 없이 부분 일치로 찾으므로, 어미가 붙어도 걸리도록 어간만 적는다.
# (예: "맡" 이면 맡았다/맡아서/맡은 이 모두 걸린다)
RESUME_KEYWORDS = {
    "strength": [
        "강점", "장점", "잘하는", "잘한", "자신있", "자신 있", "특기",
        "약점", "단점", "부족", "보완", "고치", "연습", "노력", "극복",
    ],
    "problem_solving": [
        "문제", "오류", "에러", "고장", "안 되", "안되", "실패",
        "해결", "원인", "찾아", "고쳤", "수정", "다시 해", "방법",
        "실습", "과제", "프로젝트", "작업",
    ],
    "teamwork": [
        "팀", "조원", "모둠", "같이", "함께", "협력", "협업", "분담",
        "역할", "맡", "책임", "회의", "발표",
    ],
    "conflict": [
        "갈등", "다툼", "싸", "오해", "서운", "속상", "마찰", "불편",
        "화해", "사과", "풀렸", "대화", "이해하", "맞춰",
    ],
    "rule": [
        "규칙", "규정", "약속", "원칙", "지침", "매뉴얼",
        "안전", "질서", "정리", "지키", "준수", "챙기",
    ],
    "sacrifice": [
        "양보", "희생", "대신", "도와", "도움", "봉사", "남아서",
        "먼저", "배려", "챙겨", "맡아서",
    ],
    "challenge": [
        "도전", "목표", "대회", "자격증", "시험", "공모전", "준비",
        "성취", "해냈", "달성", "합격", "이뤘", "끝까지", "완성",
    ],
    "failure": [
        # 잘 안 된 일과 거기서 배운 것. 일지에 가장 많이 남는 대목이다.
        "실패", "안 됐", "안됐", "못했", "못 했", "망쳤", "틀렸",
        "아쉬", "후회", "부족했", "생각대로", "계획대로", "뜻대로",
        "다시 해", "다시 했", "그래서 배", "배웠", "깨달", "교훈",
    ],
    "weakness": [
        # 지금 고쳐 나가는 중인 것. '했다'가 아니라 '하고 있다'가 신호다.
        "부족", "약점", "단점", "모자", "서툴", "어려웠",
        "보완", "채우", "고치려", "나아지", "연습 중", "공부 중",
        "노력하고 있", "하고 있습니다", "매일", "꾸준",
    ],
    "learning": [
        # 시켜서가 아니라 스스로 찾아 배운 것
        "배우", "배웠", "익히", "익혔", "독학", "스스로", "혼자",
        "찾아보", "검색", "유튜브", "인강", "책을", "자료를",
        "자격증", "공부", "연습했", "따라 해", "만들어 봤",
    ],
    "job_motive": [
        # 이 분야를 고르게 된 까닭과 그동안 준비한 것
        "진로", "직무", "분야", "전공", "학과", "계기", "관심",
        "되고 싶", "꿈", "장래", "적성", "현장", "실습", "견학",
        "자격증", "준비", "취업",
    ],
    # 아래 둘은 회사와 미래에 관한 글이라 일지에 재료가 거의 없다.
    # 그래도 진로를 말한 대목이 있으면 참고가 되므로 넓게 잡아 둔다.
    "apply_motive": [
        "회사", "기업", "취업", "지원", "면접", "산업체", "현장실습",
        "직무", "진로", "일하고 싶",
    ],
    "future_goal": [
        "목표", "앞으로", "계획", "되고 싶", "이루", "꿈",
        "장래", "성장", "다짐", "노력하겠",
    ],
}

# 일지에서 재료를 찾기 어려운 항목. 화면에서 그 사실을 미리 알려준다.
# 회사와 미래에 관한 글이라, 지난 일을 적은 일지에는 단서가 거의 없다.
LOOSE_TOPICS = {"apply_motive", "future_goal"}

# 이 점수 미만이면 억지로 끼워 맞춘 것으로 보고 버린다.
MATCH_MIN_SCORE = 2


def score_text(text: str, keywords) -> tuple:
    """본문이 항목에 얼마나 맞는지 점수와 근거 낱말을 돌려준다."""
    body = (text or "").replace(" ", "")
    hits = []
    for word in keywords:
        if word.replace(" ", "") in body:
            hits.append(word)
    return len(hits), hits


def match_resume_topics(entries, limit_per_topic: int = 3):
    """일지 모음을 자소서 항목별로 분류한다.

    entries: [{id, kind, entry_date, field_key, field_label, text}, ...]
    각 항목마다 점수가 높은 순으로 골라 요약과 원문을 함께 돌려준다.
    요약은 문장을 새로 지어내지 않고 학생이 쓴 문장에서 뽑아낸다.
    """
    result = []
    for key, keywords in RESUME_KEYWORDS.items():
        scored = []
        for e in entries:
            text = (e.get("text") or "").strip()
            if len(text) < 20:      # 한두 마디는 자소서 재료가 되지 않는다
                continue
            score, hits = score_text(text, keywords)
            # 단서가 하나뿐이면 우연히 걸린 것일 가능성이 크다.
            # 억지로 채우면 엉뚱한 대목이 재료로 올라와 오히려 방해가 된다.
            if score < MATCH_MIN_SCORE:
                continue
            scored.append((score, e, hits))

        scored.sort(key=lambda x: (-x[0], -len(x[1].get("text", ""))))
        picked = scored[:limit_per_topic]

        result.append({
            "key": key,
            "label": ALL_TEMPLATES.get(key, key),
            "loose": key in LOOSE_TOPICS,   # 참고용으로 넓게 고른 항목
            "count": len(scored),
            "matches": [
                {
                    "journal_id": e["id"],
                    "entry_date": e["entry_date"],
                    "kind_label": KIND_LABEL.get(e.get("kind"), e.get("kind", "")),
                    "field_label": e.get("field_label", ""),
                    "summary": summarize(e["text"], max_sentences=2),
                    "original": e["text"],
                    "keywords": hits[:5],
                }
                for score, e, hits in picked
            ],
        })
    return result



def field_labels(kind: str) -> List[tuple]:
    """읽을 때 쓰는 칸 전부. 예전 양식의 칸도 뒤에 붙인다 — 이미 써 둔 글이
    양식이 바뀌었다는 이유로 재료·AI·선생님 화면에서 사라지면 안 된다."""
    if kind == "lesson":
        return LESSON_FIELDS + LESSON_LEGACY_FIELDS
    return FIELDS.get(kind, DIARY_FIELDS)


def input_fields(kind: str) -> List[dict]:
    """작성 화면에 보여 줄 칸. 수업일지는 소제목(section)과 안내 라벨을 함께 준다."""
    out = []
    for key, label in FIELDS.get(kind, DIARY_FIELDS):
        ui = LESSON_UI.get(key, {}) if kind == "lesson" else {}
        out.append({"key": key, "label": ui.get("label", label),
                    "full_label": label, "section": ui.get("section", "")})
    return out


def legacy_fields(kind: str) -> List[dict]:
    if kind != "lesson":
        return []
    return [{"key": k, "label": v} for k, v in LESSON_LEGACY_FIELDS]


# ---------------------------------------------------------------- 자소서 카테고리 · 직업군
# 일지에 달아 두는 "자기소개서 항목 카테고리". 자소서 항목(RESUME_TEMPLATES)
# 중 경험을 묻는 11개가 그대로 카테고리다 — 표를 따로 두면 두 곳의 이름이
# 어긋난다. 지원동기·입사 후 목표는 지난 일을 적는 일지와 맞지 않아
# 카테고리로 고르지 않고, 자소서 화면에서 AI 가 질문을 만들어 준다.
RESUME_CATEGORY_KEYS = [k for k in RESUME_TEMPLATES if k not in LOOSE_TOPICS]

# 표·그래프처럼 칸이 좁은 곳에 쓰는 짧은 이름(선생님 홈의 항목별 기록 분포·자소서 준비도).
RESUME_CATEGORY_SHORT = {
    "strength": "강점·약점 관리",
    "problem_solving": "직무역량·문제 해결",
    "teamwork": "팀 역할·책임",
    "conflict": "갈등 극복",
    "rule": "규정·원칙 지키기",
    "sacrifice": "조직 위한 희생",
    "challenge": "도전·목표 성취",
    "failure": "실패와 배움",
    "weakness": "부족한 점 보완",
    "learning": "스스로 배움",
    "job_motive": "직무 선택 계기",
}


def clean_categories(keys) -> List[str]:
    """아는 카테고리만, 정해진 순서대로, 겹치지 않게."""
    wanted = {str(k) for k in (keys or [])}
    return [k for k in RESUME_CATEGORY_KEYS if k in wanted]


# 희망 직업군. 채용 사이트의 직무 분류를 따른다. 단서 낱말은 일지에서
# "이 직업군과 이어지는 경험"을 찾는 데 쓴다(부분 일치라 어간만 적는다).
JOB_CATEGORIES = [
    ("planning", "기획·전략", ["기획", "전략", "계획", "분석", "아이디어", "제안", "사업"]),
    ("marketing", "마케팅·홍보·조사", ["마케팅", "홍보", "광고", "조사", "설문", "SNS", "브랜드", "캠페인"]),
    ("accounting", "회계·세무·재무", ["회계", "세무", "재무", "장부", "전산회계", "예산", "정산", "엑셀"]),
    ("hr", "인사·노무·HRD", ["인사", "노무", "채용", "면접", "교육", "상담", "리더"]),
    ("office", "총무·법무·사무", ["사무", "총무", "문서", "서류", "법", "행정", "엑셀", "컴퓨터활용"]),
    ("it", "IT·개발·데이터", ["프로그래", "코딩", "개발", "앱", "웹", "데이터", "파이썬", "자바", "C언어",
                             "서버", "네트워크", "보안", "알고리즘", "정보처리", "컴퓨터"]),
    ("design", "디자인", ["디자인", "포토샵", "일러스트", "그림", "드로잉", "색", "편집", "UI"]),
    ("sales", "영업·판매·무역", ["영업", "판매", "무역", "고객", "매장", "상품", "수출"]),
    ("cs", "고객상담·TM", ["상담", "고객", "전화", "응대", "친절", "안내", "민원"]),
    ("logistics", "구매·자재·물류", ["물류", "구매", "자재", "재고", "창고", "배송", "유통"]),
    ("md", "상품기획·MD", ["상품", "기획", "트렌드", "MD", "판매", "브랜드"]),
    ("transport", "운전·운송·배송", ["운전", "운송", "배송", "차량", "지게차", "면허"]),
    ("service", "서비스", ["서비스", "고객", "접객", "조리", "요리", "제과", "제빵", "미용", "호텔", "관광"]),
    ("production", "생산", ["생산", "공정", "가공", "선반", "밀링", "용접", "조립", "기계", "설비",
                            "품질", "CNC", "제조"]),
    ("construction", "건설·건축", ["건설", "건축", "토목", "설계", "도면", "캐드", "CAD", "측량", "인테리어"]),
    ("medical", "의료", ["의료", "간호", "보건", "병원", "환자", "응급"]),
    ("rnd", "연구·R&D", ["연구", "실험", "탐구", "분석", "측정", "논문", "과학"]),
    ("education", "교육", ["교육", "가르", "설명", "멘토", "튜터"]),
    ("media", "미디어·문화·스포츠", ["영상", "촬영", "방송", "미디어", "음악", "공연", "스포츠", "체육", "유튜브"]),
    ("finance", "금융·보험", ["금융", "은행", "보험", "투자", "경제", "증권"]),
    ("public", "공공·복지", ["공공", "공무원", "복지", "봉사", "지역", "사회"]),
]
JOB_LABEL = {k: label for k, label, _ in JOB_CATEGORIES}
JOB_KEYWORDS = {k: words for k, _, words in JOB_CATEGORIES}


def rank_topic_records(journals, topic: str, tagged_ids=(), job: str = "",
                       limit: int = 6) -> List[dict]:
    """자소서 항목 하나에 쓸 만한 일지를 순서대로 고른다.

    journals: [{id, kind, entry_date, title, passages:[{field_key, field_label, text}]}]

    순서:
      1) 학생이 그 일지에 이 카테고리를 직접 달아 둔 것 — 본인이 제일 잘 안다
      2) 희망 직업군의 단서 낱말이 나오는 것
      3) 항목 단서 낱말이 많이 나오는 것
    직접 단 것이 아니면 예전처럼 단서가 충분할 때만 올린다(억지로 채우지 않는다).
    점수가 같으면 최근 기록이 위로 온다.
    """
    tagged = set(tagged_ids or ())
    topic_kw = RESUME_KEYWORDS.get(topic, [])
    job_kw = JOB_KEYWORDS.get(job, [])
    scored = []
    for j in journals:
        passages = [p for p in (j.get("passages") or []) if (p.get("text") or "").strip()]
        if not passages:
            continue
        full = "\n".join(p["text"] for p in passages)
        is_tagged = j["id"] in tagged
        if not is_tagged and len(full.strip()) < 20:
            continue
        # 가장 잘 맞는 칸 하나를 대표로 보여 준다.
        best, best_score = passages[0], -1
        for p in passages:
            sc, _ = score_text(p["text"], topic_kw)
            if sc > best_score or (sc == best_score and len(p["text"]) > len(best["text"])):
                best, best_score = p, sc
        topic_score, topic_hits = score_text(full, topic_kw)
        job_score, job_hits = score_text(full, job_kw) if job_kw else (0, [])
        if not is_tagged and not (topic_score >= MATCH_MIN_SCORE
                                  or (topic_score >= 1 and job_score >= 1)):
            continue
        rank = (100 if is_tagged else 0) + min(job_score, 3) * 3 + topic_score
        scored.append((rank, str(j.get("entry_date") or ""), j, best,
                       topic_hits, job_hits, is_tagged))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    out = []
    for _rank, _date, j, best, topic_hits, job_hits, is_tagged in scored[:limit]:
        out.append({
            "journal_id": j["id"],
            "entry_date": j.get("entry_date") or "",
            "kind": j.get("kind"),
            "kind_label": KIND_LABEL.get(j.get("kind"), j.get("kind", "")),
            "title": j.get("title") or "",
            "field_label": best.get("field_label", ""),
            "summary": summarize(best["text"], max_sentences=2),
            "original": best["text"],
            "keywords": (topic_hits + [w for w in job_hits if w not in topic_hits])[:6],
            "tagged": is_tagged,
            "job_keywords": job_hits[:4],
        })
    return out


# ---------------------------------------------------------------- 변환기
def build_teacher_summary(kind: str, content: Dict[str, str]) -> List[dict]:
    """선생님용: 항목별 요약 목록.
    각 항목은 요약문과 함께 '원문'을 들고 있어, 클릭하면 원문을 펼쳐볼 수 있다.
    (예전에 함께 주던 '생활기록부 초안'은 2026-10 에 없앴다.)"""
    items = []
    for key, label in field_labels(kind):
        original = (content.get(key) or "").strip()
        if not original:
            continue
        items.append(
            {
                "field": key,
                "label": label,
                "summary": summarize(original, max_sentences=2),
                "original": original,
            }
        )
    return items


# ── 자소서 말투 다듬기 ─────────────────────────────────────
#
# 일지는 학생이 편하게 쓰는 글이라 줄임말과 구어체가 섞인다.
# 그 문장을 그대로 자소서에 옮기면 서류로 보이지 않는다.
# 여기서는 두 가지를 한다.
#   1) 서류에 넣으면 안 되는 말을 걸러낸다
#   2) 구어체를 '~습니다' 로 단정하게 바꾼다
#
# 뜻을 바꾸지는 않는다. 학생이 겪은 일은 학생의 것이고, 우리는 말투만
# 손본다. 걸러낸 자리는 지우지 않고 알려 주어 학생이 직접 고치게 한다.

# 서류에 그대로 두면 안 되는 말. 후기 검열보다 넓게 잡는다.
# 자소서는 남에게 보이는 서류라 '조금 거친 정도'도 걸러야 한다.
_RESUME_BLOCK = [
    # 욕설·비속어
    r"시[1i]?발", r"씨발", r"ㅅㅂ", r"ㅆㅂ", r"병신", r"ㅂㅅ", r"지랄", r"ㅈㄹ",
    r"개새", r"새끼", r"ㅈ같", r"좆", r"미친", r"꺼져", r"닥쳐", r"엿먹",
    r"찌질", r"멍청", r"등신", r"짜증", r"빡치", r"빡침", r"열받", r"개같",
    r"뒤지", r"디지", r"쳐먹", r"싸가지", r"재수없", r"밥맛",
    # 남을 깎아내리는 말
    r"무능", r"쓰레기", r"최악", r"한심", r"무시했", r"바보",
]
_RESUME_BLOCK_RE = re.compile("|".join(_RESUME_BLOCK))

# 구어체·줄임말을 서류 말투로 바꾼다. 앞이 긴 것부터 적어야
# '넘많이' 가 '넘' 으로 먼저 바뀌는 일이 없다.
_RESUME_REWRITE = [
    # 줄임말·인터넷말
    (r"어쩔\s*수\s*없이", "부득이하게"),
    (r"엄청\s*나게|엄청|되게|겁나|존나|넘\s*나|너무너무", "매우"),
    (r"짱\s*(?=[가-힣])", "매우 "),
    (r"쫌", "조금"),
    (r"좀\s*더", "조금 더"),
    (r"진짜로|진짜|리얼로|레알", "실제로"),
    (r"암튼|아무튼|여튼", "결과적으로"),
    (r"근데", "그러나"),
    (x_ := r"그래서\s*그런지", "그로 인해"),
    (r"막\s*(?=[가-힣])", ""),
    (r"뭔가\s*", ""),
    (r"좀\s*(?=[가-힣])", ""),
    (r"팀플", "팀 과제"),
    (r"쌤", "선생님"),
    (r"애들", "친구들"),
    (r"애가", "학생이"),
    (r"걔|쟤", "그 친구"),
    (r"핵\s*(?=[가-힣])", ""),
    (r"ㅋ+|ㅎ+|ㅠ+|ㅜ+|ㅡㅡ", ""),
    # 말끝
    (r"했음", "했습니다"),
    (r"됐음", "되었습니다"),
    (r"같음", "같습니다"),
    (r"인듯|인 듯", "인 것 같습니다"),
]
_RESUME_REWRITE_RE = [(re.compile(a), b) for a, b in _RESUME_REWRITE]

# 반말·구어체 종결을 '~습니다' 로 바꾼다. (문장 끝에서만)
# 위에서부터 차례로 보므로, 겹치는 것은 긴 쪽을 앞에 둔다.
_POLITE_TAIL_RAW = [
    ("되었어요", "되었습니다"), ("됐어요", "되었습니다"), ("됐다", "되었습니다"),
    ("했어요", "했습니다"), ("했었다", "했습니다"), ("했다", "했습니다"),
    ("봤어요", "보았습니다"), ("봤다", "보았습니다"),
    ("싶어요", "싶습니다"), ("싶다", "싶습니다"),
    ("같아요", "같습니다"), ("같다", "같습니다"),
    ("이에요", "입니다"), ("예요", "입니다"), ("이야", "입니다"),
    ("이다", "입니다"), ("였다", "였습니다"),
    ("났다", "났습니다"), ("왔다", "왔습니다"), ("갔다", "갔습니다"),
    ("었다", "었습니다"), ("았다", "았습니다"),
    ("한다", "합니다"), ("된다", "됩니다"),
    ("어요", "습니다"), ("아요", "습니다"),
]
_POLITE_TAIL = [(re.compile(re.escape(a) + r"([.]?)$"), b)
                for a, b in _POLITE_TAIL_RAW]


def _syl(ch: str):
    """한글 음절이면 (초성·중성 묶음 시작 코드, 종성 번호), 아니면 None."""
    code = ord(ch) - 0xAC00
    if 0 <= code < 11172:
        return ch, code % 28
    return None


def _with_final(ch: str, final: int) -> str:
    code = ord(ch) - 0xAC00
    return chr(0xAC00 + code - code % 28 + final)


_FINAL_N, _FINAL_L, _FINAL_B = 4, 8, 17


def formal_ending(sentence: str) -> str:
    """'~다.' 로 끝나는 문장(해라체)을 '~습니다/~ㅂ니다.' 로 바꾼다.

    AI 초안이 일지 말투를 따라 '생각했다.' '싶다.' 로 끝나는 일이 있어
    (2026-11-19 사용자 신고) 말끝만 기계적으로 고친다. 뜻은 건드리지 않는다.
      했다→했습니다  싶다→싶습니다  중요하다→중요합니다  한다→합니다
      먹는다→먹습니다  만든다→만듭니다  길다→깁니다
    이미 '니다' 로 끝나거나 '다' 로 끝나지 않으면 그대로 둔다.
    """
    s = (sentence or "").rstrip()
    m = re.search(r"([가-힣])다([.!]?)$", s)
    if not m:
        return sentence
    head, prev, punct = s[:m.start(1)], m.group(1), m.group(2)
    before = _syl(head[-1]) if head else None
    if prev == "니" and before and (head.endswith("습") or before[1] == _FINAL_B):
        return sentence       # 이미 '습니다/합니다'. '아니다' 는 아래에서 '아닙니다' 로.
    final = _syl(prev)[1]
    if prev == "는" and before and before[1] != 0:
        new = head + "습니다"                                    # 먹는다→먹습니다
    elif final == 0:
        new = head + _with_final(prev, _FINAL_B) + "니다"      # 하다→합니다
    elif final in (_FINAL_N, _FINAL_L):
        new = head + _with_final(prev, _FINAL_B) + "니다"      # 한다→합니다, 길다→깁니다
    else:
        new = head + prev + "습니다"                             # 했다→했습니다
    return new + punct.replace("!", ".")


# 합쇼체 글에서 '나는'·'내가' 는 어색하다. 앞뒤가 띄어진 낱말일 때만 바꾼다
# ('안내가'·'나는다' 같은 다른 낱말 속 글자는 건드리지 않는다).
_HUMBLE_PRONOUN = [
    (re.compile(r"(?<![가-힣])" + a + r"(?=[\s,.]|$)"), b)
    for a, b in [("나는", "저는"), ("나도", "저도"), ("나를", "저를"), ("나에게", "저에게"),
                 ("나의", "저의"), ("나만의", "저만의"), ("내가", "제가")]
    # '내' 하나는 '학교 내 활동' 처럼 '안' 이라는 뜻도 있어 바꾸지 않는다.
]


# 첫 문장이 문항을 되풀이하는 예고("~경험을 말씀드리겠습니다.")면 뺀다(2026-11-19 신고).
# 자소서는 첫 줄이 가장 잘 읽히는 자리라, 내용 없는 문장으로 쓰면 손해다.
_LEAD_IN = re.compile(
    r"^[^.!?\n]{0,120}(말씀드리겠습니다|말씀드리고자 합니다|소개하겠습니다|소개하고자 합니다|"
    r"이야기하겠습니다|이야기하고자 합니다|적어 보겠습니다|서술하겠습니다)\.\s*")


def drop_lead_in(text: str) -> str:
    t = (text or "").lstrip()
    m = _LEAD_IN.match(t)
    if m and len(t) - m.end() >= 50:       # 뒤에 본문이 충분히 남을 때만
        return t[m.end():]
    return text


def formalize_text(text: str) -> str:
    """글 전체의 문장 끝을 '~습니다' 로 맞춘다. 낱말은 바꾸지 않는다."""
    text = drop_lead_in(text or "")
    for pat, rep in _HUMBLE_PRONOUN:
        text = pat.sub(rep, text)
    # 문장부호 뒤 공백·줄바꿈을 그대로 남기며 나눈다(쉼표·짧은 문장도 보존).
    parts = re.split(r"((?<=[.!?])\s+|\n)", text)
    return "".join(p if i % 2 else formal_ending(p) for i, p in enumerate(parts))


def polish_sentence(sentence: str) -> str:
    """문장 하나를 자소서 말투로 다듬는다. 뜻은 건드리지 않는다."""
    s = (sentence or "").strip()
    if not s:
        return ""

    for pat, rep in _RESUME_REWRITE_RE:
        s = pat.sub(rep, s)

    # 반말·구어체 종결을 '~습니다' 로 바꾼다.
    # 앞이 긴 것부터 손봐야 '됐어요' 가 '어요' 에 먼저 걸리지 않는다.
    for pat, rep in _POLITE_TAIL:
        m = pat.search(s)
        if m:
            s = s[:m.start()] + rep + (m.group(1) or "")
            break
    else:
        s = formal_ending(s)    # 표에 없는 '~다'(중요하다·느꼈다 등)

    # 느낌표·물음표는 서류에 어울리지 않는다.
    s = re.sub(r"[!?]+", ".", s)
    # 다듬는 과정에서 생긴 겹공백 정리
    s = re.sub(r"\s{2,}", " ", s).strip()

    if s and not s.endswith((".", "다", "요")):
        s += "."
    return s


def polish_resume_text(text: str) -> dict:
    """자소서 본문을 다듬는다.

    반환: {"text": 다듬은 글, "changed": 바뀌었는지, "blocked": [걸린 말],
           "notes": [학생에게 알릴 말]}

    걸린 말을 몰래 지우지 않는다. 무엇이 왜 걸렸는지 알려 주고
    고치는 것은 학생이 하게 한다. 자기 글이기 때문이다.
    """
    original = (text or "").strip()
    if not original:
        return {"text": "", "changed": False, "blocked": [], "notes": []}

    blocked = sorted(set(_RESUME_BLOCK_RE.findall(original)))
    # findall 은 묶음이 있으면 묶음만 준다. 실제로 걸린 대목을 다시 찾는다.
    blocked = sorted({m.group(0) for m in _RESUME_BLOCK_RE.finditer(original)})

    lines = []
    for para in original.replace("\r\n", "\n").split("\n"):
        if not para.strip():
            lines.append("")
            continue
        sents = [polish_sentence(x) for x in split_sentences(para)]
        lines.append(" ".join(x for x in sents if x))
    polished = "\n".join(lines).strip()

    notes = []
    if blocked:
        notes.append(
            "서류에 어울리지 않는 표현이 있습니다: "
            + ", ".join(blocked[:5])
            + ". 다른 말로 바꿔 주세요."
        )
    if polished != original and not blocked:
        notes.append("구어체를 서류 말투로 다듬었습니다. 뜻이 맞는지 확인해 주세요.")

    return {
        "text": polished,
        "changed": polished != original,
        "blocked": blocked,
        "notes": notes,
    }


def build_resume(kind: str, content: Dict[str, str], template: str = "school_life") -> dict:
    """학생용: 선택한 자소서 항목 양식에 맞춰 초안을 만들고, 인용 가능한 문장을 뽑는다.

    반환: {"template", "template_label", "text", "quotes":[{text, field, label}]}
    """
    title = ALL_TEMPLATES.get(template, RESUME_TEMPLATES[DEFAULT_TEMPLATE])
    labels = dict(field_labels(kind))

    # 인용문: 학생이 쓴 문장 원문 그대로 (변형하지 않음)
    quotes: List[dict] = []
    for key, label in field_labels(kind):
        original = (content.get(key) or "").strip()
        if not original:
            continue
        for q in pick_quotes(original, limit=1):
            quotes.append({"text": q, "field": key, "label": label})

    # 본문 구성: 항목 성격에 맞게 [상황 → 행동 → 결과/배움] 흐름으로 배치
    if kind == "lesson":
        order = ["content", "problem", "solution", "result", "unsolved_lesson",
                 "solved_problem", "solved_process", "solved_lesson", "feeling"]  # 느낀 점은 마무리에
    elif kind == "activity":
        order = ["act_name", "act_detail", "act_result", "act_feeling", "act_plan"]
    else:
        order = ["memorable", "reason", "lesson", "apply"]

    paras: List[str] = []
    for key in order:
        original = (content.get(key) or "").strip()
        if not original:
            continue
        summary = summarize(original, max_sentences=2)
        if not summary:
            continue
        label = labels.get(key, "")
        paras.append(f"[{label}] {summary}")

    intro = f"■ 자기소개서 항목: {title}\n\n"
    body = "\n\n".join(paras) if paras else "작성된 내용이 없습니다."

    if quotes:
        cite = "\n\n■ 인용 가능한 내 문장\n" + "\n".join(
            f'· "{q["text"]}" ({q["label"]})' for q in quotes
        )
    else:
        cite = ""

    return {
        "template": template,
        "template_label": title,
        "text": intro + body + cite,
        "quotes": quotes,
    }


# ---------------------------------------------------------------- 리뷰 자동 검열
# 욕설·비방 표현. 자모 분리형(ㅅㅂ 등)과 우회 표기도 함께 잡는다.
_ABUSE_PATTERNS = [
    r"시[1i]?발", r"씨발", r"ㅅㅂ", r"ㅆㅂ", r"병신", r"ㅂㅅ", r"지랄", r"ㅈㄹ",
    r"개새", r"새끼", r"ㅈ같", r"좆", r"미친놈", r"미친년", r"꺼져", r"닥쳐",
    r"죽어라", r"죽어버", r"디져", r"뒤져", r"엿먹", r"찌질", r"멍청이", r"등신",
    r"쓰레기\s*학교", r"망해라", r"불태", r"패\s*버리",
]
_ABUSE_RE = re.compile("|".join(_ABUSE_PATTERNS))

# 개인 지목 저격 의심: 교사 호칭 '과 함께' 부정적 표현이 가까이 있을 때만 잡는다.
# (칭찬 리뷰의 "선생님들이 친절해서"까지 걸리면 안 되므로 부정어를 필수 조건으로 둔다)
_TITLE = r"(선생님?|쌤|교사|담임|교장|교감)"
_NEGATIVE = r"(최악|싫|짜증|무시|차별|편애|폭언|막말|욕|때리|괴롭|이상해|별로|끔찍|혐오)"
_TARGET_RE = re.compile(_TITLE + r"[^.!?\n]{0,20}" + _NEGATIVE)


def moderate_review(content: str, rating: int = 3) -> tuple:
    """리뷰 자동 검열. (보류할지, 사유) 를 돌려준다.

    악성으로 판단되면 자동 '보류(held)' 처리되어 공개되지 않고,
    선생님이 확인 후 보류 해제하거나 삭제한다.
    """
    text = (content or "").strip()
    if not text:
        return False, ""

    # 1) 욕설·비방 표현
    if _ABUSE_RE.search(text):
        return True, "욕설 또는 비방으로 의심되는 표현이 포함되어 있습니다."

    # 2) 같은 글자·문장부호 반복 (ㅋㅋㅋㅋㅋㅋ, !!!!!! 등 도배성)
    if re.search(r"(.)\1{7,}", text):
        return True, "같은 문자가 반복되는 도배성 내용으로 의심됩니다."

    # 3) 매우 낮은 평점 + 근거 없이 짧은 비난
    if rating <= 2 and len(text) < 15:
        return True, "낮은 평점에 비해 내용이 짧아 확인이 필요합니다."

    # 4) 특정 교사 지목 + 부정적 표현
    if _TARGET_RE.search(text):
        return True, "특정 인물에 대한 부정적 내용으로 보여 확인이 필요합니다."

    # 5) 연락처·링크 등 부적절한 정보
    if re.search(r"01[016-9][-\s]?\d{3,4}[-\s]?\d{4}|https?://", text):
        return True, "연락처 또는 외부 링크가 포함되어 있습니다."

    return False, ""


# ---------------------------------------------------------------- 키워드·주제 추출
# 조사/어미 제거용 (한국어 형태소 분석기 없이 명사 어근을 최대한 뽑는다)
_PARTICLES = (
    "으로써", "으로서", "에서는", "에게서", "이라고", "라고는", "부터는", "까지는",
    "으로", "에서", "에게", "한테", "보다", "처럼", "만큼", "라고", "이라", "든지",
    "이나", "거나", "면서", "지만", "는데", "는것", "하는", "했던", "하고", "이고",
    "과의", "와의", "의", "을", "를", "이", "가", "은", "는", "에", "도", "만",
    "과", "와", "로", "께", "야", "랑", "듯", "들", "씩", "쯤", "께서",
)

_KW_STOP = {
    "오늘", "내일", "어제", "이번", "다음", "정말", "진짜", "너무", "매우", "조금",
    "그리고", "하지만", "그래서", "그러나", "때문", "통해", "대해", "위해", "가장",
    "생각", "부분", "경우", "정도", "시간", "사람", "우리", "자신", "본인", "여러",
    "많이", "다시", "계속", "먼저", "함께", "모두", "다른", "같은", "이런", "그런",
    "끝까지", "중요성", "덕분", "이유", "이번주", "동안", "이후", "이전",
    # 의존명사·기능어
    "것을", "것이", "것은", "것도", "것과", "이를", "그를", "저를", "무엇", "어떤",
    "이것", "그것", "저것", "여기", "거기", "저기", "누구", "언제", "어디", "얼마",
    "하나", "여러", "각각", "모든", "다양", "일부", "대부분", "특히", "또한", "그런데",
    "관련", "대한", "위한", "따라", "통한", "의해", "인해", "그때", "당시", "이제",
    # 수업 일지 상투어 (변별력 없음)
    "개념", "원리", "실제", "적용", "이해", "목적", "목표", "과정", "방법", "결과",
    "능력", "기르", "향상", "배운", "학습", "내용을", "이번",
    "수업", "학교", "일지", "내용", "활동",  # 너무 흔해 변별력이 없는 말
}


# 동사·형용사 어미. 명사 어근만 남기기 위해 잘라낸다.
_VERB_TAILS = (
    "하였습니다", "했습니다", "되었습니다", "됐습니다", "이었습니다", "였습니다",
    "있었습니다", "없었습니다", "겠습니다", "았습니다", "었습니다", "습니다",
    "합니다", "됩니다", "입니다", "했다", "한다", "된다", "이다",
    "하는", "하고", "하지", "해서", "했던", "하며", "하면", "하기", "되는", "되어",
    "시키는", "시키기", "시켰", "시키", "시켜", "시킨",
    "하였", "하게", "되게", "되기", "받는", "받기", "당하",
    "이라는", "라는", "이라", "다는", "으며", "면서",
    "고자", "려고", "으려", "도록", "면서도", "지만",
)
def _has_ss_final(word: str) -> bool:
    """받침이 'ㅆ'인 글자가 있으면 동사 활용형(했/됐/느꼈/왔...)으로 본다.
    한글 음절을 분해해 종성 인덱스 20(ㅆ)인지 확인한다."""
    for ch in word:
        code = ord(ch) - 0xAC00
        if 0 <= code <= 11171 and code % 28 == 20:
            return True
    return False


def _root(word: str) -> str:
    """조사·어미를 떼어 명사 어근에 가깝게 만든다.
    '향상시키고자' 처럼 어미가 겹친 경우를 위해 변화가 없을 때까지 반복한다."""
    w = word
    for _ in range(4):
        prev = w
        w = _strip_once(w)
        if w == prev:
            break
    return w


def _strip_once(w: str) -> str:
    for t in _VERB_TAILS:
        if len(w) > len(t) + 1 and w.endswith(t):
            w = w[: -len(t)]
            break
    for p in sorted(_PARTICLES, key=len, reverse=True):
        if len(w) > len(p) + 1 and w.endswith(p):
            w = w[: -len(p)]
            break
    # 연결어미 한 글자 (발견해→발견, 노력하며→노력하)
    if len(w) > 2 and w[-1] in "해고며서":
        w = w[:-1]
    # 접미사 '적' (논리적→논리, 적극적→적극)
    if len(w) > 2 and w.endswith("적"):
        w = w[:-1]
    # 어간에 남은 '하'/'되' (노력하→노력, 발전되→발전)
    if len(w) > 2 and w[-1] in "하되":
        w = w[:-1]
    return w


def extract_keywords(text: str, limit: int = 6) -> List[str]:
    """글에서 핵심 키워드(명사 위주)를 빈도순으로 뽑는다."""
    words = re.findall(r"[가-힣]{2,}", text or "")
    freq: Dict[str, int] = {}
    for w in words:
        root = _root(w)
        if len(root) < 2 or root in _KW_STOP:
            continue
        # 활용형 잔여물 제외 (받침 ㅆ = 과거·축약형)
        if _has_ss_final(root):
            continue
        # 3글자 이상이면서 '다'로 끝나면 동사·형용사 종결형 (만든다, 중요하다)
        if len(root) >= 3 and root.endswith("다"):
            continue
        freq[root] = freq.get(root, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    return [w for w, _ in ranked[:limit]]


# 생활기록부·자소서에서 자주 쓰이는 역량 주제. (주제키, 라벨, 신호어)
TOPICS = [
    ("problem", "문제 해결", ["문제", "오류", "고장", "원인", "해결", "수정", "점검", "개선", "트러블", "디버깅", "실패", "보완"]),
    ("teamwork", "협업·팀워크", ["조원", "팀원", "협력", "협동", "함께", "역할분담", "분담", "모둠", "조별", "팀장", "소통", "의견"]),
    ("leadership", "리더십", ["리더", "팀장", "반장", "이끌", "주도", "설득", "제안", "책임감", "대표"]),
    ("challenge", "도전·목표", ["도전", "목표", "대회", "준비", "연습", "노력", "끝까지", "포기", "성취", "달성", "자격증", "시험"]),
    ("skill", "실습·기술 역량", ["실습", "장비", "기계", "프로그램", "코드", "회로", "설계", "제작", "측정", "용접", "조리", "디자인", "실기"]),
    ("career", "진로·취업", ["진로", "취업", "직무", "현장", "면접", "인턴", "기업", "산업체", "직업", "포트폴리오"]),
    ("attitude", "성실·태도", ["성실", "꾸준", "습관", "지각", "출석", "규칙", "약속", "정리", "준비물", "마무리"]),
    ("care", "배려·봉사", ["배려", "봉사", "도움", "도와", "나눔", "친구", "후배", "선배", "존중", "양보"]),
    ("growth", "성찰·성장", ["깨달", "배웠", "느꼈", "반성", "성장", "달라", "변화", "다짐", "앞으로"]),
]

TOPIC_LABEL = {k: label for k, label, _ in TOPICS}


def match_topics(text: str) -> List[str]:
    """글에 어떤 역량 주제가 담겨 있는지 판별한다(복수 가능)."""
    t = text or ""
    hits = []
    for key, _label, signals in TOPICS:
        if any(sig in t for sig in signals):
            hits.append(key)
    return hits


def topic_excerpt(text: str, topic_key: str, limit: int = 2) -> List[str]:
    """해당 주제의 신호어가 들어 있는 문장만 원문 그대로 뽑는다."""
    signals = next((s for k, _l, s in TOPICS if k == topic_key), [])
    out = []
    for sent in split_sentences(text):
        if any(sig in sent for sig in signals):
            out.append(sent)
            if len(out) >= limit:
                break
    return out
