"""Claude·GPT 어댑터를 공식 SDK 그대로 쓰되, 네트워크 대신 제공자 형식의 SSE 응답을 돌려주는 모의 전송으로 시험한다.
(실제 API 키로 호출하는 시험은 키가 생기면 tools/ai_live_check.py 로 한다)"""
import json

import anthropic
import httpx2
import openai

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.base import ChatRequest, ProviderError
from app.ai.openai_provider import OpenAIProvider


def _sse(events):
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()


ANTHROPIC_EVENTS = [
    ("message_start", {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 120, "output_tokens": 1, "cache_creation_input_tokens": 30, "cache_read_input_tokens": 800}}}),
    ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
    ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "안녕하세요, "}}),
    ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "학생!"}}),
    ("content_block_stop", {"type": "content_block_stop", "index": 0}),
    ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 9}}),
    ("message_stop", {"type": "message_stop"}),
]


async def _collect(provider, req):
    out = []
    async for ev in provider.stream(req):
        out.append(ev)
    return out


def _req(model):
    return ChatRequest(model=model, system="시스템", messages=[{"role": "user", "content": "안녕"}], max_output_tokens=500, options={}, user_ref="abc")


async def test_anthropic_adapter_streams_and_reports_usage():
    seen = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(ANTHROPIC_EVENTS))

    p = AnthropicProvider()
    p._client = anthropic.AsyncAnthropic(api_key="sk-ant-test", http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    req = _req("claude-opus-5-5")
    req.options = {"effort": "low", "fallbacks": "default"}
    evs = await _collect(p, req)
    assert "".join(e.text for e in evs if e.kind == "text") == "안녕하세요, 학생!"
    usage = [e for e in evs if e.kind == "usage"][0]
    assert usage.input_tokens == 120 and usage.output_tokens == 9
    assert usage.cache_write_tokens == 30 and usage.cache_read_tokens == 800
    body = seen["body"]
    assert body["model"] == "claude-opus-5-5" and body["max_tokens"] == 500 and body["system"] == "시스템"
    assert body["stream"] is True and body["output_config"] == {"effort": "low"} and body["fallbacks"] == "default"
    assert body["metadata"] == {"user_id": "abc"}
    assert body["cache_control"] == {"type": "ephemeral"}  # 자동 프롬프트 캐싱
    assert "server-side-fallback-2026-07-01" in seen["headers"].get("anthropic-beta", "")


async def test_anthropic_adapter_maps_errors():
    def handler(request):
        return httpx2.Response(429, json={"type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}})

    p = AnthropicProvider()
    p._client = anthropic.AsyncAnthropic(api_key="sk-ant-test", max_retries=0, http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    try:
        await _collect(p, _req("claude-opus-5-5"))
        raise AssertionError("expected ProviderError")
    except ProviderError as e:
        assert e.code == "rate_limited" and e.retryable


def _resp(status, output, usage=None):
    return {
        "id": "resp_1", "object": "response", "created_at": 0, "model": "gpt-5-mini", "status": status,
        "output": output, "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
        "usage": usage,
    }


async def test_openai_adapter_streams_and_reports_usage():
    seen = {}
    msg_done = {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": "안녕하세요!", "annotations": []}]}
    events = [
        ("response.created", {"type": "response.created", "sequence_number": 0, "response": _resp("in_progress", [])}),
        ("response.output_item.added", {"type": "response.output_item.added", "sequence_number": 1, "output_index": 0, "item": {"id": "msg_1", "type": "message", "role": "assistant", "status": "in_progress", "content": []}}),
        ("response.content_part.added", {"type": "response.content_part.added", "sequence_number": 2, "item_id": "msg_1", "output_index": 0, "content_index": 0, "part": {"type": "output_text", "text": "", "annotations": []}}),
        ("response.output_text.delta", {"type": "response.output_text.delta", "sequence_number": 3, "item_id": "msg_1", "output_index": 0, "content_index": 0, "delta": "안녕", "logprobs": []}),
        ("response.output_text.delta", {"type": "response.output_text.delta", "sequence_number": 4, "item_id": "msg_1", "output_index": 0, "content_index": 0, "delta": "하세요!", "logprobs": []}),
        ("response.completed", {"type": "response.completed", "sequence_number": 5, "response": _resp("completed", [msg_done], {"input_tokens": 33, "output_tokens": 7, "total_tokens": 40, "input_tokens_details": {"cached_tokens": 13}, "output_tokens_details": {"reasoning_tokens": 0}})}),
    ]

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["headers"] = dict(request.headers)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(events))

    p = OpenAIProvider()
    p._client = openai.AsyncOpenAI(api_key="sk-test", http_client=openai.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    evs = await _collect(p, _req("gpt-5-mini"))
    assert "".join(e.text for e in evs if e.kind == "text") == "안녕하세요!"
    usage = [e for e in evs if e.kind == "usage"][0]
    assert usage.input_tokens == 20 and usage.cache_read_tokens == 13 and usage.output_tokens == 7
    b = seen["body"]
    assert b["model"] == "gpt-5-mini" and b["store"] is False and b["instructions"] == "시스템" and b["max_output_tokens"] == 500
    assert b["safety_identifier"] == "abc" and b["stream"] is True


async def test_openai_adapter_maps_auth_error():
    def handler(request):
        return httpx2.Response(401, json={"error": {"message": "bad key", "type": "invalid_request_error", "code": "invalid_api_key"}})

    p = OpenAIProvider()
    p._client = openai.AsyncOpenAI(api_key="sk-test", max_retries=0, http_client=openai.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    try:
        await _collect(p, _req("gpt-5-mini"))
        raise AssertionError("expected ProviderError")
    except ProviderError as e:
        assert e.code == "auth" and not e.retryable


async def test_anthropic_advisor_recorded_stream():
    """실제 API 에서 녹화한 Haiku(답) + Opus(자문) 스트림. 자문 시작 감지와 자문 사용량 분리를 확인한다."""
    from pathlib import Path

    body = (Path(__file__).parent / "fixtures" / "advisor_stream.sse").read_bytes()
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["headers"] = dict(request.headers)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    p = AnthropicProvider()
    p._client = anthropic.AsyncAnthropic(api_key="sk-ant-test", http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    req = _req("claude-haiku-5-5")
    req.options = {"effort": "low", "advisor": {"model": "claude-opus-5-5", "max_uses": 1, "max_tokens": 1024}}
    evs = await _collect(p, req)
    kinds = [e.kind for e in evs]
    assert "advisor" in kinds and kinds.index("advisor") < len(kinds) - 1
    text = "".join(e.text for e in evs if e.kind == "text")
    assert len(text) > 200
    usage = [e for e in evs if e.kind == "usage"][0]
    assert usage.output_tokens > 0
    assert len(usage.advisor_usage) == 1 and usage.advisor_usage[0]["model"].startswith("claude-opus-5-5")
    assert usage.advisor_usage[0]["input_tokens"] > 1000 and usage.advisor_usage[0]["output_tokens"] > 0
    tool = seen["body"]["tools"][0]
    assert tool == {"type": "advisor_20260301", "name": "advisor", "model": "claude-opus-5-5", "max_uses": 1, "max_tokens": 1024}
    assert "advisor-tool-2026-03-01" in seen["headers"].get("anthropic-beta", "")


async def test_advisor_not_sent_for_invalid_pair():
    from app.ai.anthropic_provider import advisor_allowed

    assert advisor_allowed("claude-haiku-5-5", "claude-opus-5-5")
    assert not advisor_allowed("claude-opus-5-5", "claude-haiku-5-5")  # 자문 모델이 더 약하면 400 이므로 보내지 않는다
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(ANTHROPIC_EVENTS))

    p = AnthropicProvider()
    p._client = anthropic.AsyncAnthropic(api_key="sk-ant-test", http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)))
    req = _req("claude-opus-5-5")
    req.options = {"advisor": {"model": "claude-haiku-5-5"}}
    await _collect(p, req)
    assert "tools" not in seen["body"]
