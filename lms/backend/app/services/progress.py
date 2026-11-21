"""시청 진행도.

**진행도 = 처음(0초)부터 끊기지 않고 이어서 재생된 지점 / 영상 길이** (기본, 규칙 sequential=true)
  건너뛰어 띄엄띄엄 본 구간은 기록(히트맵·이어보기)에는 남지만 진도로 치지 않는다.
  빈 곳을 나중에 채우면 그때 이어진 만큼 한꺼번에 인정된다.
  강의 완료 기준에서 '순서대로 시청'을 끄면(sequential=false) 재생된 구간의 합집합으로 센다.

재생바 위치(position)는 이어보기에만 쓰고 진행도 계산에는 쓰지 않는다.
플레이어는 '방금 재생된 구간'([[시작, 끝, 배속], …])을 보내고, 서버는 그 구간을
그대로 믿지 않고 아래를 검사한 뒤 인정한 만큼만 합집합에 더한다.

  1) 순번(seq)  같은 순번이 다시 오면 아무것도 하지 않는다(재전송·중복 요청 멱등).
  2) 시간 예산  세션을 연 뒤 서버 시각으로 흐른 시간 × 허용 배속 × 1.15 + 2초
                보다 많은 재생은 있을 수 없다. 넘치면 깎고 'too_fast' 로 표시한다.
                → 재생바를 끝으로 끌거나 요청을 조작해 구간을 부풀려도 인정되지 않는다.
  3) 배속       강의가 허용한 배속보다 빠르면 'rate_violation'.
  4) 범위       0 ~ 영상 길이 밖의 구간은 잘라낸다.
  5) 동시 재생  같은 사용자가 다른 영상을 동시에 재생하면 'parallel_playback'.

의심 표시는 기록일 뿐이다. 이미 인정된 학습 기록을 지우지 않는다.

한계: 브라우저가 보낸 재생 정보로는 사람이 화면을 보고 있었는지 알 수 없다.
여기서 말하는 진행도는 '영상이 실제로 재생된 구간'이지 집중도가 아니다.
"""

import time
from datetime import timedelta
from typing import Iterable, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..models import (Chapter, Course, Curriculum, CurriculumItem, Enrollment,
                      Exam, ExamAttempt, LearningActivity, Lesson, SuspicionRecord,
                      Video, VideoProgress, VideoQuiz, VideoQuizAnswer, WatchEvent,
                      WatchSegment, WatchSession)

ROLLUP_SECONDS = 30
_ROLLUP = {}            # (사용자, 강의) → 마지막으로 수강 진행률을 다시 계산한 시각
BUDGET_SLACK = 1.15     # 시간 예산 여유(네트워크 지연·타이머 오차)
BUDGET_FLAT = 2.0       # 초
MERGE_GAP = 0.6         # 이만큼 떨어진 구간은 이어진 것으로 본다(이벤트 간격 오차)
MILESTONES = (0.25, 0.5, 0.75)


# ── 구간 계산 ────────────────────────────────────────────────
def merge(intervals: Iterable, gap: float = MERGE_GAP) -> List[List[float]]:
    items = sorted([float(a), float(b)] for a, b, *_ in intervals if float(b) > float(a))
    out: List[List[float]] = []
    for s, e in items:
        if out and s <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [[round(s, 2), round(e, 2)] for s, e in out]


def length(intervals: Iterable) -> float:
    return round(sum(e - s for s, e in intervals), 2)


def clip(intervals: Iterable, lo: float, hi: float) -> List[List[float]]:
    out = []
    for s, e, *_ in intervals:
        s, e = max(lo, float(s)), min(hi, float(e))
        if e > s:
            out.append([s, e])
    return out


def covered_in(coverage: list, lo: float, hi: float) -> float:
    return length(clip(coverage, lo, hi))


SEQ_START_TOL = 2.0   # 0초에서 이만큼 늦게 시작해도 '처음부터'로 본다(첫 프레임·이어보기 오차)
SEQ_GAP = 1.5         # 순서대로 볼 때 이만큼의 빈틈은 이어진 것으로 본다(네트워크·타이머 오차)


def frontier(coverage: Iterable) -> float:
    """처음부터 끊기지 않고 이어서 본 마지막 지점(초)."""
    runs = merge(coverage or [], gap=SEQ_GAP)
    if not runs or runs[0][0] > SEQ_START_TOL:
        return 0.0
    return runs[0][1]


