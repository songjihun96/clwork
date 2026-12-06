"""기록해(diary) 서버의 '출근해 전용 본인 일지 읽기' 창구를 부른다(2026-12-06, 이력관리).

    DIARY_API_BASE=https://<기록해 서버>
    DIARY_BRIDGE_SECRET=  (기록해 .env 의 CHULGEUN_BRIDGE_SECRET 과 같은 값)

둘 중 하나라도 비면 부르지 않는다(available()=False). 기록해 일지는 저장하지 않고 부를 때마다 읽는다.
짧게 기다리고(DIARY_BRIDGE_TIMEOUT, 기본 5초 — 회의 결정) 다시 시도하지 않는다. 연결이 안 되거나 응답을 이해 못 하면
DiaryUnavailable 을 던지고, 부르는 쪽은 고정 문장 하나만 학생에게 보여 준다. 다른 기능에는 영향이 없다.
비밀값·응답 본문(일지 글)은 로그에 남기지 않는다 — 오류 갈래만 남긴다.
"""

import os
from typing import Iterable, Optional

import requests

UNAVAILABLE = "지금은 기록해 일지를 불러올 수 없어요. 잠시 뒤 다시 시도해 주세요."
PATH = "/api/chulgeun-bridge/journals"
KINDS = ("diary", "lesson", "activity")


class DiaryUnavailable(Exception):
    """기록해 연결 실패. str(e) 는 로그용 갈래(no_config, timeout, http_500 ...)이고 글 내용은 넣지 않는다."""


def _env(key: str, default: str = "") -> str:
    # 기록해 쪽(chulgeun_bridge)도 strip() 만 하므로 '#' 등은 그대로 둔다(비밀값이 잘리면 403).
    return (os.getenv(key, default) or "").strip()


def available() -> bool:
    return bool(_env("DIARY_BRIDGE_SECRET") and _env("DIARY_API_BASE"))


def _timeout() -> float:
    try:
        return max(0.5, min(float(_env("DIARY_BRIDGE_TIMEOUT", "5") or 5), 10.0))
    except ValueError:
        return 5.0


def _log(kind: str) -> None:
    print(f"[diary_link] fail type={kind}", flush=True)


def _str(v, limit: int) -> str:
    return v[:limit] if isinstance(v, str) else ""


def _clean_item(it) -> Optional[dict]:
    if not isinstance(it, dict):
        return None
    try:
        iid = int(it.get("id"))
    except (TypeError, ValueError):
        return None
    content = it.get("content") if isinstance(it.get("content"), dict) else {}
    content = {str(k)[:40]: v[:5000] for k, v in content.items() if isinstance(v, str)}
    raw_labels = it.get("content_labels") if isinstance(it.get("content_labels"), dict) else {}
    labels = {k: (raw_labels.get(k) if isinstance(raw_labels.get(k), str) else k)[:60] for k in content}
    cats = it.get("resume_categories") if isinstance(it.get("resume_categories"), list) else []
    return {"id": iid, "kind": _str(it.get("kind"), 20), "kind_label": _str(it.get("kind_label"), 40),
            "entry_date": _str(it.get("entry_date"), 10), "title": _str(it.get("title"), 200),
            "content": content, "content_labels": labels, "resume_categories": [c for c in cats if isinstance(c, str)][:20]}


def fetch(udj_user_id: int, category: str = "", kind: str = "", ids: Optional[Iterable[int]] = None,
          limit: int = 30) -> dict:
    """{linked: bool, items: [...]}. 실패면 DiaryUnavailable."""
    if not available():
        _log("no_config")
        raise DiaryUnavailable("no_config")
    params = {"udj_user_id": int(udj_user_id), "limit": int(limit)}
    if category:
        params["category"] = category
    if kind:
        params["kind"] = kind
    if ids:
        params["ids"] = ",".join(str(int(i)) for i in ids)
    try:
        res = requests.get(_env("DIARY_API_BASE").rstrip("/") + PATH, params=params,
                           headers={"X-Bridge-Secret": _env("DIARY_BRIDGE_SECRET")}, timeout=_timeout())
    except requests.Timeout:
        _log("timeout")
        raise DiaryUnavailable("timeout")
    except requests.RequestException as exc:
        _log(type(exc).__name__)
        raise DiaryUnavailable(type(exc).__name__)
    if res.status_code != 200:
        _log(f"http_{res.status_code}")
        raise DiaryUnavailable(f"http_{res.status_code}")
    try:
        data = res.json()
    except ValueError:
        _log("bad_json")
        raise DiaryUnavailable("bad_json")
    if not isinstance(data, dict) or not isinstance(data.get("items") or [], list):
        _log("bad_shape")
        raise DiaryUnavailable("bad_shape")
    items = [x for x in (_clean_item(i) for i in data.get("items") or []) if x]
    linked = bool(data.get("linked", bool(items)))
    return {"linked": linked, "items": items if linked else []}
