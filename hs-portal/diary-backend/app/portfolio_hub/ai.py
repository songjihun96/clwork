"""모듈 6 — AI 포트폴리오 작성 보조.

새 AI 서비스를 만들지 않는다. 기존 계층을 그대로 쓴다.
  llm.generate_json   : Anthropic 호출(서킷브레이커·동시성 게이트·키 풀)
  privacy.build(user) : 보내기 전 이름·학교·이메일 가리기, 받은 뒤 되돌리기
  ai_prompts.COMMON_RULES : "없는 사실을 만들지 마라" 공통 규칙

여기 함수는 결과만 만든다. 원문에 반영하는 것은 학생이 미리보기에서 승인한
뒤 api_ai.apply 가 한다(원문 보존·이력 스냅샷).

**지어내기 막기(후처리)** — AI 결과에 원문에 없던 숫자가 생기면 `warnings` 로
표시해 학생이 확인하게 한다. 사진 설명은 역할·결과를 단정하는 말을 걸러 낸다.
"""

from __future__ import annotations

import base64
import re
from typing import Dict, List

from .. import ai_prompts, llm, privacy
from . import service as S

TEXT_ACTIONS = {
    "polish": "문장을 자연스럽고 전문적으로 다듬으십시오. 뜻과 사실은 바꾸지 마십시오.",
    "spell": "맞춤법과 띄어쓰기만 고치십시오. 문장 구조와 표현은 바꾸지 마십시오.",
    "concise": "같은 뜻을 유지하며 더 짧고 간결하게 줄이십시오.",
    "expand": "원문에 이미 있는 내용을 더 구체적이고 읽기 쉽게 풀어 쓰십시오. 원문에 없는 행동·결과·수치는 절대 더하지 마십시오. 더 쓸 재료가 없으면 원문을 거의 그대로 두십시오.",
    "readability": "문단을 나누고 문장 순서를 정리해 읽기 쉽게 만드십시오. 내용은 더하거나 빼지 마십시오.",
    "summary": "핵심 내용만 2~3문장으로 요약하십시오.",
}
TEXT_ACTION_LABEL = {"polish": "문장 다듬기", "spell": "맞춤법 검사", "concise": "간결하게",
                     "expand": "자세히 풀어 쓰기", "readability": "읽기 쉽게", "summary": "핵심 요약"}

PF_RULES = ai_prompts.COMMON_RULES + """
- 이 글은 학생 본인의 포트폴리오입니다. 학교생활기록부(세부능력 및 특기사항, 행동특성 및
  종합의견) 문체나 교사 시점 문장으로 바꾸지 마십시오. 학생 본인의 1인칭 기록으로 두십시오.
- 수상, 자격증, 점수, 순위, 인원 수 등은 원문에 있을 때만 쓰십시오.
"""

TEXT_PROMPT = """당신은 학생이 직접 쓴 포트폴리오 글을 다듬는 보조 시스템입니다.

[할 일]
{{action_desc}}
""" + PF_RULES + """
[학생 원문]
{{text}}

[출력 형식] 아래 JSON만 출력하십시오.
{
  "result": "다듬은 글",
  "notes": ["무엇을 바꿨는지 짧게(최대 3개)"]
}
"""

GUIDE_PROMPT = """당신은 학생이 실제로 한 활동을 포트폴리오로 정리하도록 돕는 코치입니다.
학생이 쓴 내용을 보고, 포트폴리오 구조(무엇을/왜/역할/과정/배운 점/결과)를 추천하고,
비어 있거나 불분명한 부분은 학생에게 물어볼 질문으로 만드십시오.
학생 대신 내용을 지어내지 마십시오. 질문은 학생이 실제 경험을 떠올리게 돕는 것이어야 합니다.
""" + PF_RULES + """
[학생이 쓴 내용]
{{content}}

[비어 있는 항목]
{{missing}}

[출력 형식] 아래 JSON만 출력하십시오.
{
  "structure": [{"section": "무엇을 했는가", "guide": "이 활동에서는 ~을 중심으로 쓰면 좋습니다", "status": "충분|부족|없음"}],
  "questions": ["학생에게 물어볼 질문(최대 6개)"],
  "outline": "학생이 쓴 내용만으로 만든 문단 순서 제안(새 사실 없이)"
}
"""

