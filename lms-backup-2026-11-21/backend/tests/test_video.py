"""영상: 조각 업로드·이어 올리기·형식 검사·FFmpeg 변환·서명 재생·Range·자막·히트맵·기관 격리."""

import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core import config
from app.models import Video, WatchSession
from app.services import jobs, media

from conftest import db_session

needs_ffmpeg = pytest.mark.skipif(not media.available(), reason="FFmpeg 없음")


@pytest.fixture(scope="module")
def sample_mp4():
    p = Path(tempfile.mkdtemp()) / "sample.mp4"
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=500:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(p)], check=True)
    return p


def _upload(api, path: Path, chunk=64 * 1024, break_after=None):
    data = path.read_bytes()
    r = api.post("/api/admin/uploads", json={"filename": path.name, "size": len(data), "title": "샘플"})
    assert r.status_code == 200, r.text
    uid = r.json()["uid"]
    off = 0
    sent = 0
    while off < len(data):
        part = data[off:off + chunk]
        r = api.put(f"/api/admin/uploads/{uid}?offset={off}", content=part)
        assert r.status_code == 200, r.text
        off = r.json()["received"]
        sent += 1
        if break_after and sent == break_after:
            return uid, off, data
    return uid, off, data


@needs_ffmpeg
def test_chunk_upload_resume_and_process(as_, sample_mp4):
    adm = as_("admin")
    uid, off, data = _upload(adm, sample_mp4, break_after=2)  # '연결 끊김'
    # 잘못된 위치로 보내면 409 와 함께 이어 올릴 위치를 알려 준다
    r = adm.put(f"/api/admin/uploads/{uid}?offset=0", content=data[:10])
    assert r.status_code == 409 and r.json()["error"]["details"]["received"] == off
    st = adm.get(f"/api/admin/uploads/{uid}").json()
    assert st["received"] == off
    while off < len(data):
        r = adm.put(f"/api/admin/uploads/{uid}?offset={off}", content=data[off:off + 64 * 1024])
        off = r.json()["received"]
    r = adm.post(f"/api/admin/uploads/{uid}/complete", json={"title": "샘플 영상"})
    assert r.status_code == 200, r.text
    vid = r.json()["video"]["id"]
    assert jobs.drain(5, kinds=["video.process"]) >= 1
    v = adm.get(f"/api/admin/videos/{vid}").json()
    assert v["status"] == "ready" and 5.5 < v["duration"] < 6.5 and v["width"] == 640
    assert [r["height"] for r in v["renditions"]] == [360]
    assert v["thumbnail_url"]
    pytest.video_id = vid


def test_bad_file_rejected(as_, tmp_path):
    adm = as_("admin")
    fake = tmp_path / "fake.mp4"
    fake.write_bytes(b"this is not a video at all" * 100)
    uid, off, data = _upload(adm, fake)
    r = adm.post(f"/api/admin/uploads/{uid}/complete", json={})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_file"
    r = adm.post("/api/admin/uploads", json={"filename": "virus.exe", "size": 10})
    assert r.status_code == 400


@needs_ffmpeg
def test_signed_hls_playback_and_isolation(as_, client):
    vid = pytest.video_id
    adm = as_("admin")
    cid = adm.post("/api/admin/courses", json={"title": "영상 강의", "max_playback_rate": 2.0}).json()["id"]
    lid = adm.post(f"/api/admin/courses/{cid}/lessons", json={"title": "1강", "kind": "video", "video_id": vid}).json()["id"]
    adm.patch(f"/api/admin/courses/{cid}", json={"status": "published"})
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")
    info = kim.get(f"/api/learn/lessons/{lid}").json()
    hls = info["playback"]["hls"]
    assert hls and "t=" in hls and info["watermark"]["enabled"]
    r = client.get(hls)
    assert r.status_code == 200 and "#EXTM3U" in r.text
    sub = [l for l in r.text.splitlines() if l and not l.startswith("#")][0]
    assert "?t=" in sub
    base = hls.split("master.m3u8")[0]
    r = client.get(base + sub)
    seg = [l for l in r.text.splitlines() if l.endswith(".ts") or ".ts?" in l][0]
    r = client.get(base + sub.split("/")[0] + "/" + seg)
    assert r.status_code == 200 and len(r.content) > 1000
    # 토큰 위조·없음
    assert client.get(hls.split("?")[0]).status_code == 403
    assert client.get(hls.replace("t=", "t=1.2.x")).status_code == 403
    # 다른 기관 사용자의 토큰으로는 못 본다
    from app.core.security import sign_media
    from app.models import User
    with db_session("beta") as s:
        beta_user = s.scalar(select(User).where(User.login_id == "kim")).id
    t = sign_media(f"v{vid}", beta_user)
    assert client.get(f"/api/media/v/{vid}/hls/master.m3u8?t={t}").status_code == 403
    # 원본 Range 요청(탐색)
    tok = info["playback"]["token"]
    r = client.get(f"/api/media/v/{vid}/original?t={tok}", headers={"Range": "bytes=100-199"})
    assert r.status_code == 206 and len(r.content) == 100 and r.headers["content-range"].startswith("bytes 100-199/")
    # 수강하지 않은 사람은 재생 정보를 못 받는다
    assert as_("park").get(f"/api/learn/lessons/{lid}").status_code == 403
    pytest.video_lesson = (cid, lid)


