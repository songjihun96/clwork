"""실제 API 키로 Claude·GPT 어댑터를 한 번씩 호출해 본다(키가 생겼을 때 운영 전 점검용).

    ANTHROPIC_API_KEY=... OPENAI_API_KEY=... .venv/Scripts/python tools/ai_live_check.py

짧은 질문 1건씩만 보내므로 비용은 매우 적다(수 원 이하). 키가 없는 제공자는 건너뛴다.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.base import ChatRequest, ProviderError  # noqa: E402
from app.ai.registry import PROVIDERS  # noqa: E402
from app.ai.safety import build_system_prompt  # noqa: E402
from app.seed import MODELS  # noqa: E402


async def main() -> int:
    bad = 0
    for prov, model_id, name, *_rest in MODELS:
        if prov == "mock":
            continue
        opts = _rest[-2]
        p = PROVIDERS[prov]
        if not p.available():
            print(f"건너뜀 {name}: {prov} 키 없음")
            continue
        req = ChatRequest(model=model_id, system=build_system_prompt(None), messages=[{"role": "user", "content": "파이썬 print 함수를 한 문장으로 설명해 줘."}], max_output_tokens=200, options=opts, user_ref="live-check")
        text, usage = "", None
        try:
            async for ev in p.stream(req):
                if ev.kind == "text":
                    text += ev.text
                elif ev.kind == "usage":
                    usage = (ev.input_tokens, ev.output_tokens)
            print(f"성공 {name}: 토큰 {usage} — {text[:80]!r}")
        except ProviderError as e:
            bad += 1
            print(f"실패 {name}: {e.code} {e.message}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
