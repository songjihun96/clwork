"""AI 로 일지를 분석하고 자소서를 돕는 자리.

`llm.py` 는 "부르는 법" 만 안다. 여기서 "무엇을 시킬지" 를 정한다.
개인정보 가리기 → 지시문 채우기 → 부르기 → 되돌리기 → 검사하기가
한 흐름으로 이어진다.

**기존 것을 버리지 않는다**

`ai.py` 의 키워드 매칭은 그대로 쓴다. 일지가 수백 건이 되어도 전부
AI 에게 보내면 돈과 시간이 감당되지 않는다. 키워드로 후보를 몇 개로
줄인 뒤, 그것만 AI 에게 물어본다.

    전체 일지 → (키워드) 후보 몇 개 → (AI) 정밀 판단

**AI 가 지어낸 것은 걸러낸다**

만든 쪽과 확인하는 쪽을 나눈다. 초안을 만든 뒤 다시 한 번
"경험에 없는 내용이 있는가" 를 물어본다. 문제가 있으면 학생에게
그대로 알린다. 우리가 임의로 고쳐 주지 않는다. 자기 글이기 때문이다.
"""

import hashlib
import json
import re
from typing import Dict, List, Optional

from . import ai, ai_prompts, llm, privacy

# 한 번에 AI 에게 보낼 후보 일지 수. 늘리면 정확해지지만 돈이 더 든다.
MAX_CANDIDATES = 5

# 자소서 한 항목의 기본 글자 수
DEFAULT_LIMIT = 1000


