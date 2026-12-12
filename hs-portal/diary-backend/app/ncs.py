"""일지 → NCS 직업기초능력 해시태그(2026-10-31).

일지 글에 나온 낱말을 보고 10개 직업기초능력 중 어떤 능력과 맞닿아 있는지 **추정**해 #해시태그로 붙인다.

  · AI 를 쓰지 않는다 — 저장·조회할 때마다 서버 안에서 계산한다(외부 전송·비용 없음, 일지를 고치면 바로 다시 계산).
    그래서 DB 에 따로 저장하지 않는다.
  · 근거가 있어야 붙인다 — 태그마다 그 낱말이 나온 문장(근거)을 함께 돌려준다. 점수가 기준(2점)에 못 미치면 붙이지 않는다.
  · 한 일지에 최대 3개. 공식 평가가 아니라 '글 속 낱말로 추정한 것'이라고 화면에 밝힌다.
  · 능력 이름은 NCS 직업기초능력 10개 영역 이름을 그대로 쓴다. 하위능력·수준 평가는 하지 않는다.

낱말은 부분 일치로 찾는다(어미가 붙어도 걸리도록 어간만 적는다). 굵은 단서(2점)·약한 단서(1점)로 나누고,
같은 낱말은 한 번만 센다. 수업일지의 '해결하지 못한/해결한 내용' 칸에 글이 있으면 문제해결능력에 2점을 더한다
(그 칸 자체가 문제를 해결한 과정을 적는 칸이다).
"""
from __future__ import annotations

import re
from typing import Dict, List

from . import ai

# (key, 이름, 한 줄 설명, 굵은 단서, 약한 단서)
COMPETENCIES = [
    ("communication", "의사소통능력", "글과 말로 생각을 전하고, 남의 말을 듣고 이해하는 능력",
     ["발표", "토론", "토의", "보고서", "프레젠테이션", "경청", "설명했", "설명해"],
     ["의견", "질문", "대화", "전달", "소통", "문서", "말했", "영어", "회화", "들었"]),
    ("math", "수리능력", "계산하고, 수치·도표를 읽고 쓰는 능력",
     ["계산", "측정", "수치", "통계", "그래프", "방정식", "오차", "치수"],
     ["평균", "비율", "퍼센트", "단위", "공식", "함수", "확률", "견적", "숫자"]),
    ("problem", "문제해결능력", "문제의 원인을 찾고 해결 방법을 세워 실행하는 능력",
     ["해결", "원인", "오류", "에러", "고장", "불량", "디버깅", "막혔"],
     ["문제", "개선", "시행착오", "다시 시도", "분석", "방법을 찾", "고쳤", "수정했"]),
    ("self_dev", "자기개발능력", "스스로 목표를 세우고 부족한 점을 채워 성장하는 능력",
     ["자격증", "목표", "복습", "예습", "스스로", "부족한 점", "보완"],
     ["계획", "혼자", "공부", "연습", "성장", "다짐", "노력", "꾸준히", "진로", "더 잘하"]),
    ("resource", "자원관리능력", "시간·돈·재료·사람을 아껴 효율적으로 쓰는 능력",
     ["시간 관리", "시간관리", "일정", "마감", "예산", "우선순위"],
     ["비용", "재료", "준비물", "정리정돈", "효율", "계획표", "시간 안에", "아껴"]),
    ("interpersonal", "대인관계능력", "다른 사람과 협력하고 갈등을 풀며 함께 일하는 능력",
     ["협력", "협동", "협업", "모둠", "팀", "조원", "갈등", "리더"],
     ["친구", "함께", "같이", "도와", "배려", "이끌", "양보", "역할", "고객"]),
    ("info", "정보능력", "필요한 정보를 찾고 컴퓨터로 정리·활용하는 능력",
     ["검색", "코딩", "프로그래밍", "파이썬", "엑셀", "파워포인트", "데이터베이스", "자료를 찾"],
     ["컴퓨터", "인터넷", "데이터", "소프트웨어", "프로그램", "정보", "앱", "자료"]),
    ("tech", "기술능력", "도구·장비·기술을 이해하고 직접 다루는 능력",
     ["실습", "장비", "공구", "납땜", "회로", "용접", "가공", "선반", "밀링", "조립", "멀티미터", "CAD", "도면", "3D프린터"],
     ["기계", "설치", "센서", "기술", "매뉴얼", "부품", "작동", "제작"]),
    ("org", "조직이해능력", "회사·조직이 돌아가는 방식과 내 역할을 이해하는 능력",
     ["현장실습", "직무", "회사", "기업", "취업", "면접", "인턴"],
     ["조직", "부서", "업무", "절차", "산업", "직장", "선배"]),
    ("ethics", "직업윤리", "책임감·성실함·약속과 규칙을 지키는 태도",
     ["책임", "성실", "안전수칙", "약속", "정직", "봉사"],
     ["규칙", "지각", "안전", "예절", "인사", "청소", "지켰", "지키", "질서", "끝까지"]),
]
LABEL = {k: n for k, n, *_ in COMPETENCIES}
THRESHOLD = 2
MAX_TAGS = 3
_SENT = re.compile(r"(?<=[.!?。])\s+|\n+")
PROBLEM_FIELDS = ("problem", "result", "solved_problem", "solved_process")


