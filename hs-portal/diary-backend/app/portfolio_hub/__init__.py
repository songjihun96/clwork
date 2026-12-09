"""활동형 포트폴리오 허브(기록해).

main.py 와 닿는 곳은 세 군데뿐이다.
  1) `from .portfolio_hub import models` — create_all 전에 표를 등록
  2) `for r in portfolio_hub.routers(): app.include_router(r)`
  3) 탈퇴 시 `portfolio_hub.purge_user(db, user_id)`
"""

from . import models  # noqa: F401  (표 등록)


def routers():
    from . import api_activities, api_admin, api_ai, api_export, api_media, api_public
    # 고정 경로(/activities/from-journal 등)가 /activities/{id} 보다 먼저 잡히도록
    # api_activities 안에서 순서를 지켰다. 모듈끼리는 경로가 겹치지 않는다.
    return [api_activities.router, api_media.router, api_public.router, api_export.router,
            api_ai.router, api_admin.router]


def purge_user(db, user_id: int) -> None:
    """회원 탈퇴 시 포트폴리오 허브 자료와 파일을 지운다(커밋은 부르는 쪽이 한다)."""
    from . import storage
    from .models import (PfActivity, PfAiHistory, PfDraft, PfExport, PfHistory, PfMedia,
                         PfProfile, PfReference, PfShareLink, PfTag)
    for m in db.query(PfMedia).filter(PfMedia.owner_id == user_id).all():
        storage.delete_files(m.storage_key, m.web_key, m.thumb_key)
    for model in (PfMedia, PfTag, PfReference, PfShareLink, PfDraft, PfHistory, PfAiHistory,
                  PfExport, PfProfile):
        db.query(model).filter(model.owner_id == user_id).delete(synchronize_session=False)
    db.query(PfActivity).filter(PfActivity.owner_id == user_id).delete(synchronize_session=False)
