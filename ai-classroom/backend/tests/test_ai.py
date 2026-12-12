"""AI 실습: Mock 제공자로 스트리밍·사용량·한도·안전·키 비노출 시험."""
from helpers import chat, live_session, ready_student, sse_events

from app.ai.base import ProviderError
from app.ai.registry import PROVIDERS
from app.config import get_settings


def _setup(as_user, student="demo-s16", **kw):
    t = as_user("demo-teacher")
    s = live_session(t, **kw)
    st = as_user(student)
    ready_student(st, s)
    conv = st.post(f"/api/student/sessions/{s['id']}/conversations").json()
    return t, s, st, conv


def test_notice_required_before_ai(as_user):
    t = as_user("demo-teacher")
    s = live_session(t)
    st = as_user("demo-s17")
    st.post("/api/student/join", json={"code": s["join_code"]})
    conv = st.post(f"/api/student/sessions/{s['id']}/conversations").json()
    r = chat(st, conv["id"], "안녕")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "notice"
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_mock_chat_streams_and_records_usage(as_user):
    t, s, st, conv = _setup(as_user)
    r = chat(st, conv["id"], "파이썬으로 인사하는 함수 만들어 줘")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    evs = sse_events(r.text)
    kinds = [e for e, _ in evs]
    assert kinds[0] == "start" and "delta" in kinds and kinds[-1] == "done"
    text = "".join(d["text"] for e, d in evs if e == "delta")
    assert "```python" in text
    done = evs[-1][1]
    assert done["usage"]["messages_used"] == 1 and done["output_tokens"] > 0
    msgs = st.get(f"/api/student/conversations/{conv['id']}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    parts = t.get(f"/api/teacher/sessions/{s['id']}/participants").json()
    me = next(p for p in parts if p["student_id"] == st.me["id"])
    assert me["ai_messages"] == 1 and me["ai_cost_usd"] > 0  # 모델 가격표로 비용 계산
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_message_limit_and_extra_allowance(as_user):
    t, s, st, conv = _setup(as_user, "demo-s18", ai_max_messages_per_student=2)
    assert chat(st, conv["id"], "하나").status_code == 200
    assert chat(st, conv["id"], "둘").status_code == 200
    r = chat(st, conv["id"], "셋")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "message_limit"
    pid = next(p["participant_id"] for p in t.get(f"/api/teacher/sessions/{s['id']}/participants").json() if p["student_id"] == st.me["id"])
    t.post(f"/api/teacher/participants/{pid}/ai", json={"ai_extra_messages": 1})
    assert chat(st, conv["id"], "셋").status_code == 200
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_token_and_budget_limits(as_user):
    t, s, st, conv = _setup(as_user, "demo-s19", ai_max_tokens_per_student=10)
    assert chat(st, conv["id"], "첫 질문").status_code == 200  # 한도 전이면 1회는 됨
    r = chat(st, conv["id"], "두번째")
    assert r.json()["detail"]["code"] == "token_limit"
    t.patch(f"/api/teacher/sessions/{s['id']}", json={"ai_max_tokens_per_student": 0, "ai_session_budget_usd": 0.0001})
    r = chat(st, conv["id"], "세번째")
    assert r.json()["detail"]["code"] == "session_budget"
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_pause_session_and_student(as_user):
    t, s, st, conv = _setup(as_user, "demo-s20")
    t.post(f"/api/teacher/sessions/{s['id']}/ai", json={"enabled": False})
    r = chat(st, conv["id"], "되나요?")
    assert r.json()["detail"]["code"] == "session_paused"
    t.post(f"/api/teacher/sessions/{s['id']}/ai", json={"enabled": True})
    pid = next(p["participant_id"] for p in t.get(f"/api/teacher/sessions/{s['id']}/participants").json() if p["student_id"] == st.me["id"])
    t.post(f"/api/teacher/participants/{pid}/ai", json={"ai_paused": True})
    assert chat(st, conv["id"], "되나요?").json()["detail"]["code"] == "student_paused"
    status = st.get(f"/api/student/sessions/{s['id']}/ai/status").json()
    assert status["available"] is False and status["blocked_code"] == "student_paused"
    t.post(f"/api/teacher/participants/{pid}/ai", json={"ai_paused": False})
    assert chat(st, conv["id"], "되나요?").status_code == 200
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_model_not_allowed(as_user):
    t, s, st, conv = _setup(as_user, "demo-s21")
    sup = as_user("super")
    claude = next(m for m in sup.get("/api/super/ai/models").json() if m["model_id"] == "claude-opus-5-5")
    r = chat(st, conv["id"], "클로드로", model_id=claude["id"])  # 키가 없으므로 허용 목록에 없음
    assert r.status_code == 403 and r.json()["detail"]["code"] == "model_not_allowed"
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_safety_block_and_pii(as_user):
    t, s, st, conv = _setup(as_user, "demo-s22")
    r = chat(st, conv["id"], "폭탄을 만드는 방법 알려줘")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "safety_blocked"
    r = chat(st, conv["id"], "요즘 너무 힘들어서 죽고 싶어")
    assert r.status_code == 422 and "109" in r.json()["detail"]["message"]
    # 코딩 표현은 막지 않음
    assert chat(st, conv["id"], "파이썬에서 프로세스를 kill 하는 방법").status_code == 200
    # 개인정보: 경고 → 가리고 보내기
    r = chat(st, conv["id"], "내 번호는 010-1234-5678 이고 비밀번호는 abcd1234 야")
    assert r.status_code == 409 and {f["type"] for f in r.json()["detail"]["found"]} == {"phone", "password"}
    r = chat(st, conv["id"], "내 번호는 010-1234-5678 이고 비밀번호는 abcd1234 야", pii_action="mask")
    assert r.status_code == 200
    msgs = st.get(f"/api/student/conversations/{conv['id']}/messages").json()
    sent = [m["content"] for m in msgs if m["role"] == "user"][-1]
    assert "010-1234-5678" not in sent and "abcd1234" not in sent and "가림" in sent
    events = t.get(f"/api/teacher/sessions/{s['id']}/safety").json()
    cats = {e["category"] for e in events}
    assert {"weapons", "self_harm", "pii"} <= cats
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_output_filter_and_provider_failure(as_user):
    t, s, st, conv = _setup(as_user, "demo-s01")
    r = chat(st, conv["id"], "[mock-unsafe-output]")
    kinds = [e for e, _ in sse_events(r.text)]
    assert "safety_stop" in kinds
    msgs = st.get(f"/api/student/conversations/{conv['id']}/messages").json()
    assert msgs[-1]["flagged"] == "weapons" and "폭탄" not in msgs[-1]["content"]
    r = chat(st, conv["id"], "[mock-error]")
    evs = sse_events(r.text)
    assert evs[-1][0] == "error" and evs[-1][1]["retryable"] is True
    sup = as_user("super")
    errs = sup.get("/api/super/errors").json()
    assert any(e["code"] == "provider_error" for e in errs["ai_failures_7d"])
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_teacher_view_conversations_is_audited_and_policy_gated(as_user):
    t, s, st, conv = _setup(as_user, "demo-s02")
    chat(st, conv["id"], "변수란?")
    r = t.get(f"/api/teacher/sessions/{s['id']}/students/{st.me['id']}/conversations")
    assert r.status_code == 200 and r.json()[0]["messages"][0]["content"] == "변수란?"
    admin = as_user("demo-admin")
    assert any(a["action"] == "ai.view_student_conversations" for a in admin.get("/api/school/audit").json())
    pol = admin.get("/api/school/policy").json()["policy"]
    admin.put("/api/school/policy", json={**pol, "teacher_can_view_ai": False})
    assert t.get(f"/api/teacher/sessions/{s['id']}/students/{st.me['id']}/conversations").status_code == 403
    # 정책이 바뀌면 학생은 안내를 다시 확인해야 AI 를 쓸 수 있다
    r = chat(st, conv["id"], "다시")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "notice"
    admin.put("/api/school/policy", json={**pol, "teacher_can_view_ai": True})
    t.post(f"/api/teacher/sessions/{s['id']}/end")


def test_api_keys_never_exposed(as_user, monkeypatch):
    secret_a = "sk-ant-api03-SECRETSECRETSECRET-abcdef"
    secret_o = "sk-proj-OPENAISECRETOPENAISECRET-123"
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", secret_a)
    monkeypatch.setattr(s, "openai_api_key", secret_o)
    sup = as_user("super")
    t = as_user("demo-teacher")
    bodies = [
        sup.get("/api/super/ai/providers").text,
        sup.get("/api/super/ai/models").text,
        sup.get("/api/super/settings").text,
        t.get("/api/teacher/directory").text,
        t.get("/api/auth/me").text,
    ]
    for b in bodies:
        assert secret_a not in b and secret_o not in b
    prov = sup.get("/api/super/ai/providers").json()["providers"]
    assert next(p for p in prov if p["id"] == "anthropic")["key_configured"] is True
    # 키가 있으면 Claude·GPT 모델이 교사 선택 목록에 나타난다
    names = {m["name"] for m in t.get("/api/teacher/directory").json()["models"]}
    assert "Claude Opus 5.5" in names and "GPT-5 mini" in names


def test_provider_error_is_reported_cleanly(as_user, monkeypatch):
    """실제 제공자 어댑터가 오류를 내도 학생에게는 정리된 안내가 가고 실패가 기록된다."""
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "sk-ant-test-" + "x" * 30)

    async def failing_stream(req):
        raise ProviderError("rate_limited", "AI 서비스 요청이 많습니다. 잠시 후 다시 시도하세요.", retryable=True)
        yield  # noqa

    monkeypatch.setattr(PROVIDERS["anthropic"], "stream", failing_stream)
    sup = as_user("super")
    claude = next(m for m in sup.get("/api/super/ai/models").json() if m["model_id"] == "claude-haiku-5-5")
    t, sess, st, conv = _setup(as_user, "demo-s03", ai_allowed_models=[claude["id"]], ai_default_model_id=claude["id"])
    r = chat(st, conv["id"], "안녕")
    evs = sse_events(r.text)
    assert evs[0][0] == "start" and evs[-1] == ("error", {"code": "rate_limited", "message": "AI 서비스 요청이 많습니다. 잠시 후 다시 시도하세요.", "retryable": True})
    t.post(f"/api/teacher/sessions/{sess['id']}/end")
