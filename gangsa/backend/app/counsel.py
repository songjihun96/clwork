"""학생 고민 답변(2026-12-06) — 채택 수 저장·마크 계산·출근해 창구 부르기·메뉴 배지 캐시·하루 맞추기.

강사잇다 강사는 강사잇다 화면에서 출근해 고민 글을 보고 답한다. 글·답변은 출근해에 있고 강사잇다는 서버끼리
출근해 창구를 불러 중계만 한다. 가입한 강사 누구나 쓴다(무료·프로 구분 없음).

출근해 창구(작업 계약 T-20261206-1fbb69, 출근해 쪽은 다른 개발자 담당):
  {CHULGEUN_API_BASE}/api/bridge/gangsa  머리글 X-Bridge-Secret = GANGSA_TO_CHULGEUN_SECRET, 강사는 X-Gangsa-User-Id
  GET    /posts?tab=open|mine|adopted&limit&offset  → {items, has_more, open_count}
  GET    /posts/{pid}                                → 상세
  PUT    /posts/{pid}/answer {body, name, certified} → 상세
  DELETE /posts/{pid}/answer                         → {ok:true}
  GET    /adopt-counts[?ids=1,2]                     → {source, as_of, items:[{gangsa_user_id, adopt_count, answer_count}]}
  오류는 {"detail": "문구"} 하나. 400/403/404/409/429 는 상태·문구를 그대로 넘기고 그 밖·연결 실패는 503, 해석 불가 502.

채택 수는 instructor_adopt_counts(강사·서비스마다 한 줄)에 덮어쓴다. 줄이 없으면 0.
마크 기준은 출근해 board.BADGES 와 같다: 출근해+기록해 채택 합 30 반딧불 · 60 가로등 · 100 등대(이상). 저장하지 않는다.
"""
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Instructor, InstructorAdoptCount, User

log = logging.getLogger("gangsa.counsel")