def is_sequential(rule: dict) -> bool:
    return bool(rule.get("sequential", True))


def counted_coverage(coverage: list, rule: dict) -> list:
    """진도로 인정하는 구간. 순서대로 시청이면 [0, 이어 본 지점] 하나뿐."""
    if not is_sequential(rule):
        return coverage or []
    f = frontier(coverage)
    return [[0.0, f]] if f > 0 else []


# ── 규칙 ────────────────────────────────────────────────────
def lesson_rule(lesson: Lesson, course: Course) -> dict:
    return lesson.completion_rule or course.completion_rule or {"type": "coverage", "threshold": 0.9}


def lesson_max_rate(lesson: Lesson, course: Course) -> float:
    return float(lesson.max_playback_rate or course.max_playback_rate or 2.0)


def evaluate_completion(db: Session, prog: VideoProgress, lesson: Lesson, course: Course) -> bool:
    """규칙을 만족하면 True. 영상 중간 '통과 필수' 퀴즈도 맞혀야 한다."""
    rule = lesson_rule(lesson, course)
    dur = prog.duration or 0
    if dur <= 0:
        return False
    kind = rule.get("type", "coverage")
    cov = counted_coverage(prog.coverage, rule)
    ok = False
    if kind == "coverage":
        ok = length(cov) / dur >= float(rule.get("threshold", 0.9)) - 1e-6
    elif kind == "segments":
        ok = all(covered_in(cov, s, e) >= (e - s) * 0.95 for s, e in rule.get("segments", []))
        ok = ok and bool(rule.get("segments"))
    elif kind == "chapters":
        chapters = db.scalars(select(Chapter).where(Chapter.video_id == lesson.video_id, Chapter.required.is_(True))).all()
        ok = bool(chapters) and all(
            covered_in(cov, c.start, c.end or dur) >= ((c.end or dur) - c.start) * 0.9 for c in chapters)
    if ok and lesson.video_id:
        must = db.scalars(select(VideoQuiz.id).where(VideoQuiz.video_id == lesson.video_id, VideoQuiz.must_pass.is_(True))).all()
        if must:
            passed = set(db.scalars(select(VideoQuizAnswer.quiz_id).where(
                VideoQuizAnswer.user_id == prog.user_id, VideoQuizAnswer.quiz_id.in_(must),
                VideoQuizAnswer.correct.is_(True))).all())
            ok = set(must) <= passed
    return ok


def lesson_ratio(prog: Optional[VideoProgress], lesson: Lesson, course: Course) -> float:
    """완료 기준 대비 진행률(0~1). 완료면 1."""
    if prog is None:
        return 0.0
    if prog.completed:
        return 1.0
    rule = lesson_rule(lesson, course)
    th = float(rule.get("threshold", 0.9)) if rule.get("type", "coverage") == "coverage" else 1.0
    return round(min(0.99, (prog.ratio or 0) / max(th, 0.01)), 4)


# ── 시청 세션 ───────────────────────────────────────────────
def get_or_create_progress(db: Session, user_id: int, lesson: Lesson, duration: float) -> VideoProgress:
    prog = db.scalar(select(VideoProgress).where(VideoProgress.user_id == user_id, VideoProgress.lesson_id == lesson.id))
    if prog is None:
        prog = VideoProgress(user_id=user_id, lesson_id=lesson.id, course_id=lesson.course_id,
                             video_id=lesson.video_id, duration=duration or 0, coverage=[])
        db.add(prog)
        db.flush()
    elif duration and abs((prog.duration or 0) - duration) > 0.5:
        prog.duration = duration
    return prog


def lesson_duration(db: Session, lesson: Lesson) -> float:
    if lesson.kind == "video" and lesson.video_id:
        v = db.get(Video, lesson.video_id)
        return float(v.duration or 0) if v else 0.0
    if lesson.kind == "external":
        return float(lesson.external_seconds or 0)
    return 0.0


def start_session(db: Session, user_id: int, lesson: Lesson, sid: str, login_sid: Optional[str],
                  device: Optional[str], ip: Optional[str]) -> WatchSession:
    now = utcnow()
    ws = WatchSession(sid=sid, user_id=user_id, lesson_id=lesson.id, video_id=lesson.video_id,
                      login_session=login_sid, device=(device or "")[:120], ip=ip, started_at=now, last_beat_at=now)
    db.add(ws)
    _log(db, user_id, "video.open", lesson, f"{lesson.title} 학습 시작", {"device": device})
    return ws


