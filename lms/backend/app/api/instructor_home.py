"""강사 홈(관리 첫 화면): 오늘 볼 것 한 화면에.

GET /api/admin/instructor-home
  이용 상태(연회비), 숫자(학습자·강의·이번 달 판매·입금 대기·답 안 한 문의),
  시작 체크리스트(판매자 정보·강의·공개·이용권 상품·첫 화면·학습자), 최근 주문·가입·문의.

관리 권한이 하나라도 있으면 볼 수 있고, 권한 없는 칸은 비워서 보낸다(숫자를 추측하게 두지 않는다).
"""

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import utcnow
from ..core.deps import Principal, principal, tenant_db
from ..core.errors import forbidden
from ..models import Course, Inquiry, Order, Product, Role, SitePage, User, UserRole
from ..services import saas
from ..services import site as site_svc

router = APIRouter(prefix="/api", tags=["instructor-home"])


def _learner_ids(db: Session, tenant_id: int) -> set:
    rid = db.scalar(select(Role.id).where(Role.tenant_id == tenant_id, Role.key == "learner"))
    if not rid:
        return set()
    return set(db.scalars(select(UserRole.user_id).where(UserRole.role_id == rid)))


@router.get("/admin/instructor-home")
def instructor_home(p: Principal = Depends(principal), db: Session = Depends(tenant_db)):
    if not p.perms:
        raise forbidden("관리 권한이 없습니다.")
    t = db.info["tenant"]
    can = lambda *perms: any(x in p.perms for x in perms)  # noqa: E731
    now = utcnow()
    month0 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    out = {"tenant": {"name": t.name, "slug": t.slug}, "billing": None, "stats": {}, "checklist": [], "recent": {}}

    if t.plan_id:
        st = saas.state_of(t, now)
        out["billing"] = {"state": st["state"], "ends_at": st.get("ends_at"), "days_left": st.get("days_left"),
                          "grace_until": st.get("grace_until")}

    learners = _learner_ids(db, t.id)
    active_learners = set(db.scalars(select(User.id).where(User.id.in_(learners or {-1}), User.status == "active"))) if learners else set()
    stats = out["stats"]
    if can("user.read", "user.manage", "analytics.read"):
        stats["learners"] = len(active_learners)
        stats["new_learners_7d"] = db.scalar(select(func.count()).select_from(User).where(
            User.id.in_(active_learners or {-1}), User.created_at >= now - timedelta(days=7))) or 0
    if can("course.manage", "content.manage", "analytics.read"):
        stats["courses"] = db.scalar(select(func.count()).select_from(Course).where(Course.deleted_at.is_(None))) or 0
        stats["courses_published"] = db.scalar(select(func.count()).select_from(Course).where(
            Course.deleted_at.is_(None), Course.status == "published")) or 0
    if can("billing.manage"):
        stats["sales_month"] = int(db.scalar(select(func.coalesce(func.sum(Order.amount - Order.refunded_amount), 0)).where(
            Order.status.in_(("paid", "partial_refunded")), Order.paid_at >= month0)) or 0)
        stats["orders_month"] = db.scalar(select(func.count()).select_from(Order).where(
            Order.status.in_(("paid", "partial_refunded")), Order.paid_at >= month0)) or 0
        stats["awaiting_deposit"] = db.scalar(select(func.count()).select_from(Order).where(Order.status == "awaiting_deposit")) or 0
        stats["products"] = db.scalar(select(func.count()).select_from(Product).where(Product.active.is_(True))) or 0
        out["recent"]["orders"] = [{"id": o.id, "product_name": o.product_name, "amount": o.amount, "status": o.status,
                                    "at": o.paid_at or o.created_at}
                                   for o in db.scalars(select(Order).where(Order.status.in_(("paid", "awaiting_deposit", "partial_refunded", "refunded")))
                                                       .order_by(Order.id.desc()).limit(5))]
    if can("inquiry.manage"):
        stats["open_inquiries"] = db.scalar(select(func.count()).select_from(Inquiry).where(Inquiry.status.in_(("open", "assigned")))) or 0
        out["recent"]["inquiries"] = [{"id": q.id, "title": q.title, "status": q.status, "at": q.created_at}
                                      for q in db.scalars(select(Inquiry).where(Inquiry.status.in_(("open", "assigned")))
                                                          .order_by(Inquiry.id.desc()).limit(5))]
    if can("user.read", "user.manage"):
        out["recent"]["learners"] = [{"id": u.id, "name": u.name, "at": u.created_at}
                                     for u in db.scalars(select(User).where(User.id.in_(active_learners or {-1}))
                                                         .order_by(User.created_at.desc()).limit(5))]

    site_on = site_svc.enabled(db, t)
    home = db.scalar(select(SitePage).where(SitePage.slug == "home"))
    out["site"] = {"enabled": site_on, "home_published": bool(home and home.published is not None), "home_id": home.id if home else None}

    # 시작 체크리스트(강사 기관만): 처음 판매까지 해야 할 일
    if t.plan_id:
        from .billing import _seller_ready
        has_course = (stats.get("courses") if "courses" in stats else db.scalar(select(func.count()).select_from(Course).where(Course.deleted_at.is_(None)))) or 0
        has_pub = db.scalar(select(func.count()).select_from(Course).where(Course.deleted_at.is_(None), Course.status == "published")) or 0
        has_product = db.scalar(select(func.count()).select_from(Product).where(Product.active.is_(True))) or 0
        out["checklist"] = [
            {"key": "seller", "title": "판매자 정보·받을 방법 적기", "done": _seller_ready(db, t), "to": "/admin/sales"},
            {"key": "course", "title": "첫 강의 만들기", "done": has_course > 0, "to": "/admin/courses"},
            {"key": "publish", "title": "강의 공개하기", "done": has_pub > 0, "to": "/admin/courses"},
            {"key": "product", "title": "판매할 이용권 만들기", "done": has_product > 0, "to": "/admin/billing"},
            {"key": "site", "title": "첫 화면 꾸미고 게시하기", "done": out["site"]["home_published"], "to": "/admin/site",
             "note": None if site_on else "사이트 꾸미기 부가 기능 필요"},
            {"key": "learner", "title": "학습자 초대하기", "done": len(active_learners) > 0, "to": "/admin/invitations"},
        ]
    return out
