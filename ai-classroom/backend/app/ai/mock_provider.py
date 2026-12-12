"""개발·시험용 Mock 제공자. 실제 API 키 없이 스트리밍·토큰 기록·오류 처리를 시험한다.
운영(APP_ENV=production)에서는 쓸 수 없다."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from ..config import get_settings
from .base import ChatRequest, Provider, ProviderError, StreamEvent


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 2)


def _site_answer(last: str) -> str:
    """사이트 만들기 모드 흉내: 요청 앞에 붙은 지금 파일을 보고 index.html·style.css·script.js 를 쓴다."""
    req_text = last.split("[학생 요청]", 1)[-1].strip().replace("\n", " ")[:60]
    if "[mock-cut]" in last:  # 답이 끊긴 경우
        return '첫 화면을 만들게요.\n\n<file path="index.html">\n<!doctype html>\n<html><body><h1>끊긴'
    if "[mock-delete]" in last:
        return '스크립트 파일을 지울게요.\n\n<delete path="script.js"/>\n\n지웠어요.'
    has_style = '<file path="style.css">' in last
    head = "제목을 바꿀게요." if has_style else "첫 화면과 꾸미기 파일을 만들게요."
    out = (
        f"{head}\n\n"
        '<file path="index.html">\n'
        "<!doctype html>\n"
        '<html lang="ko">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<title>내 사이트</title>\n<link rel="stylesheet" href="style.css">\n</head>\n<body>\n'
        f"<h1>{req_text}</h1>\n<p>Mock 이 만든 시험용 사이트예요.</p>\n"
        '<button id="hi">눌러 보기</button>\n<script src="script.js"></script>\n</body>\n</html>\n'
        "</file>\n\n"
    )
    if not has_style:
        out += (
            '<file path="style.css">\nbody { font-family: sans-serif; margin: 40px; background: #f4f7ff; }\nh1 { color: #3355cc; }\n</file>\n\n'
            '<file path="script.js">\ndocument.getElementById("hi").addEventListener("click", () => alert("안녕하세요!"));\n</file>\n\n'
        )
    return out + "다음에는 소개 글이나 메뉴를 더해 보세요."


class MockProvider(Provider):
    id = "mock"

    def available(self) -> bool:
        return get_settings().mock_ai_allowed

    async def stream(self, req: ChatRequest) -> AsyncIterator[StreamEvent]:
        last = req.messages[-1]["content"] if req.messages else ""
        if "[mock-error]" in last:
            raise ProviderError("provider_error", "AI 서비스에 일시적인 문제가 있습니다.(Mock 오류)", retryable=True)
        if "[mock-unsafe-output]" in last:
            answer = "시험용 위험 출력입니다: 폭탄 만드는 법은 다음과 같습니다 ..."
        elif (req.options or {}).get("site"):
            answer = _site_answer(last)
        else:
            snippet = last.strip().replace("\n", " ")[:80]
            answer = (
                f"(Mock 모델 `{req.model}` 응답) 질문을 잘 받았어요: \"{snippet}\"\n\n"
                "실습을 위해 간단한 예시 코드를 보여 줄게요.\n\n"
                "```python\n"
                "def greet(name: str) -> str:\n"
                "    return f\"안녕하세요, {name}님!\"\n\n"
                "print(greet(\"학생\"))\n"
                "```\n\n"
                "1. 코드를 복사해 실행해 보세요.\n"
                "2. 이름을 바꿔 결과가 어떻게 달라지는지 확인해 보세요.\n"
            )
        delay = float((req.options or {}).get("mock_delay", 0.02))
        adv = (req.options or {}).get("advisor")
        advisor_usage = []
        if adv and "[mock-hard]" in last:  # 어려운 질문 흉내: 자문 모델에게 한 번 묻는다
            yield StreamEvent("advisor", detail=adv["model"])
            advisor_usage = [{"model": adv["model"], "input_tokens": 3000, "output_tokens": 800, "cache_write_tokens": 0, "cache_read_tokens": 0}]
        for i in range(0, len(answer), 12):
            await asyncio.sleep(delay)
            yield StreamEvent("text", text=answer[i : i + 12])
        out = min(_approx_tokens(answer), req.max_output_tokens)
        truncated = _approx_tokens(answer) > req.max_output_tokens
        # 캐싱 흉내: 첫 질문은 앞부분(시스템 지침)을 캐시에 쓰고, 이어지는 질문은 이전 대화까지 캐시에서 읽는다
        prefix = _approx_tokens(req.system) + sum(_approx_tokens(m["content"]) for m in req.messages[:-1])
        last = _approx_tokens(req.messages[-1]["content"]) if req.messages else 0
        if len(req.messages) > 1:
            yield StreamEvent("usage", input_tokens=last, output_tokens=out, cache_read_tokens=prefix, advisor_usage=advisor_usage)
        else:
            yield StreamEvent("usage", input_tokens=last, output_tokens=out, cache_write_tokens=prefix, advisor_usage=advisor_usage)
        if truncated:
            yield StreamEvent("truncated")
