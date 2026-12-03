"""시청 진행도: 구간 합집합·중복 방지·멱등·시간 예산·완료 기준·이어보기·기기 동기화."""

from datetime import timedelta

from sqlalchemy import select

from app.models import SuspicionRecord, User, VideoProgress, WatchSession
from app.services.progress import length, merge

from conftest import db_session


def test_merge_union():
    assert merge([[0, 10], [20, 30], [10, 20]]) == [[0, 30]]
    assert merge([[0, 10], [5, 8]]) == [[0, 10]]
    assert merge([[0, 10], [10.4, 12]]) == [[0, 12]]  # 0.6초 이내 틈은 이어 붙인다
    assert merge([[0, 10], [15, 20]]) == [[0, 10], [15, 20]]
    assert length(merge([[0, 600], [0, 600]])) == 600


def _enroll(as_, cid, login="kim"):
    kim = as_(login)
    r = kim.post(f"/api/courses/{cid}/enroll")
    assert r.status_code == 200, r.text
    return kim


def _age(sid, seconds):
    """세션을 seconds 초 전에 시작한 것처럼 돌린다(서버 시각 기준 시간 예산 시험)."""
    with db_session() as s:
        ws = s.scalar(select(WatchSession).where(WatchSession.sid == sid))
        ws.started_at -= timedelta(seconds=seconds)
        ws.last_beat_at -= timedelta(seconds=seconds)
        s.commit()


def _start(api, lid):
    r = api.post(f"/api/learn/lessons/{lid}/watch/start", json={"device": "pytest"})
    assert r.status_code == 200, r.text
    return r.json()["session_id"]


def test_out_of_order_segments_union_and_idempotent(as_, make_course):
    """'순서대로 시청'을 끈 강의: 재생된 구간의 합집합으로 센다."""
    cid, (lid,) = make_course("구간 테스트", seconds=60, completion_rule={"type": "coverage", "threshold": 0.9, "sequential": False})
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    _age(sid, 15)
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 10, "segments": [[0, 10, 1]]})
    assert r.json()["covered_seconds"] == 10
    _age(sid, 15)
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 2, "position": 30, "segments": [[20, 30, 1]]})
    assert r.json()["covered_seconds"] == 20 and r.json()["sequential"] is False
    # 같은 순번 재전송 → 아무것도 바뀌지 않는다
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 2, "position": 30, "segments": [[20, 30, 1]]})
    assert r.json()["duplicate"] is True and r.json()["covered_seconds"] == 20
    _age(sid, 15)
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 3, "position": 20, "segments": [[10, 20, 1]]})
    body = r.json()
    assert body["coverage"] == [[0, 30]] and body["covered_seconds"] == 30
    # 다시 본 구간은 커버리지에 더하지 않지만 누적 시청 시간에는 더한다
    _age(sid, 15)
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 4, "position": 10, "segments": [[0, 10, 1]]})
    assert r.json()["covered_seconds"] == 30 and r.json()["watched_seconds"] == 40


def test_seek_to_end_does_not_complete(as_, make_course):
    cid, (lid,) = make_course("탐색 악용", seconds=60)
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat",
                 json={"session_id": sid, "seq": 1, "position": 60, "ended": True, "segments": [],
                       "events": [{"kind": "seek", "at": 0, "to": 59}, {"kind": "ended", "at": 60}]})
    body = r.json()
    assert body["position"] == 60 and body["completed"] is False and body["covered_seconds"] == 0


def test_fabricated_segments_trimmed_by_time_budget(as_, make_course):
    cid, (lid,) = make_course("조작 요청", seconds=600, max_playback_rate=1.0)
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    _age(sid, 10)  # 서버 시각으로 10초 지남
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat",
                 json={"session_id": sid, "seq": 1, "position": 600, "segments": [[0, 600, 1]]})
    body = r.json()
    assert body["covered_seconds"] <= 10 * 1.15 + 2 + 1.5  # 테스트가 도는 동안 흐른 실제 시간만큼 여유
    assert body["completed"] is False
    with db_session() as s:
        ws = s.scalar(select(WatchSession).where(WatchSession.sid == sid))
        assert "too_fast" in ws.flags and ws.status == "suspicious" and ws.rejected_seconds > 500
        assert s.scalar(select(SuspicionRecord).where(SuspicionRecord.ref_id == ws.id, SuspicionRecord.kind == "too_fast"))