PHOTO_PROMPT = """당신은 포트폴리오 사진의 설명 초안을 쓰는 보조 시스템입니다.
사진에 실제로 보이는 사물·장면·작업 모습만 쓰십시오.
사진만 보고 학생이 무엇을 했는지, 어떤 역할이었는지, 결과가 어땠는지 단정하지 마십시오.
사람의 얼굴·이름·신원은 추측하지 마십시오.
""" + PF_RULES + """
[이 사진이 붙은 활동 제목] {{title}}
[활동 소개] {{summary}}

[출력 형식] 아래 JSON만 출력하십시오.
{
  "caption": "사진 설명 초안(1~2문장)",
  "alt_text": "화면 낭독기용 짧은 대체 텍스트",
  "observed": ["사진에서 보이는 것(최대 5개)"],
  "link_suggestion": "이 사진을 활동 설명의 어느 부분과 연결하면 좋을지(단정하지 말고 제안)"
}
"""

ORGANIZE_PROMPT = """당신은 학생의 여러 포트폴리오 활동을 정리하는 보조 시스템입니다.
아래 활동만 근거로 정리하십시오. 새로운 활동·성과를 만들지 마십시오.
카테고리는 다음 중에서만 고르십시오: {{categories}}
""" + PF_RULES + """
[활동 목록]
{{activities}}

[출력 형식] 아래 JSON만 출력하십시오.
{
  "summaries": [{"id": 1, "summary": "활동 한두 문장 요약"}],
  "category_suggestions": [{"id": 1, "category": "카테고리 키", "reason": "짧은 이유"}],
  "duplicates": [{"ids": [1, 2], "reason": "겹치는 이유"}],
  "skills": ["활동에서 드러나는 역량(최대 10개)"],
  "featured": [{"id": 1, "reason": "대표 활동으로 추천하는 이유"}],
  "intro_draft": "학생 본인 시점의 소개 문장 초안(3~4문장, 활동 내용만 근거)"
}
"""

REVIEW_PROMPT = """당신은 공개 전 포트폴리오를 점검하는 검토자입니다.
설명이 부족한 부분, 과정이 불분명한 부분, 결과가 빠진 부분, 중복되는 내용, 오탈자를 찾으십시오.
고친 글을 대신 써 주지 말고, 무엇을 보완하면 좋을지만 알려 주십시오.
""" + PF_RULES + """
[포트폴리오]
{{content}}

[출력 형식] 아래 JSON만 출력하십시오.
{
  "issues": [{"field": "description|process|role|outcome|achievements|summary|title", "type": "부족|불분명|결과 없음|중복|오탈자", "message": "무엇을 보완하면 좋을지"}],
  "typos": [{"wrong": "틀린 말", "right": "고친 말"}],
  "overall": "전체 의견 한두 문장"
}
"""

FIELD_LABEL = {"title": "제목", "summary": "활동 소개", "description": "상세 설명",
               "process": "활동 과정", "role": "담당 역할", "outcome": "활동 결과",
               "achievements": "성과", "skills": "사용 기술 및 역량"}

_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def new_numbers(src: str, out: str) -> List[str]:
    have = set(_NUM.findall(src or ""))
    return sorted({n for n in _NUM.findall(out or "") if n not in have})[:10]


ROLE_CLAIMS = re.compile(r"(팀장|리더|주도|담당했|맡았|성공적으로|우승|수상|1등|완성했)")


# ── 규칙 기반 점검(AI 없이도 항상 동작) ─────────────────────────