def competencies() -> List[dict]:
    return [{"key": k, "label": n, "hashtag": "#" + n, "desc": d} for k, n, d, *_ in COMPETENCIES]


def _texts(kind: str, title: str, content: Dict) -> List[str]:
    """제목 + 실제 칸(예전 양식 포함)의 글. 날씨 같은 값은 뺀다."""
    out = [title or ""]
    for key, _label in ai.field_labels(kind):
        v = content.get(key)
        if isinstance(v, str) and v.strip():
            out.append(v)
    return out


def tag(kind: str, title: str, content: Dict) -> List[dict]:
    """일지 하나 → [{key, label, hashtag, score, evidence}] (점수 높은 순, 최대 3개). 근거가 없으면 빈 목록."""
    content = content if isinstance(content, dict) else {}
    texts = [t for t in _texts(kind, title, content) if t.strip()]
    if not texts:
        return []
    sentences = [s.strip() for t in texts for s in _SENT.split(t) if s and s.strip()]
    whole = " ".join(texts).lower()
    compact = whole.replace(" ", "")
    out = []
    for key, name, _d, strong, weak in COMPETENCIES:
        score, best = 0, ("", 0)
        for words, w in ((strong, 2), (weak, 1)):
            for kw in words:
                k = kw.lower()
                if k in whole or k.replace(" ", "") in compact:
                    score += w
                    if w > best[1] or not best[0]:
                        best = (kw, w)
        if key == "problem" and kind == "lesson" and any(
                isinstance(content.get(f), str) and len(content[f].strip()) >= 10 for f in PROBLEM_FIELDS):
            score += 2
            if not best[0]:
                best = ("__field__", 2)
        if score < THRESHOLD:
            continue
        if best[0] == "__field__":
            ev = next((content[f].strip() for f in PROBLEM_FIELDS
                       if isinstance(content.get(f), str) and len(content[f].strip()) >= 10), "")
        else:
            kw = best[0].lower()
            ev = next((s for s in sentences if kw in s.lower() or kw.replace(" ", "") in s.lower().replace(" ", "")), "")
        out.append({"key": key, "label": name, "hashtag": "#" + name, "score": score,
                    "evidence": (ev[:80] + ("…" if len(ev) > 80 else "")) if ev else ""})
    out.sort(key=lambda x: (-x["score"], [k for k, *_ in COMPETENCIES].index(x["key"])))
    return out[:MAX_TAGS]


def short(tags: List[dict]) -> List[dict]:
    """목록용(근거 없이)."""
    return [{"key": t["key"], "label": t["label"], "hashtag": t["hashtag"]} for t in tags]
