"""기록 → 자기소개서 항목 카테고리(기록해와 같은 11문항, 2026-12-06).

업무일지(work)·자기개발일지(selfdev)에 학생이 직접 고른 자소서 항목 키를 JSON 배열 글로 저장한다.
회의록(meeting)에는 저장하지 않는다(항상 []).

문구·순서는 기록해 hs-portal/diary-backend/app/ai.py 의 RESUME_TEMPLATES(긴 문구 → label),
RESUME_CATEGORY_SHORT(짧은 이름 → short), RESUME_CATEGORY_KEYS(지원동기·입사 후 목표 제외) 를 그대로 복사했다.
서로 다른 서버·DB 라 기록해 코드를 import 하지 않는다.
※ 기록해 쪽 문구·순서가 바뀌면 여기도 함께 고쳐야 한다(tests/test_resume_categories.py 가 어긋남을 잡는다).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

# (key, label=자소서 항목 문구, short=좁은 곳에 쓰는 짧은 이름) — 기록해 순서 그대로
CATEGORIES = [
    ("strength", "자신의 강점을 강화시키고 약점을 관리했던 경험", "강점·약점 관리"),
    ("problem_solving", "직무와 관련된 역량을 키우던 중 자신이 맡았던 역할과 문제 발생 시 해결했던 경험",
     "직무역량·문제 해결"),
    ("teamwork", "팀 활동에서 본인의 역할을 책임감 있게 수행했던 경험", "팀 역할·책임"),
    ("conflict", "팀/개인적으로 사람과의 관계에서 힘들었던 갈등 상황과 극복 경험", "갈등 극복"),
    ("rule", "팀/조직의 중요한 규정이나 지침, 원칙을 지키기 위해 노력한 경험", "규정·원칙 지키기"),
    ("sacrifice", "팀/조직의 이익을 위해 자신이 희생했던 경험", "조직 위한 희생"),
    ("challenge", "팀/개인적으로 도전과 목표를 성취했던 경험", "도전·목표 성취"),
    ("failure", "계획대로 되지 않았거나 실패했던 경험과, 그 과정에서 배웠던 경험", "실패와 배움"),
    ("weakness", "자신의 부족한 점과 이를 보완하기 위해 현재 하고 있는 노력", "부족한 점 보완"),
    ("learning", "새로운 지식이나 기술을 배우기 위해 스스로 노력했던 경험", "스스로 배움"),
    ("job_motive", "해당 직무(분야)를 선택하게 된 계기와 그 직무를 위해 준비해 온 것", "직무 선택 계기"),
]
KEYS = [k for k, *_ in CATEGORIES]
LABEL = {k: lb for k, lb, _ in CATEGORIES}
SHORT = {k: s for k, _, s in CATEGORIES}

# 카테고리를 저장하는 기록 종류. 그 밖(회의록)은 항상 빈 목록.
KINDS = ("work", "selfdev")


def meta() -> List[dict]:
    return [{"key": k, "label": lb, "short": s} for k, lb, s in CATEGORIES]


def clean(keys) -> List[str]:
    """학생이 고른 값 정리: 목록이 아니면 [], 글자 값 중 아는 키만, 겹치지 않게, 정해진 순서대로."""
    if not isinstance(keys, list):
        return []
    got = {k for k in keys if isinstance(k, str)}
    return [k for k in KEYS if k in got]


def for_kind(kind: str, keys) -> List[str]:
    """종류에 맞춰 정리. 업무일지·자기개발일지만 저장하고 나머지는 []."""
    return clean(keys) if kind in KINDS else []


def load(raw) -> List[str]:
    """DB 값 읽기. NULL·빈 값·깨진 JSON·목록이 아닌 값은 [], 모르는 키는 버린다."""
    if not raw:
        return []
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return clean(v)


def dump(kind: str, keys) -> str:
    return json.dumps(for_kind(kind, keys))


# ── 이직용 자기소개서 13문항(2026-12-06, 초안·가정) ────────────
# 문항은 data/cover_letter/questions.json 에 두고, 각 문항을 위 11개 항목 키 중 하나에 잇는다.
# 모르는 키를 단 문항은 버린다(항목 순서·문구는 기록해와 같게 유지).
QUESTIONS_FILE = Path(__file__).resolve().parent.parent / "data" / "cover_letter" / "questions.json"


def cover_letter_questions() -> dict:
    """{status:'초안', note, questions:[{no, category, text}]}. 파일이 없거나 깨지면 빈 목록."""
    try:
        raw = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "초안", "note": "", "questions": []}
    qs = [{"no": int(q["no"]), "category": q["category"], "text": str(q["text"])}
          for q in raw.get("questions", []) if isinstance(q, dict) and q.get("category") in LABEL and q.get("text")]
    return {"status": str(raw.get("status") or "초안"), "note": str(raw.get("note") or ""), "questions": qs}