PRIVACY_PATTERNS = [
    ("주민등록번호", re.compile(r"\d{6}\s*[-–]\s*[1-4]\d{6}")),
    ("전화번호", re.compile(r"(?<!\d)01[016-9][-–.\s]?\d{3,4}[-–.\s]?\d{4}(?!\d)")),
    ("일반 전화번호", re.compile(r"(?<!\d)0[2-6]\d?[-–.\s]\d{3,4}[-–.\s]\d{4}(?!\d)")),
    ("이메일", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("상세 주소", re.compile(r"[가-힣]+(?:로|길)\s?\d+(?:번길)?\s?\d*(?:-\d+)?|\d+동\s?\d+호")),
    ("계좌번호", re.compile(r"(?<!\d)\d{3,6}-\d{2,6}-\d{2,7}(?!\d)")),
    ("학번·수험번호", re.compile(r"(학번|수험번호)\s*[:：]?\s*\d{4,}")),
]


def local_review(activity: dict, media: list) -> Dict:
    """AI 를 부르지 않고 바로 할 수 있는 점검. 공개 전 개인정보 위험을 먼저 본다."""
    issues = []
    for key in ("summary", "description", "process", "role", "outcome", "achievements"):
        if not (activity.get(key) or "").strip():
            issues.append({"field": key, "type": "비어 있음",
                           "message": f"{FIELD_LABEL[key]}이(가) 비어 있습니다."})
    if (activity.get("description") or "") and len(activity["description"]) < 60:
        issues.append({"field": "description", "type": "부족",
                       "message": "상세 설명이 짧습니다. 무엇을, 왜, 어떻게 했는지 더 적어 보세요."})
    if not activity.get("start_date"):
        issues.append({"field": "start_date", "type": "비어 있음", "message": "활동 기간이 없습니다."})
    images = [m for m in media if m.get("kind") == "image"]
    no_caption = [m["id"] for m in images if not (m.get("caption") or "").strip()]
    if no_caption:
        issues.append({"field": "images", "type": "사진 설명 없음",
                       "message": f"설명이 없는 사진이 {len(no_caption)}장 있습니다.", "media_ids": no_caption})
    no_alt = [m["id"] for m in images if not (m.get("alt_text") or "").strip()]
    if no_alt:
        issues.append({"field": "images", "type": "대체 텍스트 없음",
                       "message": f"대체 텍스트가 없는 사진이 {len(no_alt)}장 있습니다(접근성).",
                       "media_ids": no_alt})
    # 같은 문장이 여러 칸에 반복
    seen = {}
    for key in ("summary", "description", "process", "outcome", "achievements"):
        for sent in re.split(r"[.!?\n]", activity.get(key) or ""):
            s = sent.strip()
            if len(s) >= 15:
                if s in seen and seen[s] != key:
                    issues.append({"field": key, "type": "중복",
                                   "message": f"'{s[:20]}…' 문장이 {FIELD_LABEL[seen[s]]}과 겹칩니다."})
                seen.setdefault(s, key)
    privacy_risks = []
    texts = {k: activity.get(k) or "" for k in FIELD_LABEL if k != "skills"}
    for m in media:
        texts[f"media:{m['id']}"] = (m.get("caption") or "") + " " + (m.get("alt_text") or "")
    for field, text in texts.items():
        for label, pat in PRIVACY_PATTERNS:
            if pat.search(text):
                privacy_risks.append({"field": field, "type": label,
                                      "message": f"{FIELD_LABEL.get(field, '사진 설명')}에 {label}로 보이는 내용이 있습니다. 공개 전에 확인하세요."})
    return {"issues": issues, "privacy_risks": privacy_risks}


def missing_fields(activity: dict) -> List[str]:
    return [FIELD_LABEL[k] for k in ("summary", "description", "process", "role", "outcome", "achievements")
            if not (activity.get(k) or "").strip()]


def _content_of(a: dict) -> str:
    parts = [f"제목: {a.get('title','')}"]
    for k in ("summary", "description", "role", "process", "outcome", "achievements"):
        if (a.get(k) or "").strip():
            parts.append(f"{FIELD_LABEL[k]}: {a[k]}")
    if a.get("skills"):
        parts.append("사용 기술 및 역량: " + ", ".join(a["skills"]))
    return "\n".join(parts)


# ── AI 호출 ────────────────────────────────────────────────

def text_action(text: str, action: str, user) -> dict:
    if action not in TEXT_ACTIONS:
        return {"ok": False, "error": "지원하지 않는 기능입니다."}
    if not (text or "").strip():
        return {"ok": False, "error": "다듬을 글이 없습니다."}
    mask = privacy.build(user)
    prompt = ai_prompts.fill(TEXT_PROMPT, action_desc=TEXT_ACTIONS[action], text=mask.mask(text))
    res = llm.generate_json(prompt, temperature=0.2, op=f"pf_text_{action}", max_tokens=3000)
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}
    result = mask.unmask(str((res.data or {}).get("result") or "")).strip()
    if not result:
        return {"ok": False, "error": "결과를 만들지 못했습니다."}
    notes = [mask.unmask(str(n))[:120] for n in ((res.data or {}).get("notes") or [])][:3]
    warnings = []
    nums = new_numbers(text, result)
    if nums:
        warnings.append(f"원문에 없던 숫자가 들어갔습니다({', '.join(nums)}). 사실인지 꼭 확인하세요.")
    return {"ok": True, "result": result, "notes": notes, "warnings": warnings,
            "action_label": TEXT_ACTION_LABEL[action]}