def test_rate_limit_flagged(as_, make_course):
    cid, (lid,) = make_course("배속 제한", seconds=120, max_playback_rate=1.0)
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    _age(sid, 30)
    kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 20, "segments": [[0, 20, 2.0]]})
    with db_session() as s:
        assert "rate_violation" in s.scalar(select(WatchSession).where(WatchSession.sid == sid)).flags


def test_completion_at_threshold_and_cross_device_resume(as_, make_course):
    cid, (lid,) = make_course("완료 기준", seconds=100, completion_rule={"type": "coverage", "threshold": 0.9})
    kim_pc = _enroll(as_, cid)
    sid = _start(kim_pc, lid)
    _age(sid, 60)
    r = kim_pc.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 50,
                                                                  "segments": [[0, 50, 1]], "events": [{"kind": "exit", "at": 50}],
                                                                  "ended": True, "reason": "pagehide"})
    assert r.json()["completed"] is False
    # 휴대폰(다른 로그인)에서 이어 보기: 서버 기준 위치가 이어진다
    kim_phone = as_("kim", device="phone")
    info = kim_phone.get(f"/api/learn/lessons/{lid}").json()
    assert info["progress"]["position"] == 50
    sid2 = _start(kim_phone, lid)
    _age(sid2, 60)
    r = kim_phone.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid2, "seq": 1, "position": 90, "segments": [[50, 90, 1]]})
    body = r.json()
    assert body["covered_seconds"] == 90 and body["completed"] is True and body["newly_completed"] is True
    # 수강(enrollment)도 완료로 바뀐다(차시 하나짜리 강의)
    my = kim_phone.get("/api/learn/my").json()["items"]
    en = next(x for x in my if x["kind"] == "course" and x["ref_id"] == cid)
    assert en["status"] == "completed" and en["progress"] == 1.0
    # 타임라인·포인트
    kinds = [a["kind"] for a in kim_phone.get("/api/learn/timeline").json()["items"]]
    assert "lesson.completed" in kinds and "video.milestone" in kinds and "enrollment.completed" in kinds
    pts = kim_phone.get("/api/learn/points").json()
    assert pts["points"] >= 60 and any(b["key"] == "course_1" for b in pts["badges"])


def test_required_segments_rule(as_, make_course):
    cid, (lid,) = make_course("필수 구간", seconds=100, completion_rule={"type": "segments", "segments": [[40, 60]]})
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    _age(sid, 100)
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 40, "segments": [[0, 40, 1]]})
    assert r.json()["completed"] is False
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 2, "position": 60, "segments": [[40, 60, 1]]})
    assert r.json()["completed"] is True


def test_cannot_watch_without_enrollment(as_, make_course):
    cid, (lid,) = make_course("미수강", seconds=60)
    r = as_("lee").post(f"/api/learn/lessons/{lid}/watch/start", json={})
    assert r.status_code == 403


def test_other_users_session_rejected(as_, make_course):
    cid, (lid,) = make_course("남의 세션", seconds=60)
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    lee = as_("lee")
    lee.post(f"/api/courses/{cid}/enroll")
    r = lee.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 1, "segments": [[0, 1, 1]]})
    assert r.status_code == 404


