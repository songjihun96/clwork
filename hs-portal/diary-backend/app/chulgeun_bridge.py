"""출근해 → 기록해 '본인 일지 3종 읽기' 창구(2026-12-06, 이력관리 일지 불러오기).

출근해 서버가 학생의 이력서·자소서 재료로 그 학생의 기록해 일지를 읽어 간다.
브라우저가 아니라 서버끼리만 부른다.

  GET /api/chulgeun-bridge/journals
    헤더  X-Bridge-Secret: <기록해 .env CHULGEUN_BRIDGE_SECRET 과 같은 값>
          (출근해 쪽 .env 이름은 DIARY_BRIDGE_SECRET, 주소는 DIARY_API_BASE)
    질의  udj_user_id  필수, 양의 정수(우동직 계정 번호 — 기록해 users.udj_user_id)
          kind         diary|lesson|activity (선택)
          category     자소서 문항 키 13개 중 하나(선택). 일지에 단 카테고리로 거른다.
                       apply_motive·future_goal 은 거를 카테고리가 없어 200 + 빈 items
          ids          쉼표로 나눈 일지 id, 5개까지(선택). 그 학생 것만 돌려준다(남의 id 는 조용히 빠짐)
          limit        1~100, 기본 30
    응답  200 {"linked": bool, "items": [{id, kind, kind_label, entry_date, title,
                                          content{칸키: 글}, content_labels{칸키: 칸 이름},
                                          resume_categories[키]}]}
          linked=false: 그 udj_user_id 의 기록해 학생 계정이 없다(또는 쉬는 계정) → items 빈 목록
    오류  503 창구 닫힘(서버 비밀값 비어 있음) — 어떤 요청이든 거절
          403 비밀값 없음·틀림(hmac.compare_digest)
          400 udj_user_id 없음·정수 아님, 모르는 kind·category, ids 형식·개수, limit 범위

지키는 것:
- 비밀값을 먼저 본다. 비밀값이 맞기 전에는 질의 값 검사 결과(400)도 주지 않는다.
- 읽기만 한다. 기록해 DB 구조·데이터를 바꾸지 않는다.
- 수업일지·학교생활일지·외부활동/학습일지만. 하루 일기(daily_diaries)는 읽지 않는다.
- 이용권은 확인하지 않는다(대표 결정 2026-12-06 "이용권이 없어도 불러오기").
- 응답에는 그 학생의 일지 글만 둔다. 이름·이메일·학교·선생님 한마디·교사 이름·공유 토큰은 넣지 않는다.
- 로그에 일지 내용을 남기지 않는다(이 파일은 아무것도 로그에 쓰지 않는다).
"""
from __future__ import annotations

import hmac
import json
import os
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from . import ai
from .database import get_db
from .models import JournalEntry, JournalResumeTag, Role, User

router = APIRouter(prefix="/api/chulgeun-bridge", tags=["chulgeun-bridge"])

HEADER = "X-Bridge-Secret"
ENV_NAME = "CHULGEUN_BRIDGE_SECRET"
KINDS = tuple(ai.KIND_ORDER)            # diary, lesson, activity — 하루 일기는 별도 표라 여기 없음
QUESTION_KEYS = list(ai.RESUME_TEMPLATES)   # 13개(11개 카테고리 + apply_motive·future_goal)
MAX_IDS = 5
DEFAULT_LIMIT = 30
MAX_LIMIT = 100


def _server_secret() -> str:
    return (os.getenv(ENV_NAME, "") or "").strip()


def require_bridge(request: Request) -> None:
    """비밀값이 비었으면 항상 503, 머리글이 없거나 다르면 403."""
    secret = _server_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="기록해 일지 연결이 열려 있지 않아요.")
    given = (request.headers.get(HEADER) or "").strip()
    if not given or not hmac.compare_digest(given.encode("utf-8"), secret.encode("utf-8")):
        raise HTTPException(status_code=403, detail="연결이 허용되지 않았어요.")


def _bad(msg: str):
    raise HTTPException(status_code=400, detail=msg)