def _flag(db: Session, ws: WatchSession, kind: str, detail: dict) -> None:
    if kind not in (ws.flags or []):
        ws.flags = list(ws.flags or []) + [kind]
        db.add(SuspicionRecord(user_id=ws.user_id, kind=kind, ref_type="watch_session", ref_id=ws.id, detail=detail))
    ws.status = "suspicious"


def heartbeat(db: Session, ws: WatchSession, lesson: Lesson, course: Course, seq: int, position: float,
              segments: list, events: list, ended: bool = False, end_reason: Optional[str] = None) -> dict:
    """하트비트 하나를 반영하고 현재 진행 상태를 돌려준다."""
    now = utcnow()
    duration = lesson_duration(db, lesson)
    prog = get_or_create_progress(db, ws.user_id, lesson, duration)
    if ws.ended_at is not None and seq > ws.last_seq and not ended:
        # 끝난 세션에 늦게 도착한 하트비트도 순번이 새로우면 받는다(예: 오프라인 재전송).
        pass
    if seq <= ws.last_seq:
        return state(db, prog, lesson, course, duplicate=True)

    max_rate = lesson_max_rate(lesson, course)
    elapsed = max(0.0, (now - ws.last_beat_at).total_seconds())
    # 예산은 '세션을 연 뒤 서버 시각으로 흐른 시간 × 허용 배속'에서 이미 인정한 재생량을 뺀 것.
    # 하트비트마다 따로 재지 않는 이유: 네트워크가 끊겼다 붙으면 밀린 하트비트가 한꺼번에 오는데,
    # 그때도 실제로 본 만큼은 인정해야 한다. 세션 전체 합으로 막으면 실제 시간보다 많이 보는 것은 여전히 불가능하다.
    budget = max(0.0, (now - ws.started_at).total_seconds() * max_rate * BUDGET_SLACK + BUDGET_FLAT - ws.played_seconds)

    clean = []
    for seg in segments[:200]:
        try:
            s, e = float(seg[0]), float(seg[1])
            rate = float(seg[2]) if len(seg) > 2 else 1.0
        except (TypeError, ValueError, IndexError):
            _flag(db, ws, "tamper", {"reason": "malformed_segment"})
            continue
        if rate > max_rate + 0.01:
            _flag(db, ws, "rate_violation", {"rate": rate, "max": max_rate})
            rate = max_rate
        if duration > 0:
            s, e = max(0.0, s), min(duration, e)
        if e - s < 0.05:
            continue
        clean.append([s, e, rate])

    claimed = sum(e - s for s, e, _ in clean)
    accepted = []
    if claimed > budget + 0.01:
        _flag(db, ws, "too_fast", {"claimed": round(claimed, 1), "budget": round(budget, 1), "since_last_beat": round(elapsed, 1)})
        left = budget
        for s, e, r in clean:  # 앞에서부터 예산만큼만 인정
            if left <= 0:
                break
            take = min(e - s, left)
            accepted.append([s, s + take, r])
            left -= take
        ws.rejected_seconds += round(claimed - budget, 2)
    else:
        accepted = clean

    # 동시에 다른 영상을 재생 중인가
    if accepted:
        other = db.scalar(select(WatchSession.id).where(
            WatchSession.user_id == ws.user_id, WatchSession.id != ws.id, WatchSession.ended_at.is_(None),
            WatchSession.lesson_id != ws.lesson_id, WatchSession.last_beat_at > now - timedelta(seconds=20),
            WatchSession.played_seconds > 0))
        if other:
            _flag(db, ws, "parallel_playback", {"other_session": other})

    for s, e, r in accepted:
        db.add(WatchSegment(session_id=ws.id, user_id=ws.user_id, video_id=lesson.video_id, lesson_id=lesson.id,
                            start=round(s, 2), end=round(e, 2), rate=r, recorded_at=now))
    for ev in events[:100]:
        kind = str(ev.get("kind", ""))[:20]
        if kind not in ("seek", "pause", "ended", "exit", "rate", "error", "play"):
            continue
        db.add(WatchEvent(session_id=ws.id, video_id=lesson.video_id, kind=kind,
                          at=float(ev.get("at") or 0), to=_f(ev.get("to")), value=str(ev.get("value") or "")[:60] or None,
                          recorded_at=now))

    played = sum((e - s) for s, e, _ in accepted)
    ws.played_seconds = round(ws.played_seconds + played, 2)
    ws.last_seq = seq
    ws.last_beat_at = now
    if ended:
        ws.ended_at = now
        ws.end_reason = (end_reason or "closed")[:30]

    before_ratio = prog.ratio or 0
    if accepted:
        prog.coverage = merge(list(prog.coverage or []) + [[s, e] for s, e, _ in accepted])
    # 진도로 인정하는 시간: 순서대로 시청이면 처음부터 이어 본 만큼만(규칙을 바꾸면 다음 하트비트부터 반영)
    prog.covered_seconds = length(counted_coverage(prog.coverage, lesson_rule(lesson, course)))
    if accepted:
        prog.watched_seconds = round((prog.watched_seconds or 0) + played, 2)
        prog.first_watched_at = prog.first_watched_at or now
    prog.last_watched_at = now
    prog.last_device = ws.device
    if duration > 0:
        prog.position = max(0.0, min(float(position or 0), duration))
        prog.ratio = round(min(1.0, prog.covered_seconds / duration), 4)
    if ws.status == "suspicious":
        prog.flagged = True

    for m in MILESTONES:
        if before_ratio < m <= prog.ratio:
            _log(db, ws.user_id, "video.milestone", lesson, f"{lesson.title} {int(m * 100)}% 시청", {"ratio": m})

    newly_completed = False
    if not prog.completed and evaluate_completion(db, prog, lesson, course):
        prog.completed, prog.completed_at = True, now
        newly_completed = True
        _log(db, ws.user_id, "lesson.completed", lesson, f"{lesson.title} 학습 완료", {})
    # 수강(교육과정) 진행률 다시 계산은 무겁다. 완료가 바뀌었을 때와 사용자·강의마다 30초에 한 번만 한다.
    # (하트비트는 8초마다 오므로 매번 하면 DB 쓰기 잠금을 오래 잡는다.)
    key = (ws.user_id, course.id)
    mono = time.monotonic()
    if newly_completed or ended or mono - _ROLLUP.get(key, 0) >= ROLLUP_SECONDS:
        _ROLLUP[key] = mono
        db.flush()
        touch_enrollments(db, ws.user_id, course.id)
    if newly_completed:
        from . import gamification, events as ev_bus
        gamification.award(db, ws.user_id, "lesson_complete", f"lesson:{lesson.id}")
        ev_bus.lesson_completed(db, ws.user_id, lesson, course)
    return state(db, prog, lesson, course, accepted_seconds=round(played, 2), newly_completed=newly_completed)


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def state(db: Session, prog: VideoProgress, lesson: Lesson, course: Course, **extra) -> dict:
    rule = lesson_rule(lesson, course)
    out = {
        "position": prog.position, "duration": prog.duration, "coverage": prog.coverage or [],
        # 플레이어가 '아직 안 본 곳으로 건너뛰기'를 막는 기준
        "sequential": is_sequential(rule), "frontier": frontier(prog.coverage),
        "covered_seconds": prog.covered_seconds, "watched_seconds": prog.watched_seconds,
        "ratio": prog.ratio, "progress": lesson_ratio(prog, lesson, course),
        "completed": prog.completed, "completed_at": prog.completed_at,
        "rule": rule, "max_rate": lesson_max_rate(lesson, course),
    }
    out.update(extra)
    return out


