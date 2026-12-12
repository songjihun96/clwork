"""PHASE 10: 서비스별 오류 수집·가림 설정(services.collect_policy) + 서비스별 수신 통계(Redis).

설정은 '더 엄격하게'만 바꿀 수 있다 — 서버 공통 가림(privacy.scrub)은 항상 먼저 돌고, 여기서는
  · 수집 끄기(enabled=false), 최소 심각도, 무시할 오류 종류·경로
  · 서비스만의 추가 가림 낱말(학교 이름 등)·추가로 지울 metadata 키
를 더한다. 정규식은 받지 않는다(ReDoS 방지) — 낱말은 글자 그대로 바꾼다.
"""
from __future__ import annotations

from datetime import datetime, timezone

DEFAULTS = {"enabled": True, "min_severity": "info", "ignore_error_types": [], "ignore_path_prefixes": [],
            "mask_words": [], "drop_metadata_keys": []}
SEVERITIES = ("info", "low", "medium", "high", "critical")
LIMITS = {"ignore_error_types": (30, 120), "ignore_path_prefixes": (30, 200), "mask_words": (50, 80),
          "drop_metadata_keys": (30, 40)}
STAT_FIELDS = ("received", "stored", "counted", "duplicates", "filtered", "tests", "rate_limited")


def effective(svc) -> dict:
    p = dict(DEFAULTS)
    p.update({k: v for k, v in ((svc.collect_policy if svc is not None else None) or {}).items() if k in DEFAULTS})
    return p


def validate(patch: dict) -> dict:
    """화면·API 에서 받은 일부 설정을 검사해 정리한다. 틀리면 ValueError(한국어 문구)."""
    out: dict = {}
    for k, v in patch.items():
        if k not in DEFAULTS:
            raise ValueError(f"모르는 설정: {k}")
        if k == "enabled":
            if not isinstance(v, bool):
                raise ValueError("enabled 는 참/거짓")
            out[k] = v
        elif k == "min_severity":
            if v not in SEVERITIES:
                raise ValueError("min_severity 는 " + "/".join(SEVERITIES))
            out[k] = v
        else:
            n, length = LIMITS[k]
            if not isinstance(v, list) or len(v) > n:
                raise ValueError(f"{k} 는 {n}개 이하 목록")
            items = []
            for x in v:
                x = str(x).strip()
                if not x:
                    continue
                if len(x) > length:
                    raise ValueError(f"{k} 항목은 {length}자 이하")
                if k == "mask_words" and len(x) < 2:
                    raise ValueError("가림 낱말은 2자 이상")
                items.append(x)
            out[k] = sorted(set(items), key=items.index)
    return out


def _mask(text: str, words: list[str]) -> str:
    for w in words:
        if w and w in text:
            text = text.replace(w, "[가림]")
    return text


def apply(ev: dict, p: dict, severity: str) -> str | None:
    """이벤트에 서비스 설정을 적용한다. 버릴 이유(str) 또는 None(계속)을 돌려준다. ev 는 고쳐 쓴다."""
    if not p["enabled"]:
        return "collect_disabled"
    if SEVERITIES.index(severity) < SEVERITIES.index(p["min_severity"]):
        return "below_min_severity"
    if ev.get("error_type") and ev["error_type"] in p["ignore_error_types"]:
        return "ignored_type"
    path = ev.get("request_path") or ""
    if path and any(path.startswith(x) for x in p["ignore_path_prefixes"]):
        return "ignored_path"
    if p["mask_words"]:
        for f in ("message", "stacktrace", "location", "error_type"):
            if ev.get(f):
                ev[f] = _mask(ev[f], p["mask_words"])
    md = ev.get("metadata") or {}
    if md:
        drop = set(p["drop_metadata_keys"])
        ev["metadata"] = {k: (_mask(v, p["mask_words"]) if isinstance(v, str) else v)
                          for k, v in md.items() if k not in drop}
    return None


def is_test_event(ev: dict) -> bool:
    """SDK 의 '연결 시험' 이벤트 — 오류 묶음을 만들지 않고 수신 시각만 남긴다."""
    return ev.get("kind") == "message" and (ev.get("metadata") or {}).get("guardian_test") is True


def _day() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d")


async def bump(service_id, **counts: int) -> None:
    """서비스별·날짜별 수신 통계. 실패해도 수집은 계속(통계는 보조)."""
    from ..infra import redis
    try:
        k = f"guardian:ingeststat:{service_id}:{_day()}"
        r = redis()
        for f, n in counts.items():
            if n:
                await r.hincrby(k, f, int(n))
        await r.hset(k, "last_at", datetime.now(timezone.utc).isoformat())
        await r.expire(k, 40 * 86400)
        if counts.get("tests"):
            await r.set(f"guardian:lasttest:{service_id}", datetime.now(timezone.utc).isoformat(), ex=40 * 86400)
    except Exception:  # noqa: BLE001
        pass


async def stats(service_id, days: int = 7) -> dict:
    from datetime import timedelta

    from ..infra import redis
    r = redis()
    out = {"days": [], "last_test_at": None, "last_received_at": None}
    try:
        today = datetime.now(timezone.utc)
        for i in range(days):
            d = (today - timedelta(days=i)).strftime("%Y%m%d")
            h = await r.hgetall(f"guardian:ingeststat:{service_id}:{d}")
            h = {(k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else v)
                 for k, v in (h or {}).items()}
            row = {"day": d, **{f: int(h.get(f, 0)) for f in STAT_FIELDS}}
            out["days"].append(row)
            if h.get("last_at") and not out["last_received_at"]:
                out["last_received_at"] = h["last_at"]
        t = await r.get(f"guardian:lasttest:{service_id}")
        out["last_test_at"] = t.decode() if isinstance(t, bytes) else t
    except Exception as e:  # noqa: BLE001
        out["error"] = e.__class__.__name__
    tot = {f: sum(d[f] for d in out["days"]) for f in STAT_FIELDS}
    accepted = tot["stored"] + tot["counted"]
    out["total"] = tot
    out["success_rate"] = round(accepted / (accepted + tot["rate_limited"]), 4) if (accepted + tot["rate_limited"]) else None
    return out