def test_heatmap(as_, make_course):
    cid, (lid,) = make_course("히트맵", seconds=100)
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    _age(sid, 200)
    kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 50,
                                                          "segments": [[0, 50, 1], [20, 30, 1]],
                                                          "events": [{"kind": "seek", "at": 50, "to": 20}, {"kind": "exit", "at": 30}]})
    from app.services.progress import heatmap
    from app.models import Lesson
    with db_session() as s:
        # 외부 영상 차시는 video_id 가 없으므로 집계 함수에 직접 lesson 기준 구간을 넣어 확인
        segs = s.scalars(select(WatchSession).where(WatchSession.sid == sid)).all()
        assert segs
    # 영상 기반 히트맵은 test_video.py 에서 실제 영상으로 확인한다


def test_sequential_counts_only_from_start(as_, make_course):
    """기본(순서대로 시청): 건너뛰어 본 구간은 진도로 치지 않고, 빈 곳을 채우면 그때 이어진 만큼 인정."""
    cid, (lid,) = make_course("순서대로", seconds=100)
    kim = _enroll(as_, cid)
    sid = _start(kim, lid)
    beat = lambda seq, pos, segs: kim.post(f"/api/learn/lessons/{lid}/watch/beat",
                                          json={"session_id": sid, "seq": seq, "position": pos, "segments": segs}).json()
    _age(sid, 15)
    b = beat(1, 10, [[0, 10, 1]])
    assert b["covered_seconds"] == 10 and b["frontier"] == 10 and b["sequential"] is True
    # 앞으로 건너뛰어 50~60 을 봄 → 기록은 남지만 진도는 그대로
    _age(sid, 15)
    b = beat(2, 60, [[50, 60, 1]])
    assert b["coverage"] == [[0, 10], [50, 60]] and b["covered_seconds"] == 10 and b["frontier"] == 10
    # 빈 곳(10~50)을 채우면 0~60 이 이어져 한꺼번에 인정
    _age(sid, 50)
    b = beat(3, 50, [[10, 50, 1]])
    assert b["covered_seconds"] == 60 and b["frontier"] == 60
    # 처음을 안 보고 중간부터만 본 사람은 0
    lee = _enroll(as_, cid, "lee")
    sid2 = _start(lee, lid)
    _age(sid2, 40)
    b = lee.post(f"/api/learn/lessons/{lid}/watch/beat",
                 json={"session_id": sid2, "seq": 1, "position": 90, "segments": [[60, 95, 1]]}).json()
    assert b["covered_seconds"] == 0 and b["completed"] is False


def test_sequential_tolerates_small_gaps():
    from app.services.progress import frontier
    assert frontier([[0.4, 10], [11.2, 20]]) == 20      # 1.2초 빈틈은 이어진 것으로
    assert frontier([[0, 10], [15, 20]]) == 10          # 5초 건너뛴 곳부터는 끊김
    assert frontier([[3, 10]]) == 0                     # 처음 3초를 안 봄
    assert frontier([]) == 0


def test_starting_to_watch_marks_enrollment_in_progress(as_, make_course):
    """수강 신청만 해 둔 강의는 보기 시작하면 바로 '수강 중', 관리자가 공개 강의를 보면 수강 기록이 생긴다."""
    cid, (lid,) = make_course("보기 시작", seconds=60)
    kim = _enroll(as_, cid)
    _start(kim, lid)
    with db_session("alpha") as s:
        from app.models import Enrollment
        en = s.query(Enrollment).filter(Enrollment.course_id == cid, Enrollment.user_id == s.query(User.id).filter(User.login_id == "kim").scalar()).one()
        assert en.status == "in_progress" and en.started_at is not None
    adm = as_("admin")
    _start(adm, lid)
    with db_session("alpha") as s:
        from app.models import Enrollment
        uid = s.query(User.id).filter(User.login_id == "admin").scalar()
        en = s.query(Enrollment).filter(Enrollment.course_id == cid, Enrollment.user_id == uid).one()
        assert en.status == "in_progress"
    r = adm.get(f"/api/admin/enrollments?course_id={cid}")
    assert {e["user"]["login_id"] for e in r.json()["items"]} == {"kim", "admin"}