def _log(db: Session, user_id: int, kind: str, lesson: Optional[Lesson], title: str, meta: dict,
         course_id: Optional[int] = None) -> None:
    db.add(LearningActivity(user_id=user_id, kind=kind, course_id=course_id or (lesson.course_id if lesson else None),
                            ref_type="lesson" if lesson else None, ref_id=lesson.id if lesson else None,
                            title=title[:300], meta=meta, at=utcnow()))


def log_activity(db: Session, user_id: int, kind: str, title: str, course_id: Optional[int] = None,
                 ref_type: Optional[str] = None, ref_id: Optional[int] = None, meta: Optional[dict] = None) -> None:
    db.add(LearningActivity(user_id=user_id, kind=kind, course_id=course_id, ref_type=ref_type, ref_id=ref_id,
                            title=title[:300], meta=meta or {}, at=utcnow()))


# ── 강의·교육과정 진행률 ────────────────────────────────────
def course_progress(db: Session, user_id: int, course: Course) -> dict:
    lessons = [l for l in course.lessons]
    required = [l for l in lessons if l.required] or lessons
    progs = {p.lesson_id: p for p in db.scalars(select(VideoProgress).where(
        VideoProgress.user_id == user_id, VideoProgress.course_id == course.id))}
    done_scorm = _scorm_done(db, user_id, [l.id for l in lessons if l.kind == "scorm"])
    per = {}
    for l in lessons:
        if l.kind == "document":
            per[l.id] = 1.0 if (progs.get(l.id) and progs[l.id].completed) else 0.0
        elif l.kind == "scorm":
            per[l.id] = 1.0 if l.id in done_scorm else 0.0
        else:
            per[l.id] = lesson_ratio(progs.get(l.id), l, course)
    ratio = round(sum(per[l.id] for l in required) / len(required), 4) if required else 0.0
    lessons_done = all(per[l.id] >= 1.0 for l in required) if required else False
    exams_ok = True
    if (course.completion_rule or {}).get("require_exams_passed"):
        exam_ids = db.scalars(select(Exam.id).where(Exam.course_id == course.id, Exam.status == "published")).all()
        for eid in exam_ids:
            if not db.scalar(select(ExamAttempt.id).where(ExamAttempt.exam_id == eid, ExamAttempt.user_id == user_id,
                                                         ExamAttempt.passed.is_(True))):
                exams_ok = False
    watched = sum((p.watched_seconds or 0) for p in progs.values())
    last = max((p.last_watched_at for p in progs.values() if p.last_watched_at), default=None)
    return {"ratio": ratio if not (lessons_done and exams_ok) else 1.0,
            "completed": lessons_done and exams_ok and bool(required),
            "lessons": per, "watched_seconds": round(watched, 1), "last_watched_at": last,
            "remaining_required": [l.id for l in required if per[l.id] < 1.0]}


