"""개인정보·인증정보 가림(서버 쪽, 저장 직전). SDK(Python·JS)도 같은 규칙으로 먼저 가린다.

규칙은 세 곳(이 파일, sdk/python/guardian_monitor/scrub.py, sdk/js/guardian-browser.js)이 같다.
공통 시험 자료: sdk/privacy_vectors.json — 세 곳의 시험이 모두 이 파일로 확인한다.

- 가린 뒤에도 의심스러운 흔적(긴 숫자열, @ 가 들어간 단어 등)이 남으면 pii_suspect=True →
  그 이벤트는 AI 분석 대상(ai_eligible)에서 빠진다.
- 이름(한글 이름)은 모양만으로 확실히 가려낼 수 없다 → "이름=값"처럼 이름표가 붙은 경우만 가린다(한계, 문서에 적음).
"""
from __future__ import annotations

import re

_SECRET_KEYS = (r"password|passwd|pwd|pw|passcode|token|access_token|refresh_token|id_token|secret|client_secret|"
                r"api[_-]?key|apikey|x-api-key|authorization|auth|session(?:id|_id)?|sid|cookie|set-cookie|csrf|"
                r"xsrf|otp|pin|cvc|cvv|card(?:_?number)?|account(?:_?number)?|rrn|jumin|ssn|phone|mobile|tel|email|"
                r"name|이름|성명|전화|휴대폰|연락처|주민번호|비밀번호|이메일|계좌")

_RULES: list[tuple[re.Pattern, str]] = [
    # 인증정보
    (re.compile(r"eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}"), "[토큰]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [가림]"),
    (re.compile(r"(?i)([a-z][a-z0-9+.-]*://[^:/\s@]+:)[^@\s]+@"), r"\1[가림]@"),
    # "key": "value" (JSON) / key=value / key: value
    (re.compile(r'(?i)(["\']?\b(?:' + _SECRET_KEYS + r')\b["\']?\s*[:=]\s*)("[^"]*"|\'[^\']*\'|[^\s&,;)}\]]+)'),
     r"\1[가림]"),
    # 개인정보 모양
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[이메일]"),
    (re.compile(r"(?<!\d)\d{6}\s?-\s?[1-8]\d{6}(?!\d)"), "[주민번호]"),
    (re.compile(r"(?<![\d-])01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}(?![\d-])"), "[전화번호]"),
    (re.compile(r"(?<![\d-])0(?:2|[3-6][1-5]|70)[-.\s)]\d{3,4}[-.\s]\d{4}(?![\d-])"), "[전화번호]"),
    (re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"), "\x00CARD\x00"),  # 카드번호 후보 → Luhn 확인 뒤 결정
    (re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"), "\x00IP\x00"),
    # URL 쿼리 문자열은 통째로
    (re.compile(r"(https?://[^\s?#\"']+)\?[^\s#\"']*"), r"\1?[쿼리 가림]"),
    # 긴 무작위 토큰(영문+숫자 섞인 32자 이상)
    (re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b"), "[토큰]"),
]

_SUSPECT = [
    re.compile(r"(?<!\d)\d{11,}(?!\d)"),           # 가려지지 않은 긴 숫자열(시각 값 10자리는 제외)
    re.compile(r"\S@\S+\.\S"),                      # 이메일 비슷한 것
    re.compile(r"(?<!\d)01[016789]\D{0,3}\d{3,4}"),  # 전화번호 일부
]


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def scrub(text: str | None, limit: int | None = None) -> str:
    """가림. limit 이 있으면 가린 뒤 자른다."""
    if not text:
        return ""
    t = str(text)
    if len(t) > 100_000:
        t = t[:100_000]
    for rx, rep in _RULES:
        if rep == "\x00CARD\x00":
            t = rx.sub(lambda m: "[카드번호]" if _luhn(re.sub(r"\D", "", m.group(0))) else m.group(0), t)
        elif rep == "\x00IP\x00":
            t = rx.sub(lambda m: m.group(0) if m.group(0) in ("127.0.0.1", "0.0.0.0") else "[IP]", t)
        else:
            t = rx.sub(rep, t)
    return t[:limit] if limit else t


def suspicious(text: str | None) -> bool:
    """가린 뒤에도 개인정보로 보이는 흔적이 남았는지."""
    if not text:
        return False
    return any(rx.search(text) for rx in _SUSPECT)


_PATH_ID = [
    (re.compile(r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=/|$)"), "/{uuid}"),
    (re.compile(r"/\d+(?=/|$)"), "/{id}"),
    (re.compile(r"/[0-9a-fA-F]{16,}(?=/|$)"), "/{hex}"),
    (re.compile(r"/[A-Za-z0-9_-]{24,}(?=/|$)"), "/{token}"),
]


def normalize_path(path: str | None) -> str:
    """요청 경로 → 틀만(쿼리·해시 버림, 숫자·UUID·토큰 자리를 {id} 로). 개인정보가 경로에 들어가는 것을 막는다."""
    if not path:
        return ""
    p = str(path).split("?", 1)[0].split("#", 1)[0]
    if "://" in p:
        p = "/" + p.split("://", 1)[1].split("/", 1)[-1] if "/" in p.split("://", 1)[1] else "/"
    for rx, rep in _PATH_ID:
        p = rx.sub(rep, p)
    p = scrub(p)
    return p[:300]
