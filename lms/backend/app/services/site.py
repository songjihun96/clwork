"""사이트 꾸미기: 누가 쓸 수 있는지, 페이지 데이터(블록) 검사.

페이지 데이터는 편집기(Puck)가 만든 JSON 이다: {"root": {"props": {...}}, "content": [{"type": ..., "props": {...}}]}.
화면은 정해 둔 블록만 그리고(임의 HTML·스크립트 없음), 서버는 저장 전에 아래를 다시 확인한다.
  - 정해 둔 블록 종류만, 블록 수·글자 수·목록 길이 제한
  - 링크·이미지 주소는 http(s):// 또는 사이트 안 경로(/…)·#… 만 (javascript: 같은 것은 거절)
  - 영상은 유튜브·비메오 주소만
"""

import json
import re
from typing import Optional
from urllib.parse import urlsplit

from ..core.errors import ApiError, bad_request

FEATURE = "site_builder"
MAX_BYTES = 300_000
MAX_BLOCKS = 300   # 칸 나누기·상자 안의 블록까지 모두 합쳐서
MAX_NEST = 3       # 상자 안의 칸 나누기 안의 블록 … 까지
MAX_TEXT = 5000
MAX_ITEMS = 30
MAX_PAGES = 30

BLOCKS = {"Hero", "Text", "Image", "Video", "Button", "CourseList", "PriceTable", "Features",
          "Testimonials", "Profile", "FAQ", "Contact", "Spacer",
          "Columns", "Box", "Stats", "Steps", "CTA", "Gallery", "Logos", "Countdown"}
# 다른 블록을 담는 칸(편집기의 slot). 이 값은 블록 목록이라 블록 규칙으로 다시 검사한다.
SLOT_KEYS = {"Columns": ("col1", "col2", "col3", "col4"), "Box": ("content",)}
URL_KEYS = {"link", "buttonLink", "button2Link", "src", "image", "url", "kakao", "photo", "bgImage", "href"}
VIDEO_HOSTS = {"www.youtube.com", "youtube.com", "youtu.be", "m.youtube.com", "vimeo.com", "player.vimeo.com"}
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,58}$")


def enabled(db, t) -> bool:
    """강사 기관은 '사이트 꾸미기' 부가 기능을 산 동안만. 운영자 계약 기관은 계약으로 쓴다."""
    if not getattr(t, "plan_id", None):
        return True
    from .saas import features_of
    return FEATURE in features_of(db, t)


def require_enabled(db, t) -> None:
    if not enabled(db, t):
        raise ApiError(403, "feature_required", "사이트 꾸미기는 유료 부가 기능입니다. '이용권·연회비'에서 추가하면 바로 쓸 수 있습니다.")


def _url_ok(v: str, key: str) -> bool:
    v = v.strip()
    if not v:
        return True
    if v.startswith("#") or (v.startswith("/") and not v.startswith("//")):
        return True
    if key in ("link", "buttonLink", "button2Link", "href") and v.startswith(("mailto:", "tel:")):
        return True
    parts = urlsplit(v)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    if key == "url":
        return parts.netloc.lower() in VIDEO_HOSTS
    return True


def _check_value(v, key: str, depth: int = 0):
    if depth > 4:
        raise bad_request("블록 구조가 너무 깊습니다.")
    if v is None or isinstance(v, bool) or isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        if len(v) > MAX_TEXT:
            raise bad_request(f"글이 너무 깁니다({MAX_TEXT}자까지).")
        if key in URL_KEYS and not _url_ok(v, key):
            raise bad_request("영상은 유튜브·비메오 주소만 쓸 수 있습니다." if key == "url"
                              else f"쓸 수 없는 주소입니다: {v[:60]}")
        return v
    if isinstance(v, list):
        if len(v) > MAX_ITEMS:
            raise bad_request(f"목록은 {MAX_ITEMS}개까지 넣을 수 있습니다.")
        return [_check_value(x, key, depth + 1) for x in v]
    if isinstance(v, dict):
        return {str(k)[:40]: _check_value(x, str(k), depth + 1) for k, x in v.items()}
    raise bad_request("알 수 없는 값이 들어 있습니다.")


def clean(data: Optional[dict]) -> dict:
    """저장 전에 페이지 데이터를 검사해 깨끗한 모양으로 돌려준다."""
    data = data or {}
    if not isinstance(data, dict):
        raise bad_request("페이지 데이터 모양이 다릅니다.")
    if len(json.dumps(data, ensure_ascii=False)) > MAX_BYTES:
        raise bad_request("페이지가 너무 큽니다. 블록이나 글을 줄여 주세요.")
    count = [0]
    out = _clean_blocks(data.get("content") or [], 0, count)
    root = (data.get("root") or {}).get("props") or {}
    return {"root": {"props": _check_value(root, "") if isinstance(root, dict) else {}}, "content": out}


