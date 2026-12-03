"""채팅으로 사이트 만들기: 파일 해석·저장·대화 기록 압축·직접 고치기·배포·접근 제한."""
from helpers import chat, live_session, ready_student, sse_events

from app.ai import site_builder as sb
from app.services.deploy_service import drain_queue
from test_deploy import preview


# ── 해석(단위) ──


def test_parse_written_deleted_unfinished_and_bad_paths():
    ans = (
        "만들게요.\n<file path=\"index.html\">\n<h1>안녕</h1>\n</file>\n"
        "<file path=\"../evil.js\">x</file>\n<file path=\"run.exe\">x</file>\n"
        "<file path=\"style.css\">\n```css\nbody{color:red}\n```\n</file>\n"
        "<delete path=\"old.js\"/>\n<file path=\"script.js\">\nconsole.log("
    )
    ch = sb.parse_answer(ans)
    assert set(ch.written) == {"index.html", "style.css"}
    assert ch.written["style.css"] == "body{color:red}\n"  # 코드 블록 감싼 것은 벗긴다
    assert ch.deleted == ["old.js"] and ch.unfinished == ["script.js"] and len(ch.errors) == 2
    compact = sb.compact_answer(ans)
    assert "<h1>" not in compact and "파일 저장: `index.html`" in compact and "파일 삭제: `old.js`" in compact
    assert "저장하지 못했어요" in compact and "console.log" not in compact


def test_apply_limits():
    big = sb.SiteChanges(written={"index.html": "x" * (sb.SITE_MAX_FILE_CHARS + 1)})
    files, errors = sb.apply_changes({}, big)
    assert files == {} and errors
    many = sb.SiteChanges(written={f"p{i}.html": "x" for i in range(sb.SITE_MAX_FILES + 2)})
    files, errors = sb.apply_changes({}, many)
    assert len(files) == sb.SITE_MAX_FILES and errors


def test_request_text_has_files_and_student_text():
    t = sb.request_text({"index.html": "<h1>hi</h1>"}, "제목 바꿔 줘")
    assert '<file path="index.html">' in t and t.endswith("[학생 요청]\n제목 바꿔 줘")
    assert "아직 파일이 없습니다" in sb.request_text({}, "만들어 줘")


# ── 흐름 ──


def _setup(as_user, student="demo-s20"):
    t = as_user("demo-teacher")
    s = live_session(t)
    st = as_user(student)
    ready_student(st, s)
    p = st.post(f"/api/student/sessions/{s['id']}/projects", json={"title": "우리 반 소개"}).json()
    assert p["tool"] == "ai_chat"
    b = st.post(f"/api/student/projects/{p['id']}/builder").json()
    return t, s, st, p, b["conversation_id"]


def test_chat_builds_site_saves_files_and_deploys(as_user):
    t, s, st, p, cid = _setup(as_user)
    # 같은 대화를 다시 열면 같은 대화
    assert st.post(f"/api/student/projects/{p['id']}/builder").json()["conversation_id"] == cid
    # 사이트 대화는 일반 대화 목록에 나오지 않는다
    assert all(c["id"] != cid for c in st.get(f"/api/student/sessions/{s['id']}/conversations").json())

    r = chat(st, cid, "우리 반 소개 사이트")
    assert r.status_code == 200, r.text
    evs = sse_events(r.text)
    upd = next(d for e, d in evs if e == "site_update")
    assert upd["written"] == ["index.html", "script.js", "style.css"] and not upd["errors"]
    files = st.get(f"/api/student/projects/{p['id']}/site-files").json()["files"]
    assert "우리 반 소개 사이트" in files["index.html"] and "color" in files["style.css"]
    # 대화 기록엔 파일 본문 대신 짧은 표시
    msgs = st.get(f"/api/student/conversations/{cid}/messages").json()
    assert msgs[0]["content"] == "우리 반 소개 사이트"  # 지금 파일은 기록에 넣지 않는다
    assert "<!doctype" not in msgs[1]["content"] and "파일 저장: `index.html`" in msgs[1]["content"]

    # 두 번째 요청: 지금 파일이 AI 에게 전달된다(Mock 은 style.css 가 있으면 index.html 만 고침)
    upd2 = next(d for e, d in sse_events(chat(st, cid, "제목을 바꿔 줘").text) if e == "site_update")
    assert upd2["written"] == ["index.html"] and upd2["files"] == ["index.html", "script.js", "style.css"]
    # 지우기
    upd3 = next(d for e, d in sse_events(chat(st, cid, "[mock-delete]").text) if e == "site_update")
    assert upd3["deleted"] == ["script.js"] and "script.js" not in upd3["files"]
    # 끊긴 답은 저장하지 않고 안내
    upd4 = next(d for e, d in sse_events(chat(st, cid, "[mock-cut]").text) if e == "site_update")
    assert upd4["written"] == [] and upd4["errors"]
    assert "끊긴" not in st.get(f"/api/student/projects/{p['id']}/site-files").json()["files"]["index.html"]

    # 직접 고치기
    r = st.put(f"/api/student/projects/{p['id']}/site-files", json={"path": "index.html", "content": "<h1>직접 고친 사이트</h1>"})
    assert r.status_code == 200
    assert st.put(f"/api/student/projects/{p['id']}/site-files", json={"path": "../x.html", "content": "x"}).status_code == 422
    assert st.put(f"/api/student/projects/{p['id']}/site-files", json={"path": "style.css", "content": None}).json()["files"] == {"index.html": "<h1>직접 고친 사이트</h1>"}

    # 배포(올리기 없이)
    r = st.post(f"/api/student/projects/{p['id']}/deploy-site")
    assert r.status_code == 200, r.text
    t.portal.call(drain_queue)
    proj = next(x for x in st.get(f"/api/student/sessions/{s['id']}/projects").json()["projects"] if x["id"] == p["id"])
    assert proj["status"] == "live" and proj["site_file_count"] == 1
    assert "직접 고친 사이트" in preview(proj["url"]).text
    # 사용량은 일반 AI 질문처럼 기록·한도 적용
    parts = t.get(f"/api/teacher/sessions/{s['id']}/participants").json()
    me = next(x for x in parts if x["student_id"] == st.me["id"])
    assert me["ai_messages"] == 4
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_site_secrets_blocked_and_no_index(as_user):
    t, s, st, p, cid = _setup(as_user, "demo-s21")
    r = st.post(f"/api/student/projects/{p['id']}/deploy-site")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_site"
    st.put(f"/api/student/projects/{p['id']}/site-files", json={"path": "index.html", "content": "<script>const k='sk-ant-api03-" + "a" * 90 + "'</script>"})
    r = st.post(f"/api/student/projects/{p['id']}/deploy-site")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_upload"
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_other_student_cannot_use_builder(as_user):
    t, s, st, p, cid = _setup(as_user, "demo-s22")
    other = as_user("demo-s23")
    ready_student(other, s)
    assert other.post(f"/api/student/projects/{p['id']}/builder").status_code == 404
    assert other.get(f"/api/student/projects/{p['id']}/site-files").status_code == 404
    assert other.put(f"/api/student/projects/{p['id']}/site-files", json={"path": "index.html", "content": "x"}).status_code == 404
    assert other.post(f"/api/student/projects/{p['id']}/deploy-site").status_code == 404
    assert chat(other, cid, "남의 대화").status_code == 404
    t.post(f"/api/teacher/sessions/{s['id']}/end")
