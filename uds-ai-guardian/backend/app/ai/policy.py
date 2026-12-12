"""서비스별 AI 정책(PHASE 10). 전역 설정(ai_analysis_enabled 등)과 '그리고'로 묶인다 — 둘 다 켜져야 동작."""
from __future__ import annotations


def policy(svc) -> dict:
    base = {"ai_allowed": svc.data_sensitivity != "very_high", "auto_analyze": True, "fix_enabled": True,
            "paused": False}   # paused: 이 서비스만 AI 호출 일시 중지(다시 켜면 재개)
    p = dict(getattr(svc, "ai_policy", None) or {})
    out = {**base, **{k: bool(v) for k, v in p.items() if k in base}}
    if not out["ai_allowed"]:
        out["auto_analyze"] = out["fix_enabled"] = False
    return out