def _scorm_done(db: Session, user_id: int, lesson_ids: list) -> set:
    if not lesson_ids:
        return set()
    from ..models import ScormAttempt
    rows = db.scalars(select(ScormAttempt).where(ScormAttempt.user_id == user_id, ScormAttempt.lesson_id.in_(lesson_ids)))
    return {a.lesson_id for a in rows if (a.completion_status in ("completed",) or a.success_status == "passed"
                                           or a.completion_status == "passed")}


def curriculum_progress(db: Session, user_id: int, cur: Curriculum, cache: Optional[dict] = None) -> dict:
    cache = cache if cache is not None else {}
    items = list(cur.items)
    per = {}
    for it in items:
        if it.course_id not in cache:
            cache[it.course_id] = course_progress(db, user_id, it.course)
        per[it.course_id] = cache[it.course_id]
    required = [it for it in items if it.required]
    optional = [it for it in items if not it.required]
    rule = cur.completion_rule or {}
    min_opt = int(rule.get("min_optional") or 0)
    req_ratio = (sum(per[i.course_id]["ratio"] for i in required) / len(required)) if required else None
    opt_done = sum(1 for i in optional if per[i.course_id]["completed"])
    parts = []
    if required:
        parts.append(req_ratio)
    if min_opt:
        parts.append(min(1.0, opt_done / min_opt))
    if not parts and optional:
        parts.append(sum(per[i.course_id]["ratio"] for i in optional) / len(optional))
    ratio = round(sum(parts) / len(parts), 4) if parts else 0.0
    completed = bool(items) and all(per[i.course_id]["completed"] for i in required) and opt_done >= min_opt
    if completed and rule.get("min_grade") is not None:
        from ..models import GradeResult
        gr = db.scalar(select(GradeResult).where(GradeResult.curriculum_id == cur.id, GradeResult.user_id == user_id))
        total = (gr.override_total if gr and gr.override_total is not None else (gr.total if gr else None))
        completed = total is not None and total >= float(rule["min_grade"])
    return {"ratio": 1.0 if completed else min(ratio, 0.99 if items else 0), "completed": completed,
            "courses": {cid: {"ratio": v["ratio"], "completed": v["completed"]} for cid, v in per.items()}}


