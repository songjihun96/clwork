"""자기소개서 문항 13개·예전 문항·희망 직업군 21개와, AI 없이 기록에서 재료를 찾는 규칙(2026-12-06).

기록해 hs-portal/diary-backend/app/ai.py 의 RESUME_TEMPLATES·LEGACY_TEMPLATES·RESUME_KEYWORDS·LOOSE_TOPICS·
JOB_CATEGORIES·match_resume_topics·rank_topic_records·extractive_summary 를 그대로 옮겼다(문구·순서 그대로).
서로 다른 서버·DB 라 기록해 코드를 import 하지 않는다.
※ 기록해 쪽 문구·순서가 바뀌면 여기도 함께 고쳐야 한다(tests/test_cover_letters.py 가 어긋남을 잡는다).

출근해에서 다른 점
  · 재료는 출근해 기록 가운데 본인의 업무일지(work)·자기개발일지(selfdev)만 쓴다(회의록 제외).
  · 학생이 기록에 단 자소서 항목(records.resume_categories, resume_categories.py 11개)이 기록해의 '일지 태그' 자리다.
  · 응답 칸 이름은 기록해 화면을 그대로 옮기려고 journal_id 를 쓴다(값은 출근해 records.id).
"""
from __future__ import annotations

import re
from typing import Dict, List

from .content import KIND_LABEL

# 자소서 항목. 화면·내려받기·AI 재료찾기가 모두 이 순서를 따른다. (기록해 RESUME_TEMPLATES 그대로)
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

# 예전 양식에만 있던 항목(기록해 그대로). 새로 고를 수는 없고, 내용이 있으면 화면·내려받기에 나타난다.
LEGACY_TEMPLATES = {
    "growth": "성장과정",
    "personality": "성격의 장/단점",
    "school_life": "학교생활",
}

ALL_TEMPLATES = {**RESUME_TEMPLATES, **LEGACY_TEMPLATES}

# 자소서 항목별로 기록을 골라내는 단서 낱말(기록해 그대로). 부분 일치라 어간만 적는다.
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
        "실패", "안 됐", "안됐", "못했", "못 했", "망쳤", "틀렸",
        "아쉬", "후회", "부족했", "생각대로", "계획대로", "뜻대로",
        "다시 해", "다시 했", "그래서 배", "배웠", "깨달", "교훈",
    ],
    "weakness": [
        "부족", "약점", "단점", "모자", "서툴", "어려웠",
        "보완", "채우", "고치려", "나아지", "연습 중", "공부 중",
        "노력하고 있", "하고 있습니다", "매일", "꾸준",
    ],
    "learning": [
        "배우", "배웠", "익히", "익혔", "독학", "스스로", "혼자",
        "찾아보", "검색", "유튜브", "인강", "책을", "자료를",
        "자격증", "공부", "연습했", "따라 해", "만들어 봤",
    ],
    "job_motive": [
        "진로", "직무", "분야", "전공", "학과", "계기", "관심",
        "되고 싶", "꿈", "장래", "적성", "현장", "실습", "견학",
        "자격증", "준비", "취업",
    ],
    "apply_motive": [
        "회사", "기업", "취업", "지원", "면접", "산업체", "현장실습",
        "직무", "진로", "일하고 싶",
    ],
    "future_goal": [
        "목표", "앞으로", "계획", "되고 싶", "이루", "꿈",
        "장래", "성장", "다짐", "노력하겠",
    ],
}

# 기록에서 재료를 찾기 어려운 항목(회사·미래에 관한 글). 태그 대상이 아니고 picked_records 에도 넣지 않는다.
LOOSE_TOPICS = {"apply_motive", "future_goal"}

# 이 점수 미만이면 억지로 끼워 맞춘 것으로 보고 버린다.
MATCH_MIN_SCORE = 2

# 희망 직업군(기록해 JOB_CATEGORIES 그대로). (키, 이름, 단서 낱말)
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

# 재료로 쓰는 기록 종류(회의록 제외).
MATERIAL_KINDS = ("work", "selfdev")


def templates_meta() -> List[dict]:
    return [{"key": k, "label": v} for k, v in RESUME_TEMPLATES.items()]


def legacy_meta() -> List[dict]:
    return [{"key": k, "label": v} for k, v in LEGACY_TEMPLATES.items()]


def jobs_meta() -> List[dict]:
    return [{"key": k, "label": label} for k, label, _ in JOB_CATEGORIES]


