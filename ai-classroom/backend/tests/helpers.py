import json


def make_session(teacher, **kw):
    body = {"title": kw.pop("title", "AI 실습 1차시"), "class_id": kw.pop("class_id", 1), **kw}
    r = teacher.post("/api/teacher/sessions", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def start_session(teacher, sid):
    r = teacher.post(f"/api/teacher/sessions/{sid}/start")
    assert r.status_code == 200, r.text
    return r.json()


def live_session(teacher, **kw):
    s = make_session(teacher, **kw)
    return start_session(teacher, s["id"])


def join(student, code, expect=200):
    r = student.post("/api/student/join", json={"code": code})
    assert r.status_code == expect, r.text
    return r.json()


def ready_student(student, sess):
    join(student, sess["join_code"])
    r = student.post(f"/api/student/sessions/{sess['id']}/ack-notice")
    assert r.status_code == 200, r.text


def sse_events(resp_text: str) -> list[tuple[str, dict]]:
    out = []
    for block in resp_text.strip().split("\n\n"):
        ev, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if ev:
            out.append((ev, data))
    return out


def chat(student, cid, text, **kw):
    r = student.post(f"/api/student/conversations/{cid}/chat", json={"text": text, **kw})
    return r


def recv_until(ws, type_, limit=30):
    for _ in range(limit):
        m = ws.receive_json()
        if m.get("type") == type_:
            return m
    raise AssertionError(f"{type_} not received")