SOURCES = ("chulgeun", "diary")
SOURCE_NAME = {"chulgeun": "출근해", "diary": "기록해"}
LIVE_SOURCES = ("chulgeun",)  # 창구가 있는 서비스. 기록해는 고민 게시판이 생기기 전까지 '준비 중'(2026-12-06 대표 결정)
# 출근해 board.BADGES = [(100,"등대"),(60,"가로등"),(30,"반딧불")] 와 같은 값. 바꿀 때는 두 곳을 같이 바꾼다.
LEVELS = [(1, "반딧불", 30), (2, "가로등", 60), (3, "등대", 100)]
THRESHOLDS = [{"name": n, "need": need, "level": lv} for lv, n, need in LEVELS]
LIST_TIMEOUT = 5     # 목록·상세(초)
WRITE_TIMEOUT = 12   # 답변 쓰기·지우기
BADGE_TIMEOUT = 2    # 메뉴 배지(/api/boot 안에서 부르므로 짧게)
BADGE_TTL = 60       # 메뉴 배지 강사별 메모리 캐시(초, DB 협의 60초)
BODY_MIN, BODY_MAX = 30, 3000
SYNC_KEY = "adopt_sync:chulgeun"  # settings: 하루 맞추기 {at, ok, n}
DOWN_MSG = "출근해에 연결하지 못했어요. 잠시 후 다시 시도해주세요."
BAD_MSG = "출근해의 응답을 이해하지 못했어요."
PREPARING_MSG = "준비 중"
# 출근해 board 의 전화번호 식 + 이메일. 출근해가 다시 검사하므로 여기서는 먼저 걸러 주는 용도.
_PHONE = re.compile(r"0\d{1,2}[-–.\s]?\d{3,4}[-–.\s]?\d{4}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def iso_z(d: datetime | None) -> str | None:
    return d.isoformat(timespec="minutes") + "Z" if d else None


def nonneg_int(v) -> int | None:
    """음이 아닌 정수만(bool 제외). 아니면 None."""
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return v


# ── 마크 ─────────────────────────────────────────────────
def mark(total: int) -> dict | None:
    """{name, level} 또는 None(30 미만)."""
    got = None
    for lv, name, need in LEVELS:
        if total >= need:
            got = {"name": name, "level": lv}
    return got


def next_level(total: int) -> dict | None:
    """다음 등급 {name, need, left}. 등대(100 이상)면 None."""
    for _lv, name, need in LEVELS:
        if total < need:
            return {"name": name, "need": need, "left": need - total}
    return None


# ── 저장·읽기 ───────────────────────────────────────────────
def counts(db: Session, iid: int) -> dict:
    """{chulgeun, diary, total, answers, synced_at}. 줄이 없으면 0."""
    out = {s: 0 for s in SOURCES}
    answers, synced = 0, None
    for r in db.scalars(select(InstructorAdoptCount).where(InstructorAdoptCount.instructor_id == iid)):
        if r.source in out:
            out[r.source] = int(r.adopt_count or 0)
            answers += int(r.answer_count or 0)
            if r.synced_at and (synced is None or r.synced_at > synced):
                synced = r.synced_at
    out["total"] = sum(out[s] for s in SOURCES)
    out["answers"], out["synced_at"] = answers, synced
    return out


def totals_map(db: Session, ids) -> dict[int, int]:
    """강사 여럿의 채택 합(검색 카드·best 용, 한 번에)."""
    ids = list(ids)
    if not ids:
        return {}
    out: dict[int, int] = {}
    q = select(InstructorAdoptCount.instructor_id, InstructorAdoptCount.adopt_count).where(
        InstructorAdoptCount.instructor_id.in_(ids), InstructorAdoptCount.source.in_(SOURCES))
    for iid, n in db.execute(q):
        out[iid] = out.get(iid, 0) + int(n or 0)
    return out


def marks_map(db: Session, ids) -> dict[int, dict | None]:
    t = totals_map(db, ids)
    return {i: mark(t.get(i, 0)) for i in ids}


def store(db: Session, iid: int, source: str, adopt: int, answers: int | None = None, at: datetime | None = None):
    """덮어쓰기(같은 값이 두 번 와도 그대로). commit 은 부르는 쪽."""
    r = db.get(InstructorAdoptCount, (iid, source))
    if r is None:
        r = InstructorAdoptCount(instructor_id=iid, source=source, adopt_count=0, answer_count=0)
        db.add(r)
    r.adopt_count = adopt
    if answers is not None:
        r.answer_count = answers
    r.synced_at = at or utcnow()
    db.flush()


def is_instructor_id(db: Session, iid: int) -> bool:
    u = db.get(User, iid)
    return bool(u and u.role == "instructor" and db.get(Instructor, iid))


# ── 출근해 창구 부르기 ─────────────────────────────────────
class Down(Exception):
    """출근해에 닿지 못함(설정 없음·연결 실패·시간 초과·5xx·비밀값 거절 → 503) 또는 응답 해석 불가(502)."""

    def __init__(self, reason: str = "", status: int = 503):
        self.reason, self.status = reason, status
        super().__init__(reason)

    @property
    def detail(self) -> str:
        return BAD_MSG if self.status == 502 else DOWN_MSG

    def http(self) -> HTTPException:
        return HTTPException(self.status, self.detail)


def ready() -> bool:
    """출근해 창구를 부를 수 있는지(주소·전용 비밀값 둘 다 있어야)."""
    return bool(config.chulgeun_api_base() and config.chulgeun_call_secret())


def detail_of(data) -> str:
    d = data.get("detail") if isinstance(data, dict) else None
    return d.strip() if isinstance(d, str) else ""


def _forbidden_bridge(headers: dict, data) -> bool:
    """출근해 403 이 비밀값 거절(우리 설정 문제)인지. 막힌 강사·숨긴 답변 403 은 화면에 그대로 넘긴다.
    출근해가 X-Error-Code 머리글을 주면 그것으로, 없으면 문구로 가린다."""
    code = (headers.get("x-error-code") or "").strip()
    if code:
        return code == "bridge_forbidden"
    msg = detail_of(data)
    return "연결이 허용" in msg or "비밀" in msg


def _http(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple[int, dict, bytes]:
    """실제 HTTP(시험에서는 이 함수를 바꿔 끼운다). (상태, 머리글(소문자 키), 본문)."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310 (주소는 운영자가 .env 에 넣은 값)
            return res.status, {k.lower(): v for k, v in res.headers.items()}, res.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read() or b""


def call(method: str, path: str, uid: int | None = None, params: dict | None = None, body: dict | None = None,
         timeout: float = LIST_TIMEOUT) -> tuple[int, dict]:
    """출근해 창구를 부른다. 2xx·4xx 는 (상태, JSON dict) 그대로 돌려준다.
    설정 없음·연결 실패·시간 초과·5xx·비밀값 거절 → Down(503). JSON 아님 → Down(502)."""
    if not ready():
        raise Down("not_configured")
    url = f"{config.chulgeun_api_base()}/api/bridge/gangsa{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    h = {"X-Bridge-Secret": config.chulgeun_call_secret(), "Accept": "application/json"}
    if uid is not None:
        h["X-Gangsa-User-Id"] = str(uid)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json"
    try:
        status, rh, raw = _http(method, url, h, data, timeout)
    except Exception as e:  # noqa: BLE001  시간 초과·DNS·연결 거부 모두
        log.warning("출근해 연결 실패 %s %s: %s", method, path, type(e).__name__)
        raise Down(f"connect: {type(e).__name__}") from e
    if status >= 500:
        log.warning("출근해 %s %s → %s", method, path, status)
        raise Down(f"HTTP {status}")
    try:
        out = json.loads(raw.decode("utf-8")) if raw else {}
    except (ValueError, UnicodeDecodeError) as e:
        raise Down(f"HTTP {status} not json", 502) from e
    if not isinstance(out, dict):
        raise Down(f"HTTP {status} not object", 502)
    if status == 403 and _forbidden_bridge(rh, out):
        log.error("출근해가 강사잇다 비밀값을 거절했어요(%s %s → 403)", method, path)
        raise Down("bridge_forbidden")
    return status, out


PASS_STATUS = (400, 403, 404, 409, 429)


def upstream_error(status: int, data: dict) -> HTTPException:
    """출근해 4xx → 화면용. 400/403/404/409/429 는 상태·문구 그대로, 그 밖(401·422 등)은 503."""
    if status in PASS_STATUS:
        return HTTPException(status, detail_of(data) or "요청을 처리하지 못했어요.")
    log.warning("출근해 예상 밖 상태 %s", status)
    return HTTPException(503, DOWN_MSG)


def check_answer(text) -> str:
    """답변 본문 검사(출근해도 다시 검사). 앞뒤 공백을 뺀 30~3000자, 전화번호·이메일은 가리지 않고 거절."""
    text = (text if isinstance(text, str) else "").strip()
    if len(text) < BODY_MIN:
        raise HTTPException(400, f"답변은 {BODY_MIN}자 이상 써 주세요.")
    if len(text) > BODY_MAX:
        raise HTTPException(400, f"답변은 {BODY_MAX}자까지 쓸 수 있어요.")
    if _PHONE.search(text) or _EMAIL.search(text):
        raise HTTPException(400, "답변에 전화번호·이메일은 넣을 수 없어요.")
    return text


# ── 메뉴 배지(열린 고민 수) 메모리 캐시 ───────────────────────
_badge_lock = threading.Lock()
_badge_cache: dict[int, tuple[float, int | None]] = {}  # uid → (만료 monotonic, 수|None=숨김)


def badge_set(uid: int, n: int | None):
    with _badge_lock:
        _badge_cache[uid] = (time.monotonic() + BADGE_TTL, n)


def badge_clear(uid: int | None = None):
    """답변 쓰기·지우기 뒤 그 강사 키만 비운다(다음 /api/boot 때 다시 묻는다). uid 없으면 전부(시험용)."""
    with _badge_lock:
        if uid is None:
            _badge_cache.clear()
        else:
            _badge_cache.pop(uid, None)


def open_count(uid: int) -> int | None:
    """메뉴 배지 i-concern. 60초 캐시. 설정 없음·연결 실패·막힌 강사면 None(배지 숨김). 어떤 실패도 밖으로 내지 않는다."""
    if not ready():
        return None
    with _badge_lock:
        hit = _badge_cache.get(uid)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    n = None
    try:
        st, data = call("GET", "/posts", uid=uid, params={"tab": "open", "limit": 1, "offset": 0},
                        timeout=BADGE_TIMEOUT)
        if st == 200:
            n = nonneg_int(data.get("open_count"))
    except Down:
        n = None
    except Exception:  # noqa: BLE001  배지 때문에 /api/boot 가 깨지면 안 된다
        log.exception("열린 고민 수 확인 실패")
        n = None
    badge_set(uid, n)
    return n


# ── 채택 수 맞추기 ─────────────────────────────────────────
def _parse_counts(data) -> list[tuple[int, int, int]] | None:
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    out = []
    for x in items:
        if not isinstance(x, dict):
            return None
        gid, n = nonneg_int(x.get("gangsa_user_id")), nonneg_int(x.get("adopt_count"))
        if not gid or n is None:
            return None
        out.append((gid, n, nonneg_int(x.get("answer_count")) or 0))
    return out


def pull_one(db: Session, uid: int) -> bool:
    """강사 한 명 채택 수를 출근해 /adopt-counts?ids= 로 받아 덮어쓴다(목록에 없으면 0). 받았으면 True.
    출근해가 꺼져 있으면 값은 그대로 두고 False. commit 은 부르는 쪽."""
    try:
        st, data = call("GET", "/adopt-counts", params={"ids": str(uid)})
    except Down:
        return False
    items = _parse_counts(data) if st == 200 else None
    if items is None:
        return False
    mine = next(((n, a) for gid, n, a in items if gid == uid), (0, 0))
    store(db, uid, "chulgeun", mine[0], mine[1])
    return True


def sync_all(db: Session) -> dict:
    """하루 한 번(jobs.run_daily): 출근해 전체 채택 수 다시 맞추기. 목록에 없는 강사는 0(채택 취소·숨김 반영).
    꺼져 있으면 값은 그대로 두고 settings 에 실패만 적는다. 강사잇다에 없는 id 는 건너뛴다."""
    from .services import get_setting, set_setting
    prev = get_setting(db, SYNC_KEY)
    prev = prev if isinstance(prev, dict) else {}
    if not ready():
        return {"skipped": "off"}
    try:
        st, data = call("GET", "/adopt-counts")
        items = _parse_counts(data) if st == 200 else None
        if items is None:
            raise Down(f"adopt-counts HTTP {st}", 502)
    except Down as e:
        db.rollback()
        set_setting(db, SYNC_KEY, {**prev, "ok": False, "tried": iso_z(utcnow())})
        db.commit()
        return {"skipped": "down", "error": e.reason[:100]}
    at = utcnow()
    known = set(db.scalars(select(Instructor.user_id).where(Instructor.user_id.in_([g for g, _, _ in items])))) \
        if items else set()
    n = 0
    for gid, adopt, answers in items:
        if gid in known:
            store(db, gid, "chulgeun", adopt, answers, at)
            n += 1
    zeroed = 0
    for r in db.scalars(select(InstructorAdoptCount).where(InstructorAdoptCount.source == "chulgeun")):
        if r.instructor_id not in known and (r.adopt_count or r.answer_count):
            r.adopt_count, r.answer_count, r.synced_at = 0, 0, at
            zeroed += 1
    set_setting(db, SYNC_KEY, {"at": iso_z(at), "ok": True, "n": n})
    db.commit()
    return {"updated": n, "skipped": len(items) - n, "zeroed": zeroed}