def content_hash(text: str) -> str:
    """글의 지문. 글이 바뀌었는지 가리는 데 쓴다."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def journal_text(entry, content: Dict[str, str]) -> str:
    """일지의 여러 칸을 하나의 글로 잇는다.

    칸 이름을 함께 적어야 AI 가 무엇에 대한 답인지 알 수 있다.
    """
    labels = dict(ai.field_labels(entry.kind))
    parts = []
    for key, label in ai.field_labels(entry.kind):
        body = (content.get(key) or "").strip()
        if body:
            parts.append(f"[{label}]\n{body}")
    return "\n\n".join(parts)


# ── 일지 분석 ──────────────────────────────────────────────


def analyze_journal(entry, content: Dict[str, str], user) -> dict:
    """일지 하나를 분석한다.

    반환에는 늘 `ok` 가 있다. 실패해도 예외를 던지지 않으므로
    부르는 쪽은 결과만 보고 판단하면 된다.
    """
    text = journal_text(entry, content)

    # 칸 이름([기억에 남는 일] 같은 것)을 뺀 실제 내용으로 길이를 잰다.
    # 이름까지 세면 "했다" 한 마디도 길이를 넘겨 AI 를 부르게 된다.
    body_len = sum(len((v or "").strip()) for v in content.values())
    if body_len < 20:
        return {"ok": False,
                "error": "글이 너무 짧아 분석할 내용이 없습니다. 조금 더 적어주세요.",
                "error_type": "too_short"}

    # 1) 개인정보를 가린다. 방침에 적은 약속이다.
    mask = privacy.build(user)
    safe_text = mask.mask(text)

    # 2) 보내기 직전에 한 번 더 본다. 남은 것이 있으면 보내지 않는다.
    leaks = privacy.find_leaks(safe_text)
    if leaks:
        print(f"[AI] 개인정보가 남아 보내지 않음: {', '.join(leaks)}", flush=True)
        return {"ok": False,
                "error": ("글에 연락처나 주민등록번호로 보이는 내용이 있어 "
                          "분석하지 않았습니다. 지우고 다시 시도해주세요."),
                "error_type": "leak"}

    # 3) AI 에게 물어본다.
    prompt = ai_prompts.fill(ai_prompts.JOURNAL_ANALYSIS_PROMPT, content=safe_text)
    res = llm.generate_json(prompt, temperature=0.1, op="analyze")
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}

    data = res.data or {}

    # 4) 자리표를 원래 말로 되돌린다.
    cleaned = mask.unmask(str(data.get("cleaned_content") or ""))
    experience = {
        k: mask.unmask(str((data.get("experience") or {}).get(k) or ""))
        for k in ("situation", "problem", "goal", "action",
                  "result", "emotion", "lesson")
    }

    skills = []
    for s in (data.get("skills") or []):
        if not isinstance(s, dict):
            continue
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        try:
            conf = float(s.get("confidence") or 0)
        except (TypeError, ValueError):
            conf = 0.0
        # 근거가 약한 역량은 버린다. 억지로 붙이면 면접에서 학생이 곤란해진다.
        if conf < 0.4:
            continue
        skills.append({
            "name": name,
            "evidence": mask.unmask(str(s.get("evidence") or "")),
            "confidence": round(min(max(conf, 0.0), 1.0), 2),
        })

    inappropriate = []
    for it in (data.get("inappropriate") or []):
        if not isinstance(it, dict):
            continue
        inappropriate.append({
            "text": mask.unmask(str(it.get("text") or "")),
            "category": str(it.get("category") or "INAPPROPRIATE_LANGUAGE"),
            "severity": int(it.get("severity") or 1),
            "replacement": mask.unmask(str(it.get("replacement") or "")),
            "reason": str(it.get("reason") or ""),
        })

    return {
        "ok": True,
        "cleaned_content": cleaned,
        "original_content": text,      # 학생이 언제든 견줘 볼 수 있게
        "inappropriate": inappropriate,
        "experience": experience,
        "skills": skills,
        "keywords": [str(k) for k in (data.get("keywords") or [])][:10],
        "model": llm.MODEL,
        "duration_ms": res.duration_ms,
    }


# ── 문항과 경험의 어울림 ───────────────────────────────────


def match_experience(question: str, experience: dict, user) -> dict:
    """이 경험이 그 문항에 맞는지 AI 에게 물어본다."""
    mask = privacy.build(user)
    body = mask.mask(json.dumps(experience, ensure_ascii=False, indent=2))

    prompt = ai_prompts.fill(ai_prompts.EXPERIENCE_MATCH_PROMPT,
                             question=question, experience=body)
    res = llm.generate_json(prompt, temperature=0.1, op="match")
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}

    d = res.data or {}
    try:
        score = int(d.get("score") or 0)
    except (TypeError, ValueError):
        score = 0
    score = min(max(score, 0), 100)

    return {
        "ok": True,
        "score": score,
        "reason": mask.unmask(str(d.get("reason") or "")),
        "strengths": [mask.unmask(str(x)) for x in (d.get("strengths") or [])],
        "weaknesses": [mask.unmask(str(x)) for x in (d.get("weaknesses") or [])],
        # AI 가 말한 값보다 점수를 믿는다. 둘이 어긋나면 기준이 흔들린다.
        "recommended": score >= 75,
    }


# ── 자소서 초안 ────────────────────────────────────────────


def _shorten(text: str, limit: int) -> str:
    """글자 수를 넘으면 문장 단위로 줄인다.

    글자 수로 뚝 자르면 문장이 중간에서 끊긴다. 뒤 문장부터 덜어낸다.
    """
    if len(text) <= limit:
        return text
    sents = ai.split_sentences(text)
    out = ""
    for s in sents:
        if len(out) + len(s) + 1 > limit:
            break
        out = (out + " " + s).strip()
    # 첫 문장부터 한도를 넘으면 어쩔 수 없이 자른다.
    return out or text[:limit]


EMPTY_DRAFT_HEAD = "고른 기록만으로는 이 항목에 맞는 글을 쓰기 어려워 AI가 초안을 쓰지 않았습니다."
EMPTY_DRAFT_TAIL = "이 항목에 맞는 내용이 담긴 기록을 고르거나, 일지에 더 자세히 적은 뒤 다시 해 보세요."
EMPTY_DRAFT_PLAIN = "AI가 초안을 만들지 못했습니다. 다른 기록을 고르거나 잠시 뒤에 다시 해 보세요."
ERROR_MAX = 300   # ai_jobs.error 칸 길이


# 한글 조사가 바로 붙어 \b 가 안 먹으므로 뒤쪽 경계는 두지 않는다(예: "categories가").
_FIELD_WORDS = [
    (r"(?<![A-Za-z_])categories\s*", "자기소개서 항목 표시"),
    (r"(?<![A-Za-z_])student_answer", "질문에 답한 내용"),
    (r"(?<![A-Za-z_])facts_used", "사용한 근거"),
    (r"(?<![A-Za-z_])draft(?![A-Za-z_])", "초안"),
]


def student_text(text: str) -> str:
    """AI 가 학생에게 보이는 말(warnings·초안을 못 쓴 이유)에 섞어 쓴 내부 이름을 걷어 낸다(2026-11-19).

    예) "journal_id 147(컴활 실기 보충 학습)은 categories가 비어 있고 … 희망 직업군이 '(고르지 않음)'으로 …"
     →  "'컴활 실기 보충 학습' 기록은 자기소개서 항목 표시가 비어 있고 …" (직업군을 안 고른 이야기는 뺀다)
    """
    s = " ".join(str(text or "").split())
    jid = r"journal_id\s*[:=]?\s*\d+"
    # 괄호 안 번호: "경험(journal_id 80, 한국사 토론)" → "경험(한국사 토론)", "경험(journal_id: 7)에는" → "경험에는"
    s = re.sub(r"([(（])\s*" + jid + r"\s*[,·]\s*", r"\1", s)
    s = re.sub(r"(?<=[^\s(（])[(（]\s*" + jid + r"\s*[)）]", "", s)   # 낱말에 붙은 괄호만 지운다
    s = re.sub(r"[(（]\s*" + jid + r"\s*[)）]", "journal_id 0", s)      # 홀로 선 괄호는 아래에서 '이 기록'으로
    # 번호 뒤 괄호 제목: "journal_id 147(컴활 실기)" → "'컴활 실기' 기록"
    s = re.sub(jid + r"\s*[(（]([^)）]*)[)）]", r"'\1' 기록", s)
    # 남은 번호는 '이 기록'으로. 뒤에 '기록'·조사가 붙어 있으면 이어 쓴다.
    s = re.sub(jid + r"\s*(?:기록\s*)?[,·]?\s*(?=([은는이가을를의에도만])?)",
               lambda m: "이 기록" if m.group(1) else "이 기록 ", s)
    # 번호 뒤에 붙어 있던 조사를 '기록'에 맞춘다(예: "기록는" → "기록은").
    s = re.sub(r"기록(는|가|를)(?![가-힣])", lambda m: "기록" + {"는": "은", "가": "이", "를": "을"}[m.group(1)], s)
    for pat, rep in _FIELD_WORDS:
        s = re.sub(pat, rep, s)
    # 학생이 직업군을 안 고른 것은 잘못이 아니다 — 그 이야기를 하는 문장은 뺀다.
    sents = re.split(r"(?<=[.!?。])\s+", s)
    s = " ".join(x for x in sents if "고르지 않음" not in x and "고르지 않았" not in x)
    return re.sub(r"\s{2,}", " ", s.replace("()", "")).strip()


def empty_draft_message(reasons: List[str]) -> str:
    """초안이 비어 왔을 때 학생에게 보여 줄 말. AI 가 적은 첫 이유를 붙인다."""
    if not reasons:
        return EMPTY_DRAFT_PLAIN
    room = ERROR_MAX - len(EMPTY_DRAFT_HEAD) - len(EMPTY_DRAFT_TAIL) - len(" 이유: ") - 2
    # AI 가 기록 번호(journal_id 80)·데이터 이름을 같이 적기도 한다. 학생에겐 뜻 없는 말이다.
    why = student_text(reasons[0])
    if not why:
        return EMPTY_DRAFT_PLAIN
    if len(why) > room:
        why = why[:room - 1].rstrip() + "…"
    return f"{EMPTY_DRAFT_HEAD} 이유: {why} {EMPTY_DRAFT_TAIL}"


def generate_essay(question: str, experiences: List[dict], user,
                   limit: int = DEFAULT_LIMIT, job: str = "") -> dict:
    """경험을 근거로 자소서 초안을 만들고, 사실인지 확인한다.

    AI 호출은 초안 1회 + 확인 1회, 문제가 있으면 다시 쓰기 1회까지.
    그 이상은 하지 않는다. 부를 때마다 돈이 나가고, 두 번 고쳐서 안 되면
    세 번째도 안 될 가능성이 크다.
    """
    if not experiences:
        return {"ok": False, "error": "쓸 경험을 골라주세요.",
                "error_type": "no_experience"}

    mask = privacy.build(user)
    body = mask.mask(json.dumps(experiences, ensure_ascii=False, indent=2))

    prompt = ai_prompts.fill(ai_prompts.ESSAY_GENERATION_PROMPT,
                             question=question, experience=body, limit=limit,
                             job=(job or "").strip() or "(고르지 않음)")
    res = llm.generate_json(prompt, temperature=0.3, op="essay",
                            max_tokens=min(4000, limit * 3))
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}

    d = res.data or {}
    draft = mask.unmask(str(d.get("draft") or "")).strip()
    if not draft:
        # 고른 기록이 문항과 맞지 않으면 AI 가 일부러 초안을 비우고 이유를
        # warnings 에 적는다. 그 이유를 버리면 학생은 같은 기록으로 계속
        # 다시 누르게 된다(2026-11-19).
        reasons = [mask.unmask(str(w)).strip() for w in (d.get("warnings") or [])
                   if str(w or "").strip()]
        return {"ok": False, "error": empty_draft_message(reasons),
                "error_type": "empty_draft", "reasons": reasons}

    # 학생이 그대로 읽는 말이라 가린 이름을 되돌리고 내부 이름을 걷어 낸다(2026-11-19).
    warnings = [w for w in (student_text(mask.unmask(str(x))) for x in (d.get("warnings") or [])) if w]
    facts = [mask.unmask(str(f)) for f in (d.get("facts_used") or [])]

    # 사실인지 확인한다. 만든 쪽과 확인하는 쪽을 나눈다.
    check = verify_essay(draft, experiences, user)
    if check.get("ok") and not check.get("safe"):
        # 한 번만 다시 써 본다.
        issues = "\n".join(f"- {i['text']}: {i['reason']}"
                           for i in check.get("issues", []))
        retry_prompt = prompt + (
            "\n\n[앞서 만든 초안에서 아래 문제가 발견되었습니다]\n"
            + issues
            + "\n\n이 부분을 경험에 있는 사실만으로 다시 쓰십시오."
        )
        again = llm.generate_json(retry_prompt, temperature=0.2, op="essay_retry",
                                  max_tokens=min(4000, limit * 3))
        if again.ok and (again.data or {}).get("draft"):
            draft = mask.unmask(str(again.data["draft"])).strip()
            check = verify_essay(draft, experiences, user)

    # 일지 말투를 따라 '~했다.' 로 끝난 문장이 남으면 서류 말투로 맞춘다(2026-11-19).
    draft = ai.formalize_text(draft)

    # 글자 수는 AI 말을 믿지 않고 여기서 센다.
    if len(draft) > limit:
        draft = _shorten(draft, limit)

    return {
        "ok": True,
        "draft": draft,
        "character_count": len(draft),
        "character_limit": limit,
        "facts_used": facts,
        "warnings": warnings,
        "verified": check.get("ok", False),
        "safe": check.get("safe", None),
        "issues": check.get("issues", []),
        "model": llm.MODEL,
    }


# ── 지원동기 · 입사 후 목표 질문 ────────────────────────────

MOTIVE_TOPICS = {"apply_motive": "회사에 지원한 이유(지원동기)",
                 "future_goal": "입사 후 이루고 싶은 목표 (단기 1~3년 / 장기 5년 이후)"}
MOTIVE_GROUPS = {"apply_motive": ["지원동기"],
                 "future_goal": ["단기(1~3년)", "장기(5년 이후)"]}
MAX_QUESTIONS = 6


def generate_motive_questions(topic: str, records: List[dict], user, job: str = "") -> dict:
    """학생의 1~2학년 기록에서 출발하는 지원동기·입사 후 목표 질문을 만든다.

    records: [{record_id, entry_date, kind_label, title, content}]
    질문의 근거(basis)는 넘겨준 기록 번호만 남긴다 — AI 가 없는 기록을 가리키면 버린다.
    """
    if topic not in MOTIVE_TOPICS:
        return {"ok": False, "error": "지원동기나 입사 후 목표에서만 쓸 수 있습니다.",
                "error_type": "bad_topic"}

    mask = privacy.build(user)
    lines = []
    for r in records:
        body = (r.get("content") or "").strip()
        if not body:
            continue
        lines.append(f"[기록 {r['record_id']}] {r.get('entry_date', '')} · "
                     f"{r.get('kind_label', '')} · {r.get('title', '')}\n{body}")
    body = mask.mask("\n\n".join(lines)) if lines else "(기록 없음)"

    prompt = ai_prompts.fill(
        ai_prompts.MOTIVE_QUESTIONS_PROMPT,
        topic=MOTIVE_TOPICS[topic],
        instructions=ai_prompts.MOTIVE_INSTRUCTIONS[topic],
        job=(job or "").strip() or "(고르지 않음)",
        records=body)
    res = llm.generate_json(prompt, temperature=0.3, op="motive_questions", max_tokens=2000)
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}

    known = {int(r["record_id"]): r for r in records}
    groups = MOTIVE_GROUPS[topic]
    out = []
    for q in ((res.data or {}).get("questions") or []):
        if not isinstance(q, dict):
            continue
        text = mask.unmask(str(q.get("question") or "")).strip()
        if not text:
            continue
        group = str(q.get("group") or "").strip()
        if group not in groups:
            group = groups[0] if len(groups) == 1 else (
                groups[1] if ("장기" in group or "5년" in group) else groups[0])
        basis = []
        for b in (q.get("basis") or []):
            if not isinstance(b, dict):
                continue
            try:
                rid = int(b.get("record_id"))
            except (TypeError, ValueError):
                continue
            if rid not in known:
                continue          # 없는 기록을 근거로 댄 것은 버린다
            r = known[rid]
            basis.append({"record_id": rid,
                          "evidence": mask.unmask(str(b.get("evidence") or "")).strip(),
                          "entry_date": r.get("entry_date", ""),
                          "title": r.get("title", ""),
                          "kind_label": r.get("kind_label", "")})
        out.append({"id": len(out) + 1, "group": group, "question": text, "basis": basis})
        if len(out) >= MAX_QUESTIONS:
            break

    if not out:
        return {"ok": False, "error": "질문을 만들지 못했습니다. 다시 시도해주세요.",
                "error_type": "empty"}
    # 단기 → 장기 순으로 보여 준다.
    out.sort(key=lambda q: groups.index(q["group"]))
    for i, q in enumerate(out, 1):
        q["id"] = i
    return {"ok": True, "topic": topic, "questions": out,
            "record_count": len(lines), "model": llm.MODEL}


# ── 예상 면접 질문 ──────────────────────────────────────────
# 완성한 자소서로 면접 질문 30개를 만든다(2026-11, 사용자 결정):
# 자소서 확인 12 · 직무·전공 10 · 인성·태도 8. 항목을 모두 합쳐
# INTERVIEW_MIN_CHARS 자 이상이면 "완성"으로 본다 — 자소서에는 따로
# 완성 상태값이 없다.

INTERVIEW_CATEGORIES = {
    "cover_letter": ("자소서 확인", 12,
                     "자기소개서에 적은 경험·역할·배운 점을 사실대로 확인하고 더 깊이 묻는 질문"),
    "job": ("직무·전공", 10,
            "희망 직무와 전공 지식, 실습, 자격, 입사 후 하고 싶은 일을 묻는 질문"),
    "character": ("인성·태도", 8,
                  "협업, 책임감, 갈등 대처, 규칙 준수, 성실성 등 태도를 보는 질문"),
}
INTERVIEW_TOTAL = sum(n for _l, n, _d in INTERVIEW_CATEGORIES.values())
INTERVIEW_MIN_CHARS = 300


def interview_letter_items(content: dict) -> List[tuple]:
    """자소서 본문 중 내용이 있는 항목만, 양식 순서대로 (항목 이름, 본문)."""
    content = content if isinstance(content, dict) else {}
    return [(label, str(content.get(key) or "").strip())
            for key, label in ai.ALL_TEMPLATES.items()
            if str(content.get(key) or "").strip()]


def interview_letter_chars(content: dict) -> int:
    """자소서 항목을 모두 합친 글자 수(공백 포함)."""
    return sum(len(body) for _label, body in interview_letter_items(content))


def interview_letter_hash(content: dict) -> str:
    """자소서 글의 지문. 묶음을 만든 뒤 자소서가 바뀌었는지 가린다."""
    return content_hash(json.dumps(interview_letter_items(content), ensure_ascii=False))


def _norm_q(text: str) -> str:
    return "".join(ch for ch in text if ch.isalnum())


def _interview_call(prompt_vars: dict, need: Dict[str, int], mask, labels: set,
                    taken: Dict[str, List[dict]], seen: set, avoid: List[str]) -> Optional[dict]:
    """한 번 불러서 모자란 갈래를 채운다. 실패하면 오류 dict, 성공하면 None."""
    cats = "\n".join(
        f'- "{key}" ({INTERVIEW_CATEGORIES[key][0]}) {n}개: {INTERVIEW_CATEGORIES[key][2]}'
        for key, n in need.items() if n > 0)
    prompt = ai_prompts.fill(ai_prompts.INTERVIEW_QUESTIONS_PROMPT,
                             total=sum(need.values()), categories=cats, **prompt_vars)
    if avoid:
        prompt += ("\n\n[이미 만든 질문 — 이것과 겹치지 않게 새로 만드십시오]\n"
                   + "\n".join(f"- {mask.mask(q)}" for q in avoid))
    res = llm.generate_json(prompt, temperature=0.4 if avoid else 0.3,
                            op="interview_questions", max_tokens=6000)
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}

    for q in ((res.data or {}).get("questions") or []):
        if not isinstance(q, dict):
            continue
        cat = str(q.get("category") or "").strip()
        if cat not in INTERVIEW_CATEGORIES:
            # 키 대신 이름을 적어 오는 경우가 있다.
            cat = next((k for k, v in INTERVIEW_CATEGORIES.items() if v[0] == cat), "")
        if not cat or len(taken[cat]) >= INTERVIEW_CATEGORIES[cat][1]:
            continue
        text = mask.unmask(str(q.get("question") or "")).strip()
        key = _norm_q(text)
        if not text or key in seen:
            continue
        seen.add(key)
        source = mask.unmask(str(q.get("source") or "")).strip()
        taken[cat].append({
            "category": cat,
            "question": text[:400],
            "intent": mask.unmask(str(q.get("intent") or "")).strip()[:300],
            # 자소서에 없는 항목 이름을 대면 버린다.
            "source": source if source in labels else "",
        })
    return None


def generate_interview_questions(items: List[tuple], user, job: str = "") -> dict:
    """완성한 자소서로 예상 면접 질문 30개를 만든다.

    items: [(항목 이름, 본문)]. AI 가 갈래별 개수를 못 채우면 모자란 만큼만
    한 번 더 묻는다. 그 이상은 하지 않는다 — 부를 때마다 돈이 든다. 그래도
    모자라면 만든 만큼 돌려주고 `short` 로 알린다.
    """
    if not items:
        return {"ok": False, "error": "내용이 있는 자소서 항목이 없습니다.",
                "error_type": "empty_letter"}

    mask = privacy.build(user)
    letter = "\n\n".join(f"[{label}]\n{body}" for label, body in items)
    prompt_vars = {"job": (job or "").strip() or "(고르지 않음)",
                   "letter": mask.mask(letter)}
    labels = {label for label, _b in items}
    taken: Dict[str, List[dict]] = {k: [] for k in INTERVIEW_CATEGORIES}
    seen: set = set()

    err = _interview_call(prompt_vars, {k: v[1] for k, v in INTERVIEW_CATEGORIES.items()},
                          mask, labels, taken, seen, [])
    if err:
        return err
    need = {k: v[1] - len(taken[k]) for k, v in INTERVIEW_CATEGORIES.items()}
    if any(n > 0 for n in need.values()):
        avoid = [q["question"] for k in taken for q in taken[k]]
        _interview_call(prompt_vars, need, mask, labels, taken, seen, avoid)

    out = [q for k in INTERVIEW_CATEGORIES for q in taken[k]]
    if not out:
        return {"ok": False, "error": "면접 질문을 만들지 못했습니다. 다시 시도해주세요.",
                "error_type": "empty"}
    for i, q in enumerate(out, 1):
        q["id"] = i
    return {"ok": True, "questions": out, "count": len(out),
            "short": len(out) < INTERVIEW_TOTAL, "model": llm.MODEL}


# ── 사실 확인 ──────────────────────────────────────────────


def verify_essay(draft: str, experiences: List[dict], user) -> dict:
    """초안에 경험에 없는 내용이 들어갔는지 확인한다."""
    if not (draft or "").strip():
        return {"ok": False, "error": "확인할 글이 없습니다.",
                "error_type": "empty"}

    mask = privacy.build(user)
    body = mask.mask(json.dumps(experiences, ensure_ascii=False, indent=2))
    safe_draft = mask.mask(draft)

    prompt = ai_prompts.fill(ai_prompts.ESSAY_VERIFY_PROMPT,
                             experience=body, draft=safe_draft)
    res = llm.generate_json(prompt, temperature=0.0, op="verify")
    if not res.ok:
        return {"ok": False, "error": res.error, "error_type": res.error_type}

    d = res.data or {}
    issues = []
    for it in (d.get("issues") or []):
        if not isinstance(it, dict):
            continue
        issues.append({
            "text": mask.unmask(str(it.get("text") or "")),
            "reason": mask.unmask(str(it.get("reason") or "")),
        })

    return {
        "ok": True,
        # 문제 목록이 비어 있을 때만 안전하다고 본다.
        # AI 가 safe=true 라 해 놓고 문제를 적어 오는 경우가 있다.
        "safe": bool(d.get("safe")) and not issues,
        "issues": issues,
    }