def touch_enrollments(db: Session, user_id: int, course_id: int) -> None:
    """이 강의가 들어 있는 수강(단일 강의·교육과정)의 진행률과 상태를 갱신한다."""
    now = utcnow()
    course = db.get(Course, course_id)
    if course is None:
        return
    cache = {}
    cur_ids = db.scalars(select(CurriculumItem.curriculum_id).where(CurriculumItem.course_id == course_id)).all()
    q = select(Enrollment).where(Enrollment.user_id == user_id, Enrollment.status.in_(("not_started", "in_progress", "completed")))
    for en in db.scalars(q):
        if en.course_id == course_id and en.curriculum_id is None:
            cache[course_id] = cache.get(course_id) or course_progress(db, user_id, course)
            res = cache[course_id]
        elif en.curriculum_id in cur_ids:
            cur = db.get(Curriculum, en.curriculum_id)
            res = curriculum_progress(db, user_id, cur, cache)
        else:
            continue
        _apply_enrollment(db, en, res, now)


def _apply_enrollment(db: Session, en: Enrollment, res: dict, now) -> None:
    en.progress = res["ratio"]
    en.last_activity_at = now
    if en.status == "not_started" and res["ratio"] > 0:
        en.status, en.started_at = "in_progress", en.started_at or now
    if res["completed"] and en.status != "completed":
        en.status, en.completed_at = "completed", now
        from . import events as ev_bus
        ev_bus.enrollment_completed(db, en)


def recompute_enrollment(db: Session, en: Enrollment) -> dict:
    if en.curriculum_id:
        res = curriculum_progress(db, en.user_id, db.get(Curriculum, en.curriculum_id))
    else:
        res = course_progress(db, en.user_id, db.get(Course, en.course_id))
    if en.status in ("not_started", "in_progress", "completed"):
        _apply_enrollment(db, en, res, en.last_activity_at or utcnow())
    return res


# ── 히트맵 ──────────────────────────────────────────────────
def heatmap(db: Session, video_id: int, duration: float, bins: int = 100) -> dict:
    """시간 구간별 재생 횟수·시청자 수·탐색·이탈. 집계 근거는 재생 구간과 플레이어 이벤트뿐이다."""
    if duration <= 0:
        return {"bins": [], "bin_seconds": 0}
    bins = max(10, min(bins, 400))
    width = duration / bins
    plays = [0.0] * bins
    viewers = [set() for _ in range(bins)]
    max_reach = {}
    for uid, s, e in db.execute(select(WatchSegment.user_id, WatchSegment.start, WatchSegment.end)
                                .where(WatchSegment.video_id == video_id)):
        a, b = int(s // width), min(bins - 1, int(max(s, e - 1e-6) // width))
        for i in range(a, b + 1):
            lo, hi = i * width, (i + 1) * width
            overlap = min(e, hi) - max(s, lo)
            if overlap > 0:
                plays[i] += overlap / width
                viewers[i].add(uid)
        max_reach[uid] = max(max_reach.get(uid, 0), e)
    seeks_from, seeks_to, pauses, exits = [0] * bins, [0] * bins, [0] * bins, [0] * bins
    for kind, at, to in db.execute(select(WatchEvent.kind, WatchEvent.at, WatchEvent.to).where(WatchEvent.video_id == video_id)):
        i = min(bins - 1, max(0, int((at or 0) // width)))
        if kind == "seek":
            seeks_from[i] += 1
            if to is not None:
                seeks_to[min(bins - 1, max(0, int(to // width)))] += 1
        elif kind == "pause":
            pauses[i] += 1
        elif kind == "exit":
            exits[i] += 1
    total_viewers = len(max_reach)
    out = []
    for i in range(bins):
        uniq = len(viewers[i])
        reached = sum(1 for r in max_reach.values() if r >= i * width)
        out.append({
            "start": round(i * width, 1), "end": round((i + 1) * width, 1),
            "plays": round(plays[i], 2), "viewers": uniq,
            "replays": round(max(0.0, plays[i] - uniq), 2),
            "seeks_from": seeks_from[i], "seeks_to": seeks_to[i], "pauses": pauses[i], "exits": exits[i],
            "retention": round(reached / total_viewers, 3) if total_viewers else 0,
        })
    return {"bins": out, "bin_seconds": round(width, 2), "viewers": total_viewers}