def _parse_query(request: Request) -> dict:
    """질의 값을 직접 읽는다(FastAPI 가 비밀값 검사보다 먼저 422 를 내지 않게)."""
    q = request.query_params
    raw_uid = (q.get("udj_user_id") or "").strip()
    if not raw_uid.isdigit() or int(raw_uid) <= 0:
        _bad("udj_user_id 가 필요해요.")
    kind = (q.get("kind") or "").strip()
    if kind and kind not in KINDS:
        _bad("일지 종류가 올바르지 않아요.")
    category = (q.get("category") or "").strip()
    if category and category not in QUESTION_KEYS:
        _bad("자소서 항목이 올바르지 않아요.")
    ids: Optional[List[int]] = None
    raw_ids = (q.get("ids") or "").strip()
    if raw_ids:
        parts = [p.strip() for p in raw_ids.split(",") if p.strip()]
        if not parts or not all(p.isdigit() for p in parts):
            _bad("일지 번호가 올바르지 않아요.")
        ids = list(dict.fromkeys(int(p) for p in parts))
        if len(ids) > MAX_IDS:
            _bad(f"일지는 {MAX_IDS}개까지 고를 수 있어요.")
    raw_limit = (q.get("limit") or "").strip()
    limit = DEFAULT_LIMIT
    if raw_limit:
        if not raw_limit.isdigit() or not (1 <= int(raw_limit) <= MAX_LIMIT):
            _bad(f"limit 은 1~{MAX_LIMIT} 사이여야 해요.")
        limit = int(raw_limit)
    return {"udj_user_id": int(raw_uid), "kind": kind, "category": category, "ids": ids, "limit": limit}


def _content_of(e: JournalEntry) -> Dict[str, str]:
    """그 종류의 칸(예전 양식 칸 포함)만, 빈 칸은 빼고, 정해진 순서대로."""
    try:
        raw = json.loads(e.content or "{}")
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    out: Dict[str, str] = {}
    for key, _label in ai.field_labels(e.kind):
        v = raw.get(key)
        if isinstance(v, str) and v.strip():
            out[key] = v
    return out


def _tags_of(db: Session, user_id: int, journal_ids: List[int]) -> Dict[int, List[str]]:
    if not journal_ids:
        return {}
    rows = (db.query(JournalResumeTag.journal_id, JournalResumeTag.category)
            .filter(JournalResumeTag.user_id == user_id, JournalResumeTag.journal_id.in_(journal_ids))
            .all())
    got: Dict[int, set] = {}
    for jid, cat in rows:
        got.setdefault(jid, set()).add(cat)
    return {jid: ai.clean_categories(cats) for jid, cats in got.items()}


@router.get("/journals", dependencies=[Depends(require_bridge)])
def journals(request: Request, response: Response, db: Session = Depends(get_db)):
    p = _parse_query(request)
    response.headers["Cache-Control"] = "no-store"

    user = (db.query(User)
            .filter(User.udj_user_id == p["udj_user_id"], User.role == Role.student)
            .first())
    if user is None or user.is_active is False:
        return {"linked": False, "items": []}

    # 지원동기·입사 후 목표는 일지 카테고리가 아니다 → 거를 기록이 없다.
    if p["category"] and p["category"] in ai.LOOSE_TOPICS:
        return {"linked": True, "items": []}

    q = db.query(JournalEntry).filter(JournalEntry.user_id == user.id,
                                      JournalEntry.kind.in_(p["kind"] and [p["kind"]] or list(KINDS)))
    if p["ids"] is not None:
        q = q.filter(JournalEntry.id.in_(p["ids"]))
    if p["category"]:
        tagged = (db.query(JournalResumeTag.journal_id)
                  .filter(JournalResumeTag.user_id == user.id,
                          JournalResumeTag.category == p["category"]))
        q = q.filter(JournalEntry.id.in_(tagged))
    rows = q.order_by(JournalEntry.entry_date.desc(), JournalEntry.id.desc()).limit(p["limit"]).all()

    tags = _tags_of(db, user.id, [e.id for e in rows])
    labels_by_kind = {k: dict(ai.field_labels(k)) for k in KINDS}
    items = []
    for e in rows:
        content = _content_of(e)
        labels = labels_by_kind.get(e.kind, {})
        items.append({
            "id": e.id,
            "kind": e.kind,
            "kind_label": ai.KIND_LABEL.get(e.kind, e.kind),
            "entry_date": e.entry_date.isoformat() if e.entry_date else "",
            "title": e.title or "",
            "content": content,
            "content_labels": {k: labels.get(k, k) for k in content},
            "resume_categories": tags.get(e.id, []),
        })
    return {"linked": True, "items": items}
