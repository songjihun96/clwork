"""운영실 Adapter. 운영실에 Guardian 창구가 아직 없으므로 기본은 mock 이다.

- DisabledAdapter: 아무것도 보내지 않음(skipped)
- MockOpsRoomAdapter: 메모리에 받은 이벤트를 모아 두고 계약 검증만 함(개발·시험)
- HttpOpsRoomAdapter: 계약대로 서명해서 POST /api/event/ai 로 보냄(운영실 창구가 생기면 켬)
"""
from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass
from typing import ClassVar, Protocol

import httpx
from pydantic import TypeAdapter, ValidationError

from ..config import get_settings
from ..security import sign_request
from .contract import DeliveryAck, Envelope

EVENT_PATH = "/api/event/ai"
_envelope = TypeAdapter(Envelope)


@dataclass
class DeliveryResult:
    status: str  # sent / failed / skipped
    ops_ref: str = ""
    error: str = ""
    retryable: bool = False


class OpsRoomAdapter(Protocol):
    mode: str

    async def deliver(self, envelope: dict) -> DeliveryResult: ...

    async def health(self) -> dict: ...


def signed_headers(token: str, secret: str, method: str, path: str, body: bytes) -> dict[str, str]:
    ts = str(int(time.time()))
    nonce = secrets.token_hex(16)
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Guardian-Timestamp": ts,
        "X-Guardian-Nonce": nonce,
        "X-Guardian-Signature": sign_request(secret, ts, nonce, method, path, body),
        "X-Guardian-Contract": "1",
    }


def encode(envelope: dict) -> bytes:
    _envelope.validate_python(envelope)  # 보내기 전에 계약 검증
    return json.dumps(envelope, ensure_ascii=False, separators=(",", ":"), default=str).encode()


class DisabledAdapter:
    mode = "disabled"

    async def deliver(self, envelope: dict) -> DeliveryResult:
        return DeliveryResult("skipped", error="운영실 연동이 꺼져 있습니다")

    async def health(self) -> dict:
        return {"mode": self.mode, "ok": True, "detail": "꺼짐"}


class MockOpsRoomAdapter:
    """받은 이벤트를 메모리에 쌓는다. 시험에서 received 를 확인한다."""
    mode = "mock"
    received: ClassVar[list[dict]] = []
    fail_next: ClassVar[int] = 0  # 시험용: 다음 N번은 실패

    async def deliver(self, envelope: dict) -> DeliveryResult:
        try:
            encode(envelope)
        except ValidationError as e:
            return DeliveryResult("failed", error=f"계약 위반: {e.errors()[0]['msg']}"[:500])
        if MockOpsRoomAdapter.fail_next > 0:
            MockOpsRoomAdapter.fail_next -= 1
            return DeliveryResult("failed", error="mock: 일부러 실패", retryable=True)
        MockOpsRoomAdapter.received.append(envelope)
        return DeliveryResult("sent", ops_ref=f"mock-{len(MockOpsRoomAdapter.received)}")

    async def health(self) -> dict:
        return {"mode": self.mode, "ok": True,
                "detail": "모의 운영실 — 계약 검증만 하고 실제 운영실로는 보내지 않습니다"}


class HttpOpsRoomAdapter:
    mode = "http"

    def __init__(self, base_url: str, token: str, secret: str, timeout: float = 8.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.token, self.secret, self.timeout, self.transport = token, secret, timeout, transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout, transport=self.transport,
                                 follow_redirects=False)

    async def deliver(self, envelope: dict) -> DeliveryResult:
        try:
            body = encode(envelope)
        except ValidationError as e:
            return DeliveryResult("failed", error=f"계약 위반: {e.errors()[0]['msg']}"[:500])
        headers = signed_headers(self.token, self.secret, "POST", EVENT_PATH, body)
        try:
            async with self._client() as c:
                r = await c.post(EVENT_PATH, content=body, headers=headers)
        except httpx.HTTPError as e:
            return DeliveryResult("failed", error=f"연결 실패: {e.__class__.__name__}", retryable=True)
        if r.status_code >= 500 or r.status_code == 429:
            return DeliveryResult("failed", error=f"운영실 응답 {r.status_code}", retryable=True)
        if r.status_code >= 400:
            return DeliveryResult("failed", error=f"운영실 거절 {r.status_code}: {r.text[:200]}")
        try:
            ack = DeliveryAck.model_validate(r.json())
        except (ValueError, ValidationError):
            return DeliveryResult("failed", error="운영실 응답 형식이 계약과 다릅니다", retryable=True)
        return DeliveryResult("sent" if ack.ok else "failed", ops_ref=ack.ops_ref,
                              error="" if ack.ok else "운영실이 ok=false 로 응답")

    async def health(self) -> dict:
        try:
            async with self._client() as c:
                r = await c.get("/api/health")
            return {"mode": self.mode, "ok": r.status_code == 200, "detail": f"운영실 /api/health {r.status_code}"}
        except httpx.HTTPError as e:
            return {"mode": self.mode, "ok": False, "detail": f"연결 실패: {e.__class__.__name__}"}


_override: OpsRoomAdapter | None = None


def set_adapter(a: OpsRoomAdapter | None) -> None:
    """시험에서 adapter 를 바꿔 끼울 때."""
    global _override
    _override = a


def get_adapter() -> OpsRoomAdapter:
    if _override is not None:
        return _override
    s = get_settings()
    if s.ops_room_mode == "http":
        return HttpOpsRoomAdapter(s.ops_room_base_url, s.ops_room_token, s.ops_room_signing_secret,
                                  s.ops_room_timeout_seconds)
    if s.ops_room_mode == "mock":
        return MockOpsRoomAdapter()
    return DisabledAdapter()
