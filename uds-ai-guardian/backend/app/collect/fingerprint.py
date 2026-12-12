"""오류 묶기(fingerprint) 규칙.

같은 원인 → 같은 값, 다른 원인 → 다른 값이 되도록 다음을 섞는다(모두 가림을 거친 값).
  서비스 · 출처(backend/frontend) · 종류(kind) · 오류 유형 · 정규화한 메시지 · 서비스 코드 쪽 스택 상위 프레임
  HTTP/API 오류는 메서드 · 경로 틀 · 상태 코드

정규화:
- 메시지의 숫자·UUID·16진수·긴 따옴표 문자열은 자리표로 바꾼다(같은 오류가 값만 달라 갈라지지 않게).
  짧은 식별자 따옴표('school_id')는 남긴다 → KeyError 'school_id' 와 KeyError 'major' 는 다른 묶음.
- 스택은 파일·함수 이름만 쓰고 줄 번호는 뺀다(배포로 줄이 밀려도 같은 묶음).
- 라이브러리 프레임(site-packages, 표준 라이브러리, SDK 자신)은 뺀다. 남는 것이 없으면 마지막 프레임을 쓴다.
- 브라우저 축약 코드(함수 이름 1~2글자)는 프레임 대신 메시지·화면 경로로 묶는다.
"""
from __future__ import annotations

import hashlib
import re

_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_HEX = re.compile(r"\b0x[0-9a-fA-F]+\b|\b[0-9a-fA-F]{12,}\b")
_NUM = re.compile(r"(?<![A-Za-z_])\d+(?:\.\d+)?")
_LONGQ = re.compile(r"(['\"])(?:(?!\1).){25,}?\1|(['\"])[^'\"]*\s[^'\"]*\2")
_WS = re.compile(r"\s+")
_PY_FRAME = re.compile(r'File "([^"]+)", line \d+, in ([^\s]+)')
_JS_FRAME = re.compile(r"(?:at\s+([^\s(]+)\s+\(|at\s+\(?|^\s*([^@\s]*)@)([^\s()]+?):\d+:\d+\)?", re.M)
_LIB = ("site-packages", "dist-packages", "/lib/python", "\\lib\\", "<frozen", "guardian_monitor", "_guardian",
        "starlette/", "fastapi/", "uvicorn/", "anyio/", "node_modules", "chunk-vendor", "react-dom")
_HASHED = re.compile(r"[-.][A-Za-z0-9_-]{8}(?=\.(?:js|mjs|jsx|ts|tsx)$)")


def normalize_message(msg: str) -> str:
    m = (msg or "")[:500]
    m = _UUID.sub("<uuid>", m)
    m = _HEX.sub("<hex>", m)
    m = _LONGQ.sub("'<str>'", m)
    m = _NUM.sub("<n>", m)
    return _WS.sub(" ", m).strip()


def _base(path: str) -> str:
    p = path.replace("\\", "/").split("?", 1)[0]
    parts = [x for x in p.split("/") if x]
    tail = "/".join(parts[-2:]) if parts else p
    return _HASHED.sub("", tail)


def python_frames(stack: str, n: int = 5) -> list[str]:
    frames = _PY_FRAME.findall(stack or "")
    inapp = [(f, fn) for f, fn in frames if not any(x in f.replace("\\", "/") for x in _LIB)]
    use = inapp or frames[-1:]
    return [f"{_base(f)}:{fn}" for f, fn in use[-n:]]


def js_frames(stack: str, n: int = 3) -> list[str]:
    out = []
    for m in _JS_FRAME.finditer(stack or ""):
        fn = m.group(1) or m.group(2) or ""
        f = m.group(3) or ""
        if any(x in f for x in _LIB) or len(fn.split(".")[-1]) <= 2:  # 라이브러리·축약 이름은 빼기
            continue
        out.append(f"{_base(f)}:{fn}")
        if len(out) >= n:
            break
    return out


def compute(service_id: str, ev: dict) -> tuple[str, list[str]]:
    """(fingerprint, 섞은 재료) — 재료는 화면에 '왜 같은 묶음인지' 보여 줄 때 쓴다."""
    source, kind = ev.get("source", ""), ev.get("kind", "")
    hint = ev.get("fingerprint_hint") or ""
    if hint:
        parts = [service_id, source, "hint", hint]
    elif kind in ("http_error", "api_failure", "external_api", "timeout"):
        status = ev.get("http_status")
        parts = [service_id, source, kind, ev.get("request_method", ""), ev.get("request_path", ""),
                 str(status) if status else "", ev.get("error_type", "")]
        if kind == "external_api":
            parts.append(normalize_message(ev.get("location", "")))
    else:
        stack = ev.get("stacktrace", "")
        frames = js_frames(stack) if source == "frontend" else python_frames(stack)
        parts = [service_id, source, kind, ev.get("error_type", ""), normalize_message(ev.get("message", ""))]
        if frames:
            parts += frames
        else:
            parts.append(ev.get("location", "") or ev.get("request_path", ""))
        if source == "frontend" and not frames:
            parts.append((ev.get("metadata") or {}).get("page", "") if isinstance(ev.get("metadata"), dict) else "")
    raw = "\x1f".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:40], [str(p) for p in parts[1:]]
