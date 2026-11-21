"""오류 응답을 한 모양으로 맞춘다: {"error": {"code", "message", "details"}}."""

from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .db import TenantViolation


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Optional[Any] = None):
        self.status, self.code, self.message, self.details = status, code, message, details


def bad_request(message: str, code: str = "bad_request", details=None) -> ApiError:
    return ApiError(400, code, message, details)


def not_found(what: str = "대상") -> ApiError:
    return ApiError(404, "not_found", f"{what}{_eul(what)} 찾을 수 없습니다.")


def _eul(word: str) -> str:
    """받침이 있으면 '을', 없으면 '를'(한글이 아니면 '을(를)')."""
    ch = (word or "").strip()[-1:]
    if not ch or not ("가" <= ch <= "힣"):
        return "을(를)"
    return "을" if (ord(ch) - 0xAC00) % 28 else "를"


def forbidden(message: str = "권한이 없습니다.") -> ApiError:
    return ApiError(403, "forbidden", message)


def conflict(message: str, code: str = "conflict") -> ApiError:
    return ApiError(409, code, message)


def _body(code: str, message: str, details=None) -> dict:
    out = {"error": {"code": code, "message": message}}
    if details is not None:
        out["error"]["details"] = details
    return out


_STATUS_CODES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
                 405: "method_not_allowed", 409: "conflict", 413: "too_large", 429: "rate_limited"}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return JSONResponse(_body(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        msg = exc.detail if isinstance(exc.detail, str) else "요청을 처리할 수 없습니다."
        return JSONResponse(_body(_STATUS_CODES.get(exc.status_code, "error"), msg),
                            status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        details = [{"field": ".".join(str(p) for p in e.get("loc", [])[1:]), "message": e.get("msg")}
                   for e in exc.errors()]
        return JSONResponse(_body("validation_error", "입력값을 확인해 주세요.", details), status_code=422)

    @app.exception_handler(TenantViolation)
    async def _tenant(_: Request, exc: TenantViolation):
        return JSONResponse(_body("forbidden", str(exc)), status_code=403)