def _clean_blocks(blocks, nest: int, count: list) -> list:
    if not isinstance(blocks, list):
        raise bad_request("블록 목록 모양이 다릅니다.")
    if nest > MAX_NEST:
        raise bad_request("블록을 너무 깊게 겹쳤습니다(상자·칸 나누기는 세 겹까지).")
    out = []
    for b in blocks:
        count[0] += 1
        if count[0] > MAX_BLOCKS:
            raise bad_request(f"블록은 모두 합쳐 {MAX_BLOCKS}개까지 넣을 수 있습니다.")
        if not isinstance(b, dict) or b.get("type") not in BLOCKS:
            raise bad_request(f"쓸 수 없는 블록입니다: {str((b or {}).get('type'))[:30]}")
        props = b.get("props") or {}
        if not isinstance(props, dict):
            raise bad_request("블록 값 모양이 다릅니다.")
        slots = SLOT_KEYS.get(b["type"], ())
        clean_props = {}
        for k, v in props.items():
            k = str(k)[:40]
            clean_props[k] = _clean_blocks(v or [], nest + 1, count) if k in slots else _check_value(v, k)
        out.append({"type": b["type"], "props": clean_props})
    return out


# ── 사이트 전체 테마 ────────────────────────────────────────
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
THEME_ENUMS = {
    "background": ("light", "cream", "dark", "ink"),
    "font": ("noto", "ibm", "gowun", "myeongjo", "serif"),
    "heading_font": ("same", "black", "dohyeon", "myeongjo", "serif", "jua"),
    "radius": ("sharp", "soft", "round"),
    "button": ("solid", "pill", "outline"),
    "density": ("compact", "normal", "airy"),
}
DEFAULT_THEME = {"primary": "#2457d6", "accent": "#ff7a59", "background": "light", "font": "noto",
                 "heading_font": "same", "radius": "soft", "button": "solid", "density": "normal"}


def clean_theme(raw: Optional[dict]) -> dict:
    raw = raw or {}
    out = dict(DEFAULT_THEME)
    for k in ("primary", "accent"):
        v = str(raw.get(k) or "").strip()
        if v:
            if not HEX.match(v):
                raise bad_request("색은 #1a2b3c 모양으로 넣어 주세요.")
            out[k] = v.lower()
    for k, allowed in THEME_ENUMS.items():
        v = raw.get(k)
        if v is not None:
            if v not in allowed:
                raise bad_request(f"쓸 수 없는 테마 값입니다: {k}")
            out[k] = v
    return out


# ── 머리·바닥(사이트 위 메뉴줄과 맨 아래) ─────────────────────
SOCIALS = ("instagram", "youtube", "blog", "kakao", "facebook", "threads")
DEFAULT_LAYOUT = {"header_style": "solid", "cta_text": "", "cta_link": "", "footer_text": "", "socials": {}}


def clean_layout(raw: Optional[dict]) -> dict:
    raw = raw or {}
    out = {**DEFAULT_LAYOUT, "socials": {}}
    hs = raw.get("header_style") or "solid"
    if hs not in ("solid", "transparent"):
        raise bad_request("머리 모양 값이 다릅니다.")
    out["header_style"] = hs
    out["cta_text"] = str(raw.get("cta_text") or "").strip()[:30]
    link = str(raw.get("cta_link") or "").strip()[:300]
    if link and not _url_ok(link, "link"):
        raise bad_request("버튼 주소는 http(s):// 또는 사이트 안 주소(/…)만 쓸 수 있습니다.")
    out["cta_link"] = link
    out["footer_text"] = str(raw.get("footer_text") or "").strip()[:500]
    for k, v in (raw.get("socials") or {}).items():
        if k not in SOCIALS:
            continue
        v = str(v or "").strip()[:300]
        if not v:
            continue
        p = urlsplit(v)
        if p.scheme not in ("http", "https") or not p.netloc:
            raise bad_request("SNS 주소는 https:// 로 시작해야 합니다.")
        out["socials"][k] = v
    return out


def layout_of(t) -> dict:
    try:
        return clean_layout(((t.settings or {}).get("site_layout")) or {})
    except Exception:  # 예전 값이 깨졌어도 화면은 뜬다
        return dict(DEFAULT_LAYOUT)


def theme_of(t) -> dict:
    return clean_theme(((t.settings or {}).get("site_theme")) or {})


def empty_page(title: str, home: bool = False) -> dict:
    """새 페이지의 첫 모양(첫 화면은 바로 쓸 만한 뼈대)."""
    if not home:
        return {"root": {"props": {"title": title}}, "content": [{"type": "Text", "props": {"id": "Text-1", "title": title, "body": ""}}]}
    return {"root": {"props": {"title": title}}, "content": [
        {"type": "Hero", "props": {"id": "Hero-1", "title": title, "subtitle": "강의를 소개하는 한 줄을 적어 보세요.",
                                   "buttonText": "강의 보기", "buttonLink": "/catalog", "align": "center", "tone": "brand"}},
        {"type": "CourseList", "props": {"id": "CourseList-1", "title": "강의", "courseIds": "", "limit": 6}},
        {"type": "Profile", "props": {"id": "Profile-1", "name": "강사 이름", "role": "", "bio": "강사 소개를 적어 보세요."}},
        {"type": "FAQ", "props": {"id": "FAQ-1", "title": "자주 묻는 질문", "items": [{"q": "수강 기간은 얼마나 되나요?", "a": ""}]}},
    ]}


def slug_problem(slug: str) -> Optional[str]:
    if not SLUG_RE.match(slug or ""):
        return "주소는 영문 소문자·숫자·하이픈(-)으로 1~59자입니다."
    return None
