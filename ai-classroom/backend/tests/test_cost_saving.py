"""비용 절감: 가장 저렴한 모델을 기본으로, 프롬프트 캐시 토큰을 따로 싸게 계산, 대화 자르기가 캐시를 깨지 않는지."""
from decimal import Decimal

from helpers import chat, live_session, ready_student, sse_events

from app.ai.base import StreamEvent
from app.ai.registry import PROVIDERS
from app.config import get_settings
from app.models import AIModel
from app.services.ai_service import cost_of


def test_cost_with_cache_prices():
    opus = AIModel(input_price_per_mtok=Decimal("4"), output_price_per_mtok=Decimal("20"), cache_write_price_per_mtok=Decimal("5"), cache_read_price_per_mtok=Decimal("0.2"))
    # 입력 1,000 + 캐시 쓰기 2,000 + 캐시 읽기 100,000 + 출력 500
    assert cost_of(opus, 1000, 500, 2000, 100000) == (Decimal(1000) * 4 + Decimal(2000) * 5 + Decimal(100000) * Decimal("0.2") + Decimal(500) * 20) / 1_000_000
    # 캐시 단가가 비어 있으면 쓰기 1.25배·읽기 0.1배
    haiku = AIModel(input_price_per_mtok=Decimal("0.1"), output_price_per_mtok=Decimal("0.5"))
    assert cost_of(haiku, 0, 0, 1_000_000, 1_000_000) == Decimal("0.125") + Decimal("0.01")


def test_cheapest_model_is_default_and_cache_is_recorded(as_user, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "sk-ant-test-" + "x" * 30)
    monkeypatch.setattr(s, "openai_api_key", "sk-test-" + "x" * 30)
    calls = []

    async def fake_stream(req):
        calls.append(req)
        yield StreamEvent("text", text="안녕하세요")
        yield StreamEvent("usage", input_tokens=50, output_tokens=10, cache_write_tokens=0 if len(req.messages) == 1 else 40, cache_read_tokens=600 if len(req.messages) > 1 else 0)

    monkeypatch.setattr(PROVIDERS["anthropic"], "stream", fake_stream)
    t = as_user("demo-teacher")
    sess = live_session(t)  # 기본 모델·허용 모델을 정하지 않음
    st = as_user("demo-s06")
    ready_student(st, sess)
    status = st.get(f"/api/student/sessions/{sess['id']}/ai/status").json()
    names = {m["id"]: m["name"] for m in status["models"]}
    assert names[status["default_model_id"]] == "Claude Haiku 5.5"  # 허용 모델 중 가장 저렴
    conv = st.post(f"/api/student/sessions/{sess['id']}/conversations").json()
    assert chat(st, conv["id"], "첫 질문").status_code == 200
    r = chat(st, conv["id"], "두 번째 질문")
    done = [d for e, d in sse_events(r.text) if e == "done"][0]
    assert calls[-1].model == "claude-haiku-5-5" and done["cache_read_tokens"] == 600
    sup = as_user("super")
    u = sup.get("/api/super/usage").json()
    assert u["cache_read_tokens"] >= 600 and u["cache_saved_usd"] > 0
    # 학생 토큰 한도에는 캐시 입력도 포함된다(50+10 + 50+40+600+10)
    parts = t.get(f"/api/teacher/sessions/{sess['id']}/participants").json()
    assert next(p for p in parts if p["student_id"] == st.me["id"])["ai_tokens"] == 760
    # 교사가 기본 모델을 정하면 그것을 쓴다
    sonnet = next(i for i, n in names.items() if n == "Claude Sonnet 5.5")
    t.patch(f"/api/teacher/sessions/{sess['id']}", json={"ai_default_model_id": sonnet})
    chat(st, conv["id"], "세 번째")
    assert calls[-1].model == "claude-sonnet-5-5"
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_malformed_key_is_treated_as_missing(as_user, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "여기에_복사한_sk-키")
    monkeypatch.setattr(s, "anthropic_api_key", "sk-ant-api03-" + "x" * 40)
    sup = as_user("super")
    prov = {p["id"]: p for p in sup.get("/api/super/ai/providers").json()["providers"]}
    assert prov["openai"]["key_status"] == "invalid" and prov["openai"]["key_configured"] is False
    assert prov["anthropic"]["key_status"] == "ok"
    t = as_user("demo-teacher")
    names = {m["name"] for m in t.get("/api/teacher/directory").json()["models"]}
    assert "GPT-5 mini" not in names and "Claude Haiku 5.5" in names