def guide(activity: dict, user) -> dict:
    mask = privacy.build(user)
    missing = missing_fields(activity)
    prompt = ai_prompts.fill(GUIDE_PROMPT, content=mask.mask(_content_of(activity)),
                             missing=", ".join(missing) or "없음")
    res = llm.generate_json(prompt, temperature=0.3, op="pf_guide", max_tokens=2000)
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}
    d = res.data or {}
    structure = []
    for s in (d.get("structure") or [])[:8]:
        if isinstance(s, dict):
            structure.append({"section": mask.unmask(str(s.get("section") or ""))[:40],
                              "guide": mask.unmask(str(s.get("guide") or ""))[:300],
                              "status": str(s.get("status") or "")[:6]})
    questions = [mask.unmask(str(q))[:200] for q in (d.get("questions") or [])][:6]
    # 비어 있는 항목은 AI 가 빼먹어도 질문을 꼭 하나씩 단다.
    base_q = {"활동 소개": "이 활동을 한 문장으로 소개한다면?",
              "상세 설명": "무엇을 했고, 왜 시작하게 되었나요?",
              "활동 과정": "어떤 순서로 진행했고, 어려웠던 점은 무엇이었나요?",
              "담당 역할": "내가 직접 맡은 일은 무엇이었나요?",
              "활동 결과": "활동이 끝났을 때 무엇이 만들어지거나 달라졌나요?",
              "성과": "이 활동으로 배운 점이나 얻은 성과는 무엇인가요?"}
    for m in missing:
        if base_q.get(m) and base_q[m] not in questions:
            questions.append(base_q[m])
    return {"ok": True, "structure": structure, "questions": questions[:10],
            "outline": mask.unmask(str(d.get("outline") or ""))[:1500], "missing": missing}


def photo(image_bytes: bytes, activity: dict, user) -> dict:
    mask = privacy.build(user)
    prompt = ai_prompts.fill(PHOTO_PROMPT, title=mask.mask(activity.get("title") or ""),
                             summary=mask.mask(activity.get("summary") or ""))
    b64 = base64.b64encode(image_bytes).decode("ascii")
    res = llm.generate_json(prompt, temperature=0.3, op="pf_photo", image_b64=b64, max_tokens=800)
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}
    d = res.data or {}
    caption = mask.unmask(str(d.get("caption") or "")).strip()[:300]
    if not caption:
        return {"ok": False, "error": "사진 설명을 만들지 못했습니다."}
    warnings = []
    if ROLE_CLAIMS.search(caption):
        warnings.append("사진만으로는 역할·결과를 알 수 없습니다. 설명에 단정하는 표현이 있는지 확인하세요.")
    return {"ok": True, "caption": caption,
            "alt_text": mask.unmask(str(d.get("alt_text") or "")).strip()[:200],
            "observed": [mask.unmask(str(x))[:60] for x in (d.get("observed") or [])][:5],
            "link_suggestion": mask.unmask(str(d.get("link_suggestion") or ""))[:300],
            "warnings": warnings}


