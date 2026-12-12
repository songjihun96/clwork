"""운영실 읽기 전용 오류 창구 클라이언트 (방향 A 읽기, 2026-12-01).

운영실 쪽: clwork/ops/backend/app/guardian.py — GET /api/guardian/errors, GET /api/guardian/errors/{sig}
- 서명 경로는 query 까지 포함한다(운영실이 그렇게 검사함).
- 이 모듈은 가져오기만 한다. 저장·가림 2차 처리·주기 실행은 PHASE 3 수집 작업에서 붙인다.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from pydantic import ValidationError

from .adapter import signed_headers
from .contract import OpsErrorDetail, OpsErrorPage

LIST_PATH = "/api/guardian/errors"


class OpsErrorsError(Exception):
    def __init__(self, message: str, status: int = 0, retryable: bool = False):
        super().__init__(message)
        self.status, self.retryable = status, retryable


@dataclass
class OpsErrorsClient:
    base_url: str
    token: str
    secret: str
    timeout: float = 10.0
    transport: httpx.AsyncBaseTransport | None = None

    async def _get(self, path: str) -> dict:
        headers = signed_headers(self.token, self.secret, "GET", path, b"")
        headers.pop("Content-Type", None)
        try:
            async with httpx.AsyncClient(base_url=self.base_url.rstrip("/"), timeout=self.timeout,
                                         transport=self.transport, follow_redirects=False) as c:
                r = await c.get(path, headers=headers)
        except httpx.HTTPError as e:
            raise OpsErrorsError(f"연결 실패: {e.__class__.__name__}", retryable=True) from None
        if r.status_code == 429 or r.status_code >= 500:
            raise OpsErrorsError(f"운영실 응답 {r.status_code}", r.status_code, retryable=True)
        if r.status_code >= 400:
            raise OpsErrorsError(f"운영실 거절 {r.status_code}", r.status_code)
        try:
            return r.json()
        except ValueError:
            raise OpsErrorsError("운영실 응답이 JSON 이 아닙니다", r.status_code, retryable=True) from None

    async def list_errors(self, *, cursor: str = "", platform: str = "", limit: int = 100,
                          sample: bool = True) -> OpsErrorPage:
        params = {k: v for k, v in (("platform", platform), ("cursor", cursor)) if v}
        params["limit"] = str(max(1, min(limit, 200)))
        if not sample:
            params["sample"] = "0"
        path = f"{LIST_PATH}?{urlencode(params)}"
        try:
            return OpsErrorPage.model_validate(await self._get(path))
        except ValidationError:
            raise OpsErrorsError("운영실 응답 형식이 계약과 다릅니다", retryable=True) from None

    async def get_error(self, error_id: str) -> OpsErrorDetail:
        if not error_id or not all(ch.isalnum() or ch in "_-" for ch in error_id) or len(error_id) > 40:
            raise OpsErrorsError("오류 ID 형식이 아닙니다")
        try:
            return OpsErrorDetail.model_validate(await self._get(f"{LIST_PATH}/{error_id}"))
        except ValidationError:
            raise OpsErrorsError("운영실 응답 형식이 계약과 다릅니다", retryable=True) from None
