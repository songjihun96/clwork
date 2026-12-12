"""AI 근거 검색: 강의 자막·자료를 조각으로 나눠 두고 질문과 가까운 조각을 찾는다.

한국어는 띄어쓰기·조사 때문에 단어 단위 검색이 잘 맞지 않는다. 그래서 글자 2개
단위(bigram)와 영문·숫자 단어를 색인어로 쓰고 BM25 점수로 순위를 매긴다.
외부 임베딩 API 가 없어도 돌고, 결과마다 '어느 강의 몇 분' 같은 근거 표시가 붙는다.
"""

import math
import re
from collections import Counter
from typing import Iterable, List, Optional

from sqlalchemy import delete, select

from ..models import (AISummary, Chapter, ContentChunk, Course, Lesson, Material,
                      Subtitle, VideoQuiz)

_WORD = re.compile(r"[A-Za-z0-9]+|[가-힣]+")
STOP = {"그리고", "그러나", "하지만", "있는", "있다", "합니다", "입니다", "에서", "으로", "에게", "하는", "것을", "것이", "무엇", "어떻게", "왜"}


def terms(text: str) -> List[str]:
    out = []
    for w in _WORD.findall((text or "").lower()):
        if w in STOP:
            continue
        if w[0].isascii():
            if len(w) > 1:
                out.append(w)
        elif len(w) == 1:
            out.append(w)
        else:
            out.extend(w[i:i + 2] for i in range(len(w) - 1))
    return out


def fmt_time(sec: Optional[float]) -> str:
    if sec is None:
        return ""
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _add(db, tenant_id, course_id, lesson_id, video_id, source, source_id, label, text, start=None, end=None):
    text = (text or "").strip()
    if not text:
        return
    db.add(ContentChunk(tenant_id=tenant_id, course_id=course_id, lesson_id=lesson_id, video_id=video_id, source=source,
                        source_id=source_id, label=label[:300], text=text[:4000], start=start, end=end, terms=terms(text)))


def window_cues(cues: list, seconds: float = 45.0) -> list:
    """자막 큐를 45초 남짓 묶음으로 합친다(너무 잘게 쪼개면 문맥이 없다)."""
    out, cur = [], None
    for c in cues:
        if cur is None:
            cur = {"start": c["start"], "end": c["end"], "text": c["text"]}
        elif c["end"] - cur["start"] <= seconds:
            cur["end"], cur["text"] = c["end"], cur["text"] + " " + c["text"]
        else:
            out.append(cur)
            cur = {"start": c["start"], "end": c["end"], "text": c["text"]}
    if cur:
        out.append(cur)
    return out


def rebuild_course(db, course: Course) -> int:
    """강의 하나의 검색 조각을 새로 만든다. 자막·자료가 바뀌면 부른다."""
    db.execute(delete(ContentChunk).where(ContentChunk.course_id == course.id))
    tid = course.tenant_id
    n_before = 0
    _add(db, tid, course.id, None, None, "description", course.id, f"강의 소개 · {course.title}",
         "\n".join(filter(None, [course.title, course.summary, course.description, " ".join(course.objectives or [])])))
    for idx, lesson in enumerate(course.lessons, 1):
        prefix = f"{idx}강 {lesson.title}"
        _add(db, tid, course.id, lesson.id, lesson.video_id, "description", lesson.id, prefix, lesson.description)
        if lesson.video_id:
            # 한국어 자막을 먼저, 없으면 아무 언어나
            subs = db.scalars(select(Subtitle).where(Subtitle.video_id == lesson.video_id, Subtitle.status == "ready")).all()
            sub = next((s for s in subs if s.lang.startswith("ko")), subs[0] if subs else None)
            if sub:
                for w in window_cues(sub.cues or []):
                    _add(db, tid, course.id, lesson.id, lesson.video_id, "transcript", sub.id,
                         f"{prefix} {fmt_time(w['start'])}", w["text"], w["start"], w["end"])
            for ch in db.scalars(select(Chapter).where(Chapter.video_id == lesson.video_id)):
                _add(db, tid, course.id, lesson.id, lesson.video_id, "chapter", ch.id,
                     f"{prefix} {fmt_time(ch.start)} · {ch.title}", f"{ch.title}\n{ch.summary or ''}", ch.start, ch.end)
            for q in db.scalars(select(VideoQuiz).where(VideoQuiz.video_id == lesson.video_id)):
                if q.explanation:
                    _add(db, tid, course.id, lesson.id, lesson.video_id, "quiz", q.id,
                         f"{prefix} {fmt_time(q.at)} 퀴즈 해설", f"{q.prompt}\n{q.explanation}", q.at, q.at)
            summ = db.scalar(select(AISummary).where(AISummary.video_id == lesson.video_id, AISummary.status == "published"))
            if summ:
                _add(db, tid, course.id, lesson.id, lesson.video_id, "summary", summ.id, f"{prefix} 요약 노트", summ.summary)
    for m in db.scalars(select(Material).where(Material.course_id == course.id)):
        for i, part in enumerate(split_paragraphs(m.text_extract or ""), 1):
            _add(db, tid, course.id, m.lesson_id, None, "material", m.id, f"자료 · {m.filename} ({i})", part)
    db.flush()
    return n_before


def split_paragraphs(text: str, size: int = 900) -> List[str]:
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n|\f", text):
        para = para.strip()
        if not para:
            continue
        if len(cur) + len(para) > size and cur:
            parts.append(cur)
            cur = para
        else:
            cur = (cur + "\n" + para).strip()
        while len(cur) > size * 1.5:
            parts.append(cur[:size])
            cur = cur[size:]
    if cur:
        parts.append(cur)
    return parts


def search(db, query: str, course_ids: Iterable[int], lesson_id: Optional[int] = None, k: int = 6) -> List[dict]:
    q = terms(query)
    if not q:
        return []
    stmt = select(ContentChunk).where(ContentChunk.course_id.in_(list(course_ids)))
    chunks = db.scalars(stmt).all()
    if not chunks:
        return []
    n = len(chunks)
    avg = sum(len(c.terms or []) for c in chunks) / n or 1
    df = Counter()
    for c in chunks:
        df.update(set(c.terms or []))
    qc = Counter(q)
    scored = []
    k1, b = 1.4, 0.75
    for c in chunks:
        tf = Counter(c.terms or [])
        dl = len(c.terms or []) or 1
        s = 0.0
        for t, qn in qc.items():
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += qn * idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * dl / avg))
        if lesson_id and c.lesson_id == lesson_id:
            s *= 1.3  # 지금 보는 영상의 조각을 조금 앞세운다
        if s > 0:
            scored.append((s, c))
    scored.sort(key=lambda x: -x[0])
    # 질문 색인어 중 몇 %가 맞았는지(근거가 있는지 판단할 때 쓴다)
    out = []
    for s, c in scored[:k]:
        hit = len(set(q) & set(c.terms or [])) / max(1, len(set(q)))
        out.append({"id": c.id, "score": round(s, 3), "coverage": round(hit, 3), "label": c.label, "source": c.source,
                    "lesson_id": c.lesson_id, "video_id": c.video_id, "start": c.start, "end": c.end, "text": c.text})
    return out