def test_history_trim_keeps_prefix_stable(as_user):
    """대화가 길어져도 앞부분은 10개 단위로만 잘려, 이어지는 질문에서 같은 앞부분(캐시)이 유지된다."""
    from app import db as db_module
    from app.models import AIConversation, AIMessage
    from app.services.ai_service import HISTORY_MAX_MESSAGES, _history

    t = as_user("demo-teacher")
    sess = live_session(t)
    st = as_user("demo-s07")
    ready_student(st, sess)
    conv = st.post(f"/api/student/sessions/{sess['id']}/conversations").json()

    async def add(n, start):
        async with db_module.SessionLocal() as db:
            for i in range(start, start + n):
                db.add(AIMessage(conversation_id=conv["id"], role="user" if i % 2 == 0 else "assistant", content=f"메시지 {i}"))
            await db.commit()

    async def hist():
        async with db_module.SessionLocal() as db:
            return await _history(db, conv["id"])

    t.portal.call(add, HISTORY_MAX_MESSAGES + 2, 0)
    firsts = []
    for k in range(4):
        h = t.portal.call(hist)
        assert len(h) <= HISTORY_MAX_MESSAGES and h[0]["role"] == "user"
        firsts.append(h[0]["content"])
        t.portal.call(add, 2, HISTORY_MAX_MESSAGES + 2 + k * 2)
    # 4번 연속 질문(메시지 8개 추가) 동안 앞부분 시작점이 한 번 이하로만 바뀐다
    assert len(set(firsts)) <= 2
    _ = AIConversation
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_advisor_usage_recorded_separately(as_user):
    """어려운 질문에서 자문 모델을 쓰면: 학생 화면에 안내, 질문 수는 1, 자문분은 자문 모델 단가로 따로 기록."""
    sup = as_user("super")
    models = {m["model_id"]: m for m in sup.get("/api/super/ai/models").json()}
    t = as_user("demo-teacher")
    # 자문 모델은 Opus·Sonnet 5.5 만
    r = t.post("/api/teacher/sessions", json={"title": "x", "ai_advisor_model_id": models["claude-haiku-5-5"]["id"]})
    assert r.status_code == 400
    sess = live_session(t, ai_advisor_model_id=models["claude-opus-5-5"]["id"])
    assert sess["settings"]["ai_advisor_model_id"] == models["claude-opus-5-5"]["id"]
    st = as_user("demo-s08")
    ready_student(st, sess)
    conv = st.post(f"/api/student/sessions/{sess['id']}/conversations").json()
    # 키가 없어 Opus 를 못 쓰면 자문은 꺼진다(답은 정상)
    evs = sse_events(chat(st, conv["id"], "[mock-hard] 어려운 질문").text)
    assert "advisor" not in [e for e, _ in evs] and evs[-1][0] == "done"


def test_advisor_with_key(as_user, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "sk-ant-test-" + "x" * 30)
    sup = as_user("super")
    models = {m["model_id"]: m for m in sup.get("/api/super/ai/models").json()}
    t = as_user("demo-teacher")
    mock_id = models["mock-tutor"]["id"]
    sess = live_session(t, ai_allowed_models=[mock_id], ai_default_model_id=mock_id, ai_advisor_model_id=models["claude-opus-5-5"]["id"])
    st = as_user("demo-s09")
    ready_student(st, sess)
    conv = st.post(f"/api/student/sessions/{sess['id']}/conversations").json()
    evs = sse_events(chat(st, conv["id"], "[mock-hard] 재귀가 왜 멈추지 않죠?").text)
    adv = [d for e, d in evs if e == "advisor"]
    assert adv and "Claude Opus 5.5" in adv[0]["message"]
    done = [d for e, d in evs if e == "done"][0]
    assert done["usage"]["messages_used"] == 1  # 자문은 질문 수에 세지 않는다
    assert chat(st, conv["id"], "쉬운 질문").status_code == 200  # 자문 없음
    parts = t.get(f"/api/teacher/sessions/{sess['id']}/participants").json()
    me = next(p for p in parts if p["student_id"] == st.me["id"])
    assert me["ai_messages"] == 2
    # 자문분(입력 3000·출력 800)이 Opus 단가로 들어가 있어야 한다: 3000×4 + 800×20 = 28,000 / 100만 = 0.028달러
    assert me["ai_cost_usd"] >= 0.028
    u = sup.get("/api/super/usage").json()
    assert any(r["model"] == "claude-opus-5-5" and r["output_tokens"] >= 800 for r in u["by_model"])
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_truncated_answer_notice(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t, ai_max_output_tokens=64)
    st = as_user("demo-s10")
    ready_student(st, sess)
    conv = st.post(f"/api/student/sessions/{sess['id']}/conversations").json()
    evs = sse_events(chat(st, conv["id"], "길게 설명해 줘").text)
    assert any(e == "notice" and "끊겼" in d["message"] for e, d in evs)
    t.post(f"/api/teacher/sessions/{sess['id']}/end")