def organize(activities: List[dict], user, category_keys: List[str]) -> dict:
    if not activities:
        return {"ok": False, "error": "정리할 활동이 없습니다."}
    mask = privacy.build(user)
    body = "\n\n".join(f"[id={a['id']}] ({a.get('category')}, {a.get('start_date') or '날짜 없음'})\n"
                       + _content_of(a)[:1500] for a in activities)
    prompt = ai_prompts.fill(ORGANIZE_PROMPT, categories=", ".join(category_keys),
                             activities=mask.mask(body))
    res = llm.generate_json(prompt, temperature=0.3, op="pf_organize", max_tokens=4000)
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}
    d = res.data or {}
    valid = {a["id"] for a in activities}

    def vid(x):
        try:
            i = int(x)
        except (TypeError, ValueError):
            return None
        return i if i in valid else None

    summaries = [{"id": vid(s.get("id")), "summary": mask.unmask(str(s.get("summary") or ""))[:300]}
                 for s in (d.get("summaries") or []) if isinstance(s, dict) and vid(s.get("id"))]
    cats = [{"id": vid(s.get("id")), "category": s.get("category"),
             "reason": mask.unmask(str(s.get("reason") or ""))[:150]}
            for s in (d.get("category_suggestions") or [])
            if isinstance(s, dict) and vid(s.get("id")) and s.get("category") in category_keys]
    dups = []
    for s in d.get("duplicates") or []:
        if isinstance(s, dict):
            ids = [vid(i) for i in (s.get("ids") or [])]
            ids = [i for i in ids if i]
            if len(ids) >= 2:
                dups.append({"ids": ids, "reason": mask.unmask(str(s.get("reason") or ""))[:150]})
    featured = [{"id": vid(s.get("id")), "reason": mask.unmask(str(s.get("reason") or ""))[:150]}
                for s in (d.get("featured") or []) if isinstance(s, dict) and vid(s.get("id"))][:5]
    chrono = [a["id"] for a in sorted(activities, key=lambda a: str(a.get("start_date") or "9999"))]
    src_all = " ".join(_content_of(a) for a in activities)
    intro = mask.unmask(str(d.get("intro_draft") or ""))[:1000]
    warnings = []
    nums = new_numbers(src_all, intro + " ".join(s["summary"] for s in summaries))
    if nums:
        warnings.append(f"원문에 없던 숫자가 있습니다({', '.join(nums)}). 사실인지 확인하세요.")
    return {"ok": True, "summaries": summaries, "category_suggestions": cats, "duplicates": dups,
            "skills": S.clean_list([mask.unmask(str(x)) for x in (d.get("skills") or [])], 10, 30),
            "featured": featured, "chronological": chrono, "intro_draft": intro,
            "warnings": warnings}


def review(activity: dict, media: list, user) -> dict:
    local = local_review(activity, media)
    mask = privacy.build(user)
    prompt = ai_prompts.fill(REVIEW_PROMPT, content=mask.mask(_content_of(activity)))
    res = llm.generate_json(prompt, temperature=0.1, op="pf_review", max_tokens=2000)
    if not res.ok:
        # AI 가 실패해도 규칙 점검 결과는 돌려준다.
        return {"ok": True, **local, "ai_issues": [], "typos": [], "overall": "",
                "ai_error": res.error}
    d = res.data or {}
    ai_issues = [{"field": str(i.get("field") or "")[:20], "type": str(i.get("type") or "")[:10],
                  "message": mask.unmask(str(i.get("message") or ""))[:300]}
                 for i in (d.get("issues") or []) if isinstance(i, dict)][:15]
    typos = [{"wrong": mask.unmask(str(t.get("wrong") or ""))[:40],
              "right": mask.unmask(str(t.get("right") or ""))[:40]}
             for t in (d.get("typos") or []) if isinstance(t, dict)][:20]
    return {"ok": True, **local, "ai_issues": ai_issues, "typos": typos,
            "overall": mask.unmask(str(d.get("overall") or ""))[:400]}