# ── 요약(AI 아님, 기록해 extractive_summary 그대로) ──────────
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
    out: List[str] = []
    for p in parts:
        if len(p) > 160 and "," in p:
            out.extend([q.strip() for q in p.split(",") if q.strip()])
        else:
            out.append(p)
    return [s for s in out if len(s) >= 5]


def _keywords(text: str) -> Dict[str, int]:
    freq: Dict[str, int] = {}
    for w in re.findall(r"[가-힣A-Za-z]{2,}", text):
        if w not in _STOPWORDS:
            freq[w] = freq.get(w, 0) + 1
    return freq


def summarize(text: str, max_sentences: int = 2) -> str:
    """학생이 쓴 문장에서 핵심 문장을 골라낸다(새 문장을 짓지 않는다)."""
    text = (text or "").strip()
    if len(text) < 40:
        return text
    sents = split_sentences(text)
    if not sents:
        return ""
    if len(sents) == 1:
        return sents[0]
    max_sentences = max(1, min(max_sentences, len(sents) - 1))
    freq = _keywords(text)
    scored = []
    for i, s in enumerate(sents):
        words = re.findall(r"[가-힣A-Za-z]{2,}", s)
        if not words:
            continue
        score = sum(freq.get(w, 0) for w in words) / (len(words) ** 0.5)
        if i == 0:
            score *= 1.15
        scored.append((score, i, s))
    scored.sort(key=lambda x: -x[0])
    picked = sorted(scored[:max_sentences], key=lambda x: x[1])
    return " ".join(s for _, _, s in picked)


# ── 재료 찾기(기록해 그대로) ─────────────────────────────────
def score_text(text: str, keywords) -> tuple:
    """본문이 항목에 얼마나 맞는지 점수와 근거 낱말."""
    body = (text or "").replace(" ", "")
    hits = [w for w in keywords if w.replace(" ", "") in body]
    return len(hits), hits


def match_resume_topics(entries, limit_per_topic: int = 3):
    """기록 칸 모음을 자소서 항목별로 분류한다(topic 을 안 줬을 때).

    entries: [{id, kind, entry_date, field_key, field_label, text}, ...]
    """
    result = []
    for key, keywords in RESUME_KEYWORDS.items():
        scored = []
        for e in entries:
            text = (e.get("text") or "").strip()
            if len(text) < 20:
                continue
            score, hits = score_text(text, keywords)
            if score < MATCH_MIN_SCORE:
                continue
            scored.append((score, e, hits))
        scored.sort(key=lambda x: (-x[0], -len(x[1].get("text", ""))))
        picked = scored[:limit_per_topic]
        result.append({
            "key": key,
            "label": ALL_TEMPLATES.get(key, key),
            "loose": key in LOOSE_TOPICS,
            "count": len(scored),
            "matches": [{
                "journal_id": e["id"],
                "entry_date": e["entry_date"],
                "kind_label": KIND_LABEL.get(e.get("kind"), e.get("kind", "")),
                "field_label": e.get("field_label", ""),
                "summary": summarize(e["text"], max_sentences=2),
                "original": e["text"],
                "keywords": hits[:5],
            } for score, e, hits in picked],
        })
    return result


def rank_topic_records(journals, topic: str, tagged_ids=(), job: str = "", limit: int = 6) -> List[dict]:
    """자소서 항목 하나에 쓸 만한 기록을 순서대로 고른다.

    journals: [{id, kind, entry_date, title, passages:[{field_key, field_label, text}]}]
    순서: 1) 학생이 그 항목을 직접 달아 둔 기록 2) 희망 직업군 단서 3) 항목 단서. 같으면 최근 것.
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
        best, best_score = passages[0], -1
        for p in passages:
            sc, _ = score_text(p["text"], topic_kw)
            if sc > best_score or (sc == best_score and len(p["text"]) > len(best["text"])):
                best, best_score = p, sc
        topic_score, topic_hits = score_text(full, topic_kw)
        job_score, job_hits = score_text(full, job_kw) if job_kw else (0, [])
        if not is_tagged and not (topic_score >= MATCH_MIN_SCORE or (topic_score >= 1 and job_score >= 1)):
            continue
        rank = (100 if is_tagged else 0) + min(job_score, 3) * 3 + topic_score
        scored.append((rank, str(j.get("entry_date") or ""), j, best, topic_hits, job_hits, is_tagged))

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
