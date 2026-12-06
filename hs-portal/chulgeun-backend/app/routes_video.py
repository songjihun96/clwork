"""출근해 영상(2·3차 범위, 2026-12-06 T-20261206-75e91c).

영상 3개는 시청해에 있다. 주소는 설정 값(settings 'videos', settings_flags.videos)이고 비어 있으면 '준비 중'(ready=false).
'시청해에서 보기'를 누르면 바깥 링크를 열기 전에 POST /open 을 불러 (학생, 영상) 한 번만 남긴다 — 선생님 통계는 학생 수(중복 제외).
스위치(settings_flags 'videos')가 꺼져 있으면 403 '아직 열리지 않은 기능이에요.'(API 약속서 error_rule). 시청해 주소가 정해질 때까지 꺼 둔다.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import settings_flags
from .auth import require_student
from .common import ensure_school_open
from .database import get_db
from .models import Member, VideoView
from .routes_plan import feature_gate

router = APIRouter(prefix="/api/s/videos", tags=["videos"])
_ON = [Depends(feature_gate("videos"))]

DESC = {
    "newcomer": "회사에서 처음 몇 달, 선배·동료와 잘 지내며 일을 배우는 방법",
    "cyber_univ": "일하면서 사이버대학으로 학위를 이어 가는 방법",
    "work_then_study": "먼저 취업하고 나중에 공부를 이어 가는 길(선취업 후 학습)",
}
NOTE = "영상은 시청해에서 열려요. 시청해 이용 방법은 담당 선생님께 확인해 주세요."


def _student(m: Member = Depends(require_student), db: Session = Depends(get_db)) -> Member:
    ensure_school_open(db, m)
    return m


def _url(v: dict) -> str:
    u = str(v.get("url") or "").strip()
    return u if u.startswith("https://") else ""


@router.get("", dependencies=_ON)
def videos(db: Session = Depends(get_db), m: Member = Depends(_student)):
    seen = {k for (k,) in db.query(VideoView.video_key).filter(VideoView.member_id == m.id).all()}
    return {"items": [{"key": v["key"], "title": v.get("title", ""), "desc": v.get("desc") or DESC.get(v["key"], ""),
                       "ready": bool(_url(v)), "watched": v["key"] in seen} for v in settings_flags.videos(db)],
            "note": NOTE}


@router.post("/{key}/open", dependencies=_ON)
def open_video(key: str, db: Session = Depends(get_db), m: Member = Depends(_student)):
    v = next((x for x in settings_flags.videos(db) if x.get("key") == key), None)
    url = _url(v) if v else ""
    if not url:
        raise HTTPException(status_code=404, detail="아직 준비 중이에요.")
    now = datetime.utcnow()
    row = db.query(VideoView).filter(VideoView.member_id == m.id, VideoView.video_key == key).first()
    if row:
        row.last_at = now
    else:
        row = VideoView(member_id=m.id, video_key=key, first_at=now, last_at=now)
        # DB 협의: video_views 에 학교 칸을 두지 않는다. 과도기(s1 models.py 합치기 전 school_id NOT NULL)만 채운다.
        if hasattr(VideoView, "school_id"):
            row.school_id = m.school_id
        db.add(row)
    try:
        db.commit()
    except IntegrityError:   # 두 번 빠르게 눌러 같은 줄이 동시에 들어간 경우 — 이미 셌다
        db.rollback()
    return {"url": url}