@needs_ffmpeg
def test_subtitles_chapters_quiz_and_heatmap(as_, client):
    vid = pytest.video_id
    cid, lid = pytest.video_lesson
    adm = as_("admin")
    srt = "1\n00:00:00,000 --> 00:00:02,500\n안전모를 착용합니다.\n\n2\n00:00:02,500 --> 00:00:05,000\n비상구를 확인합니다.\n"
    r = adm.post(f"/api/admin/videos/{vid}/subtitles", data={"lang": "ko", "label": "한국어"},
                 files={"file": ("ko.srt", srt.encode(), "application/x-subrip")})
    assert r.status_code == 200 and r.json()["cue_count"] == 2
    sid = r.json()["id"]
    r = adm.patch(f"/api/admin/subtitles/{sid}", json={"cues": [{"start": 0, "end": 2.5, "text": "안전모를 꼭 착용합니다."},
                                                                 {"start": 2.5, "end": 5, "text": "비상구를 확인합니다."}]})
    assert r.status_code == 200
    adm.post(f"/api/admin/videos/{vid}/chapters", json={"start": 0, "end": 3, "title": "보호구", "required": True})
    q = adm.post(f"/api/admin/videos/{vid}/quizzes", json={"at": 3, "qtype": "ox", "prompt": "안전모는 필수다", "answer": ["true"],
                                                           "must_pass": True}).json()
    kim = as_("kim")
    info = kim.get(f"/api/learn/lessons/{lid}").json()
    vtt = client.get(info["playback"]["subtitles"][0]["url"])
    assert vtt.status_code == 200 and vtt.text.startswith("WEBVTT") and "꼭 착용" in vtt.text
    assert info["quizzes"][0]["must_pass"] and "answer" not in info["quizzes"][0]  # 정답은 학습자에게 보내지 않는다
    s = kim.post(f"/api/learn/lessons/{lid}/watch/start", json={}).json()["session_id"]
    with db_session() as dbs:
        ws = dbs.scalar(select(WatchSession).where(WatchSession.sid == s))
        from datetime import timedelta
        ws.started_at -= timedelta(seconds=20)
        dbs.commit()
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": s, "seq": 1, "position": 6, "segments": [[0, 6, 1]],
                                                              "events": [{"kind": "pause", "at": 3}, {"kind": "ended", "at": 6}]})
    assert r.json()["covered_seconds"] >= 5.9 and r.json()["completed"] is False  # 필수 퀴즈를 아직 안 풀었다
    r = kim.post(f"/api/learn/video-quizzes/{q['id']}/answer", json={"response": ["true"]})
    assert r.json()["correct"] is True
    r = kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": s, "seq": 2, "position": 6, "segments": []})
    assert r.json()["completed"] is True
    hm = adm.get(f"/api/admin/analytics/videos/{vid}/heatmap?bins=12").json()
    assert hm["viewers"] == 1 and sum(b["plays"] for b in hm["bins"]) > 5 and any(b["pauses"] for b in hm["bins"])
    assert "집중도" in hm["note"]
    # AI 검색 조각이 자막으로 다시 만들어졌다
    from app.services import search
    with db_session() as dbs:
        hits = search.search(dbs, "안전모 착용", [cid])
    assert hits and "안전모" in hits[0]["text"] and hits[0]["start"] == 0


@needs_ffmpeg
def test_upload_places_video_in_new_course_and_publishes(as_, sample_mp4):
    """올리기 한 번으로 새 강의 + 1차시 + 공개까지."""
    adm = as_("admin")
    uid, off, data = _upload(adm, sample_mp4)
    r = adm.post(f"/api/admin/uploads/{uid}/complete",
                 json={"title": "안전교육 1강", "new_course_title": "한 번에 만든 강의", "publish": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["course_id"] and body["lesson_id"] and body["course_status"] == "published"
    c = adm.get(f"/api/admin/courses/{body['course_id']}").json()
    assert c["title"] == "한 번에 만든 강의" and c["status"] == "published"
    assert [(l["title"], l["video_id"]) for l in c["lessons"]] == [("안전교육 1강", body["video"]["id"])]

    # 같은 강의에 두 번째 영상 → 2차시로 붙는다(차시 이름 따로)
    uid, off, data = _upload(adm, sample_mp4)
    r = adm.post(f"/api/admin/uploads/{uid}/complete",
                 json={"title": "원본2", "course_id": body["course_id"], "lesson_title": "2강 보호구"})
    assert r.status_code == 200, r.text
    c = adm.get(f"/api/admin/courses/{body['course_id']}").json()
    assert [l["title"] for l in c["lessons"]] == ["안전교육 1강", "2강 보호구"]


@needs_ffmpeg
def test_upload_placement_checks_permission_before_saving(as_, sample_mp4):
    """강의를 만들 권한이 없으면 업로드를 끝내지 않는다(파일은 남아 다시 시도할 수 있다)."""
    t = as_("teacher")
    uid, off, data = _upload(t, sample_mp4)
    r = t.post(f"/api/admin/uploads/{uid}/complete", json={"new_course_title": "몰래 만든 강의", "publish": True})
    assert r.status_code == 403
    assert t.get(f"/api/admin/uploads/{uid}").json()["status"] == "open"
    r = t.post(f"/api/admin/uploads/{uid}/complete", json={"title": "영상만"})
    assert r.status_code == 200 and r.json()["course_id"] is None
