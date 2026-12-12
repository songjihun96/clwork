"""견적서·영수증 발행 (2026-12-03 사용자 요청: "UDJ처럼 기록해·준비해에서도 견적서, 영수증을
운영실이랑 우리업무에서도 발행 가능했으면").

**한 곳에서 만든다.** 우리업무 화면(/api/work/billing/…)과 운영실 앱(/api/ops-bridge/billing/…, 운영실 서버가
같은 서버 안에서 토큰으로 부른다) 둘 다 이 파일을 쓴다. 번호·발행 기록(work_billing_docs)이 하나라
어디서 냈든 같은 목록에 보인다.

**무엇을 적나.** 세 서비스(우리동네 직업계고·기록해·준비해) 품목을 한 장에 여러 줄 적을 수 있다. 공급자는 세
서비스 모두 특성화고신문(사업자 214-13-75982)이다 — UDJ 견적서·기록해 결제 영수증과 같은 값. 금액은 부가세
포함으로 받고 공급가액 = 합계/1.1(반올림), 부가세 = 나머지(UDJ 견적서와 같은 계산). 견적서에는 UDJ 관리자가
정한 입금 계좌(settings 표 bank_*)를 넣는다. 세금계산서는 여기서 내지 않는다(문서에 안내만).

**채우기.** 학교 계약 원본인 매출표 시트 줄, UDJ 학교 플랜 신청, 기록해 학교 좌석 주문, 준비해 이용권 신청에서
골라 칸을 채운 뒤 고쳐서 낸다. 직접 적어도 된다. 서비스 DB 는 읽기만 한다.

**누가.** 우리업무: 관리자와 특성화고신문 협업기업 계정(학교 계정 발급과 같은 사람들). 운영실: 운영실 멤버 —
운영실 서버가 OPS_BRIDGE_TOKEN 으로 부르고, 발행한 사람 이름을 X-Ops-User 로 넘긴다.

PDF 는 저장하지 않고 기록으로 그때그때 다시 만든다. 잘못 냈으면 지우지 않고 '발행 취소'(사유 남김)한다.
"""

from __future__ import annotations

import hmac
import io
import json
import os
import re
from datetime import date, datetime, timedelta
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import sales_sheet
from .database import engine as work_engine, get_db
from .models import WorkBillingDoc, WorkUser
from .school_issue import can_issue
from .work import current_user

router = APIRouter(prefix="/api/work/billing", tags=["billing"])
bridge = APIRouter(prefix="/api/ops-bridge/billing", tags=["billing-ops"])

KST = timedelta(hours=9)

SUPPLIER = {
    "name": "특성화고신문",
    "biz_no": "214-13-75982",
    "ceo": "강승구",
    "address": "경기도 양주시 고암동 128-2 대영빌딩 4층 4-1호",
    "tel": "070-7867-7970",
    "email": "news@sinmoon.net",
}
SERVICES = {"udj": "우리동네 직업계고", "diary": "기록해", "readyhae": "준비해", "etc": "기타"}
KIND_LABEL = {"quote": "견적서", "receipt": "영수증"}
PAY_METHODS = ("계좌 입금", "카드", "현금", "기타")
UDJ_PLAN = {"free": "무료", "basic": "베이직", "premium": "프리미엄", "platinum": "프리미엄"}
ORDER_STATUS = {"pending": "입금 대기", "paid": "입금 확인", "approved": "승인", "rejected": "거절",
                "expired": "만료"}
DIARY_PRODUCT = {"essay": "자기소개서", "research": "연구"}
READY_PLAN = {"flat": "학교 정액제", "per_student": "학생 인원제"}
READY_STATUS = {"received": "접수", "contacted": "연락함", "paid": "입금 확인", "done": "개통", "cancelled": "취소"}
SITE_SERVICE = {"우리동네 직업계고": "udj", "기록해": "diary", "준비해": "readyhae"}


def _env(name: str) -> str:
    return (os.getenv(name, "") or "").split("#", 1)[0].strip()


def kst_today() -> date:
    return (datetime.utcnow() + KST).date()


# ─────────────────────────────────────────────────────────────────────────────
# 금액
# ─────────────────────────────────────────────────────────────────────────────

def split_vat(total: int) -> tuple:
    supply = int(round(total / 1.1))
    return supply, total - supply


_DIG = "영일이삼사오육칠팔구"


def won_words(n: int) -> str:
    """1320000 → '일백삼십이만'. 문서의 '금 ○○원정' 에 쓴다(숫자를 고쳐 쓰기 어렵게)."""
    if n <= 0:
        return "영"
    out = []
    for gi, big in enumerate(("", "만", "억", "조")):
        g = (n // (10000 ** gi)) % 10000
        if not g:
            continue
        part = ""
        for di, small in enumerate(("천", "백", "십", "")):
            d = (g // (10 ** (3 - di))) % 10
            if d:
                part += _DIG[d] + small
        out.append(part + big)
    return "".join(reversed(out))


# ─────────────────────────────────────────────────────────────────────────────
# 입력
# ─────────────────────────────────────────────────────────────────────────────

class ItemIn(BaseModel):
    service: str = Field("etc", max_length=10)
    name: str = Field(..., min_length=1, max_length=80)
    spec: str = Field("", max_length=60)          # 기간·인원 등
    qty: int = Field(1, ge=1, le=100000)
    unit_price: int = Field(..., ge=0, le=1_000_000_000)


class DocIn(BaseModel):
    kind: str = Field(..., pattern="^(quote|receipt)$")
    school_name: str = Field(..., min_length=1, max_length=120)
    udj_school_id: Optional[int] = None
    school_address: str = Field("", max_length=200)
    recipient_name: str = Field("", max_length=60)
    recipient_email: str = Field("", max_length=120)
    items: List[ItemIn] = Field(..., min_length=1, max_length=12)
    issue_date: str = ""                          # 비면 오늘
    valid_days: int = Field(30, ge=1, le=365)     # 견적 유효기간
    paid_on: str = ""                             # 영수: 받은 날(필수)
    pay_method: str = Field("계좌 입금", max_length=20)
    note: str = Field("", max_length=500)
    source: str = Field("", max_length=120)


class CancelIn(BaseModel):
    reason: str = Field(..., min_length=2, max_length=200)


def _day(s: str, label: str) -> Optional[date]:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return sales_sheet.parse_day(s)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{label}을(를) 날짜로 읽지 못했습니다: {s}")


def _clean_items(items: List[ItemIn]) -> List[dict]:
    out = []
    for it in items:
        svc = it.service if it.service in SERVICES else "etc"
        out.append({"service": svc, "name": it.name.strip(), "spec": it.spec.strip(), "qty": it.qty,
                    "unit_price": it.unit_price, "amount": it.qty * it.unit_price})
    return out


def _next_no(db: Session, kind: str, day: date) -> str:
    prefix = ("Q" if kind == "quote" else "R") + day.strftime("%y%m%d") + "-"
    last = (db.query(WorkBillingDoc.doc_no).filter(WorkBillingDoc.doc_no.like(prefix + "%"))
            .order_by(WorkBillingDoc.doc_no.desc()).first())
    seq = int(last[0].rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{seq:03d}"


def create_doc(db: Session, body: DocIn, via: str, by_id: Optional[int], by_name: str) -> WorkBillingDoc:
    items = _clean_items(body.items)
    total = sum(x["amount"] for x in items)
    if total <= 0:
        raise HTTPException(status_code=400, detail="합계 금액이 0원입니다. 단가를 확인해 주세요.")
    issue = _day(body.issue_date, "발행일") or kst_today()
    paid = _day(body.paid_on, "받은 날")
    if body.kind == "receipt":
        if not paid:
            raise HTTPException(status_code=400, detail="영수증에는 돈을 받은 날을 적어야 합니다.")
        if paid > kst_today():
            raise HTTPException(status_code=400, detail="받은 날이 오늘보다 뒤입니다. 아직 안 받았으면 견적서를 내 주세요.")
        if body.pay_method not in PAY_METHODS:
            raise HTTPException(status_code=400, detail="결제 방법을 다시 골라 주세요.")
    email = body.recipient_email.strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=400, detail="담당자 이메일 형식을 확인해 주세요.")
    for _ in range(5):
        d = WorkBillingDoc(
            doc_no=_next_no(db, body.kind, issue), kind=body.kind,
            services=",".join(s for s in SERVICES if any(x["service"] == s for x in items)),
            school_name=body.school_name.strip(), udj_school_id=body.udj_school_id,
            school_address=body.school_address.strip(), recipient_name=body.recipient_name.strip(),
            recipient_email=email, items=json.dumps(items, ensure_ascii=False), total=total,
            issue_date=issue.isoformat(),
            valid_until=(issue + timedelta(days=body.valid_days)).isoformat() if body.kind == "quote" else "",
            paid_on=paid.isoformat() if (paid and body.kind == "receipt") else "",
            pay_method=body.pay_method if body.kind == "receipt" else "",
            note=body.note.strip(), source=body.source.strip(), issued_via=via,
            issued_by=by_id, issued_by_name=(by_name or "")[:60])
        db.add(d)
        try:
            db.commit()
            db.refresh(d)
            return d
        except IntegrityError:      # 같은 순간 두 사람이 같은 번호 — 다음 번호로 다시
            db.rollback()
    raise HTTPException(status_code=409, detail="문서 번호를 정하지 못했습니다. 다시 눌러 주세요.")


def doc_out(d: WorkBillingDoc) -> dict:
    items = json.loads(d.items or "[]")
    supply, vat = split_vat(d.total)
    return {
        "id": d.id, "doc_no": d.doc_no, "kind": d.kind, "kind_label": KIND_LABEL.get(d.kind, d.kind),
        "services": [s for s in (d.services or "").split(",") if s],
        "service_labels": [SERVICES.get(s, s) for s in (d.services or "").split(",") if s],
        "school_name": d.school_name, "udj_school_id": d.udj_school_id, "school_address": d.school_address,
        "recipient_name": d.recipient_name, "recipient_email": d.recipient_email,
        "items": items, "total": d.total, "supply": supply, "vat": vat,
        "issue_date": d.issue_date, "valid_until": d.valid_until, "paid_on": d.paid_on,
        "pay_method": d.pay_method, "note": d.note, "source": d.source,
        "issued_via": "운영실" if d.issued_via == "ops" else "우리업무", "issued_by": d.issued_by_name,
        "created_at": (d.created_at + KST).strftime("%Y-%m-%d %H:%M") if d.created_at else "",
        "canceled": bool(d.canceled_at), "cancel_reason": d.cancel_reason, "canceled_by": d.canceled_by_name,
        "canceled_at": (d.canceled_at + KST).strftime("%Y-%m-%d %H:%M") if d.canceled_at else "",
        "filename": f"{KIND_LABEL.get(d.kind, d.kind)}_{d.doc_no}_{d.school_name}.pdf",
    }


def list_docs(db: Session, kind: str = "", q: str = "", limit: int = 200) -> List[dict]:
    qs = db.query(WorkBillingDoc)
    if kind in KIND_LABEL:
        qs = qs.filter(WorkBillingDoc.kind == kind)
    if q.strip():
        like = f"%{q.strip()}%"
        qs = qs.filter((WorkBillingDoc.school_name.like(like)) | (WorkBillingDoc.doc_no.like(like)))
    return [doc_out(d) for d in qs.order_by(WorkBillingDoc.id.desc()).limit(max(1, min(limit, 500))).all()]


def cancel_doc(db: Session, doc_id: int, reason: str, by_name: str) -> WorkBillingDoc:
    d = db.get(WorkBillingDoc, doc_id)
    if not d:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    if d.canceled_at:
        raise HTTPException(status_code=400, detail="이미 발행 취소한 문서입니다.")
    d.canceled_at = datetime.utcnow()
    d.cancel_reason = reason.strip()[:200]
    d.canceled_by_name = (by_name or "")[:60]
    db.commit()
    return d


# ─────────────────────────────────────────────────────────────────────────────
# 서비스 DB (읽기만)
# ─────────────────────────────────────────────────────────────────────────────

_ENG: dict = {}


def _engine(key: str):
    """udj = 이 서비스와 같은 DB(따로 적으면 그것), diary·readyhae = 주소를 넣어야 읽는다."""
    if key in _ENG:
        return _ENG[key]
    env = {"udj": "SALES_UDJ_DATABASE_URL", "diary": "SALES_DIARY_DATABASE_URL",
           "readyhae": "SALES_READYHAE_DATABASE_URL"}[key]
    url = _env(env)
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    eng = create_engine(url, pool_pre_ping=True, pool_size=2, max_overflow=0) if url else (
        work_engine if key == "udj" else None)
    _ENG[key] = eng
    return eng


def _rows(key: str, sql: str, **params) -> List[dict]:
    eng = _engine(key)
    if eng is None:
        return []
    try:
        with eng.connect() as c:
            return [dict(r._mapping) for r in c.execute(text(sql), params)]
    except Exception as e:  # noqa: BLE001 — 한 곳을 못 읽어도 나머지 후보는 보여 준다
        print(f"[우리업무] 견적·영수 후보 읽기 실패({key}): {e!r}", flush=True)
        return []


def bank_info() -> dict:
    """UDJ 관리자가 정한 입금 계좌(UDJ 견적서와 같은 값)."""
    rows = _rows("udj", "SELECT key, value FROM settings WHERE key LIKE 'bank_%'")
    got = {r["key"][5:]: (r["value"] or "") for r in rows}
    return {"bank_name": got.get("bank_name", ""), "bank_account": got.get("bank_account", ""),
            "bank_holder": got.get("bank_holder", "") or SUPPLIER["name"]}


def search_schools(q: str) -> List[dict]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    return [{"id": r["id"], "name": r["name"], "address": r.get("address") or "", "region": r.get("region") or ""}
            for r in _rows("udj", "SELECT id, name, address, region FROM schools WHERE name LIKE :q "
                                  "ORDER BY name LIMIT 20", q=f"%{q}%")]


def _udj_school_by_name(name: str) -> Optional[dict]:
    rows = _rows("udj", "SELECT id, name, address FROM schools WHERE name = :n LIMIT 2", n=name)
    return rows[0] if len(rows) == 1 else None


def _iso(v) -> str:
    if not v:
        return ""
    if isinstance(v, str):
        return v[:10]
    if isinstance(v, datetime):
        return (v + KST).date().isoformat()
    return v.isoformat()[:10]


def sources(q: str = "") -> List[dict]:
    """채우기 후보. 최근 것부터, 출처마다 최대 30건."""
    q = (q or "").strip()
    like = f"%{q}%"
    out: List[dict] = []

    # 1) 매출표 시트(학교 계약 원본)
    for r in reversed(sales_sheet.contract_rows()):
        if q and q not in r["school"]:
            continue
        if sum(1 for x in out if x["src"] == "sheet") >= 30:
            break
        if r["split"]:
            items = [{"service": SITE_SERVICE.get(site, "etc"), "name": f"{site} 학교 이용", "spec": "",
                      "qty": 1, "unit_price": v} for site, v in r["split"]]
            if sum(v for _, v in r["split"]) != r["amount"]:
                items.append({"service": "etc", "name": "학교 계약(조정)", "spec": "", "qty": 1,
                              "unit_price": max(0, r["amount"] - sum(v for _, v in r["split"]))})
        else:
            items = [{"service": "etc", "name": "학교 계약(우리동네 직업계고·기록해·준비해)", "spec": "",
                      "qty": 1, "unit_price": r["amount"]}]
        sch = _udj_school_by_name(r["school"]) or {}
        out.append({"key": f"sheet:{r['row']}", "src": "sheet", "src_label": "매출표",
                    "title": f"{r['school']} · 계약 {r['amount']:,}원",
                    "status": f"입금 {r['day'].isoformat()}" if r["day"] else "입금 전",
                    "school_name": r["school"], "udj_school_id": sch.get("id"),
                    "school_address": sch.get("address") or "",
                    "recipient_name": "", "recipient_email": "", "paid_on": r["day"].isoformat() if r["day"] else "",
                    "items": items, "source": f"매출표 {r['row']}행"})

    # 2) UDJ 학교 플랜 신청
    for r in _rows("udj", """SELECT p.id, p.school_id, s.name, s.address, CAST(p.plan AS TEXT) AS plan, p.months,
                                    p.amount, CAST(p.status AS TEXT) AS status, p.tax_manager, p.tax_email,
                                    p.created_at, p.paid_at
                             FROM plan_orders p JOIN schools s ON s.id = p.school_id
                             WHERE s.name LIKE :q ORDER BY p.id DESC LIMIT 30""", q=like):
        months = max(int(r["months"] or 1), 1)
        plan = UDJ_PLAN.get(r["plan"], r["plan"])
        out.append({"key": f"udj:{r['id']}", "src": "udj", "src_label": "우리동네 직업계고 플랜 신청",
                    "title": f"{r['name']} · {plan} {months}개월 {int(r['amount'] or 0):,}원",
                    "status": ORDER_STATUS.get(r["status"], r["status"]) + f" · 신청 {_iso(r['created_at'])}",
                    "school_name": r["name"], "udj_school_id": r["school_id"], "school_address": r["address"] or "",
                    "recipient_name": r["tax_manager"] or "", "recipient_email": r["tax_email"] or "",
                    "paid_on": _iso(r["paid_at"]),
                    "items": [{"service": "udj", "name": f"우리동네 직업계고 {plan} 플랜 노출 서비스",
                               "spec": f"{months}개월", "qty": 1, "unit_price": int(r["amount"] or 0)}],
                    "source": f"UDJ 플랜 신청 #{r['id']}"})

    # 3) 기록해 학교 좌석 주문
    for r in _rows("diary", """SELECT id, school_id, school_name, product, seats, approved_seats, unit_price,
                                      discount_percent, months, amount, CAST(status AS TEXT) AS status,
                                      requester_email, created_at, paid_at
                               FROM seat_orders WHERE school_name LIKE :q ORDER BY id DESC LIMIT 30""", q=like):
        seats = int(r["approved_seats"] or r["seats"] or 0)
        amount = int(r["amount"] or 0)
        prod = DIARY_PRODUCT.get(r["product"], r["product"])
        sch = {"address": ""}
        if r["school_id"]:
            got = _rows("udj", "SELECT address FROM schools WHERE id = :i", i=r["school_id"])
            sch = got[0] if got else sch
        exact = seats and amount % seats == 0
        out.append({"key": f"diary:{r['id']}", "src": "diary", "src_label": "기록해 학교 좌석 주문",
                    "title": f"{r['school_name']} · {prod} {seats}명 {amount:,}원",
                    "status": ORDER_STATUS.get(r["status"], r["status"]) + f" · 신청 {_iso(r['created_at'])}",
                    "school_name": r["school_name"], "udj_school_id": r["school_id"],
                    "school_address": sch.get("address") or "",
                    "recipient_name": "", "recipient_email": r["requester_email"] or "",
                    "paid_on": _iso(r["paid_at"]),
                    "items": [{"service": "diary", "name": f"기록해 학교 이용권({prod})",
                               "spec": f"{int(r['months'] or 12)}개월"
                                       + (f" · 할인 {r['discount_percent']}%" if r["discount_percent"] else ""),
                               "qty": seats if exact else 1,
                               "unit_price": amount // seats if exact else amount}],
                    "source": f"기록해 좌석 주문 #{r['id']}"})

    # 4) 준비해 이용권 신청(연락처는 준비해에서 암호화돼 있어 담당자 이름·직책만)
    for r in _rows("readyhae", """SELECT id, udj_school_id, school_name, plan, students, amount, status,
                                         contact_name, contact_title, created_at, updated_at
                                  FROM license_applications WHERE school_name LIKE :q
                                  ORDER BY id DESC LIMIT 30""", q=like):
        amount = int(r["amount"] or 0)
        plan = READY_PLAN.get(r["plan"], r["plan"])
        sch = {"address": ""}
        if r["udj_school_id"]:
            got = _rows("udj", "SELECT address FROM schools WHERE id = :i", i=r["udj_school_id"])
            sch = got[0] if got else sch
        who = " ".join(x for x in (r["contact_title"] or "", r["contact_name"] or "") if x)
        out.append({"key": f"readyhae:{r['id']}", "src": "readyhae", "src_label": "준비해 이용권 신청",
                    "title": f"{r['school_name']} · {plan}" + (f" {r['students']}명" if r["students"] else "")
                             + f" {amount:,}원",
                    "status": READY_STATUS.get(r["status"], r["status"]) + f" · 신청 {_iso(r['created_at'])}",
                    "school_name": r["school_name"], "udj_school_id": r["udj_school_id"],
                    "school_address": sch.get("address") or "", "recipient_name": who, "recipient_email": "",
                    "paid_on": _iso(r["updated_at"]) if r["status"] in ("paid", "done") else "",
                    "items": [{"service": "readyhae", "name": f"준비해 학교 이용권({plan})",
                               "spec": "1년" + (f" · {r['students']}명" if r["students"] else ""),
                               "qty": 1, "unit_price": amount}],
                    "source": f"준비해 이용권 신청 #{r['id']}"})
    return out


# ─────────────────────────────────────────────────────────────────────────────
# PDF
# ─────────────────────────────────────────────────────────────────────────────

def render_pdf(d: WorkBillingDoc) -> bytes:
    from .payroll import _font
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        raise HTTPException(status_code=500, detail="PDF 라이브러리가 없습니다(reportlab).")
    font = _font()
    o = doc_out(d)
    quote_ = d.kind == "quote"
    title = "견 적 서" if quote_ else "영 수 증"
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=f"{o['kind_label']} {d.doc_no} {d.school_name}",
                            author=SUPPLIER["name"])
    S = lambda size, **kw: ParagraphStyle("s", fontName=font, fontSize=size, leading=size * 1.45, **kw)  # noqa: E731
    P = lambda t, size=9.5, **kw: Paragraph(t, S(size, **kw))  # noqa: E731
    esc = lambda s: (str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))  # noqa: E731
    won = lambda n: f"{int(n):,}"  # noqa: E731
    ymd = lambda s: (f"{s[:4]}년 {int(s[5:7])}월 {int(s[8:10])}일" if s and len(s) >= 10 else "-")  # noqa: E731
    line = colors.HexColor("#8a8f98")
    head_bg = colors.HexColor("#eef1f5")
    W = A4[0] - 32 * mm

    flow = []
    if o["canceled"]:
        flow.append(P(f"<b>발행 취소된 문서입니다</b> ({esc(o['canceled_at'])} · {esc(o['cancel_reason'])})",
                      10, textColor=colors.HexColor("#c0392b"), alignment=1))
        flow.append(Spacer(1, 3 * mm))
    flow += [P(title, 24, alignment=1), Spacer(1, 2 * mm),
             P(f"문서 번호 {esc(d.doc_no)} · 발행일 {ymd(d.issue_date)}", 9, alignment=1,
               textColor=colors.HexColor("#555555")), Spacer(1, 6 * mm)]

    # 받는 쪽(왼쪽) · 공급자(오른쪽)
    left = [[P(f"<b>{esc(d.school_name)}</b> 귀하", 12)]]
    if d.school_address:
        left.append([P(esc(d.school_address), 8.5, textColor=colors.HexColor("#555555"))])
    if d.recipient_name:
        left.append([P(f"담당 {esc(d.recipient_name)}", 9)])
    if d.recipient_email:
        left.append([P(esc(d.recipient_email), 9)])
    left.append([Spacer(1, 3 * mm)])
    left.append([P("아래와 같이 견적합니다." if quote_ else "아래 금액을 정히 영수합니다.", 10)])
    sup = Table([
        [P("공<br/>급<br/>자", 9, alignment=1), P("등록번호", 8.5), P(SUPPLIER["biz_no"], 9.5)],
        ["", P("상호", 8.5), P(f"{SUPPLIER['name']}", 9.5)],
        ["", P("대표자", 8.5), P(f"{SUPPLIER['ceo']} (인)", 9.5)],
        ["", P("주소", 8.5), P(SUPPLIER["address"], 8.5)],
        ["", P("연락처", 8.5), P(f"{SUPPLIER['tel']} · {SUPPLIER['email']}", 8.5)],
    ], colWidths=[9 * mm, 17 * mm, 60 * mm])
    sup.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, line), ("SPAN", (0, 0), (0, -1)),
                             ("BACKGROUND", (0, 0), (1, -1), head_bg), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
    top = Table([[Table(left, colWidths=[W - 90 * mm]), sup]], colWidths=[W - 88 * mm, 88 * mm])
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, 0), 0)]))
    flow += [top, Spacer(1, 6 * mm)]

    total = Table([[P("합계 금액<br/>(부가세 포함)", 9.5, alignment=1),
                    P(f"<b>금 {won_words(d.total)}원정</b> &nbsp; (₩{won(d.total)})", 13)]],
                  colWidths=[30 * mm, W - 30 * mm])
    total.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.8, line), ("BACKGROUND", (0, 0), (0, 0), head_bg),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    flow += [total, Spacer(1, 5 * mm)]

    rows = [[P("서비스", 8.5, alignment=1), P("품목", 8.5, alignment=1), P("규격·기간", 8.5, alignment=1),
             P("수량", 8.5, alignment=1), P("단가", 8.5, alignment=1), P("금액", 8.5, alignment=1)]]
    for it in o["items"]:
        rows.append([P(SERVICES.get(it["service"], "기타") if it["service"] != "etc" else "-", 8.5, alignment=1),
                     P(esc(it["name"]), 9), P(esc(it["spec"]) or "-", 8.5, alignment=1),
                     P(won(it["qty"]), 9, alignment=2), P(won(it["unit_price"]), 9, alignment=2),
                     P(won(it["amount"]), 9, alignment=2)])
    n_items = len(rows)
    rows += [["", "", "", "", P("공급가액", 8.5, alignment=2), P(won(o["supply"]), 9, alignment=2)],
             ["", "", "", "", P("부가세(10%)", 8.5, alignment=2), P(won(o["vat"]), 9, alignment=2)],
             ["", "", "", "", P("<b>합계</b>", 9, alignment=2), P(f"<b>{won(d.total)}</b>", 9.5, alignment=2)]]
    tbl = Table(rows, colWidths=[27 * mm, W - 27 * mm - 26 * mm - 14 * mm - 22 * mm - 25 * mm, 26 * mm,
                                 14 * mm, 22 * mm, 25 * mm], repeatRows=1)
    tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, n_items - 1), 0.6, line), ("BACKGROUND", (0, 0), (-1, 0), head_bg),
        ("BOX", (4, n_items), (-1, -1), 0.6, line), ("INNERGRID", (4, n_items), (-1, -1), 0.6, line),
        ("BACKGROUND", (4, n_items), (4, -1), head_bg), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    flow += [tbl, Spacer(1, 6 * mm)]

    info = []
    if quote_:
        b = bank_info()
        info.append(("유효기간", f"{ymd(d.valid_until)}까지"))
        if b["bank_name"] or b["bank_account"]:
            info.append(("입금 계좌", f"{b['bank_name']} {b['bank_account']} (예금주 {b['bank_holder']})"))
        info.append(("세금계산서", "입금 확인 뒤 담당자 이메일로 발행해 드립니다."))
    else:
        info.append(("받은 날", ymd(d.paid_on)))
        info.append(("결제 방법", d.pay_method or "-"))
    if d.note:
        info.append(("비고", d.note))
    box = Table([[P(k, 8.5), P(esc(v), 9)] for k, v in info], colWidths=[24 * mm, W - 24 * mm])
    box.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, line), ("BACKGROUND", (0, 0), (0, -1), head_bg),
                             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    flow += [box, Spacer(1, 8 * mm)]
    if not quote_:
        flow.append(P(f"{ymd(d.issue_date)}", 10, alignment=1))
        flow.append(Spacer(1, 2 * mm))
        flow.append(P(f"{SUPPLIER['name']} 대표 {SUPPLIER['ceo']} (인)", 11, alignment=1))
        flow.append(Spacer(1, 6 * mm))
    flow.append(P(f"문의 {SUPPLIER['tel']} · {SUPPLIER['email']}", 8, textColor=colors.HexColor("#777777"),
                  alignment=1))
    doc.build(flow)
    return buf.getvalue()


def pdf_response(d: WorkBillingDoc) -> Response:
    name = doc_out(d)["filename"]
    return Response(content=render_pdf(d), media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=\"billing.pdf\"; filename*=UTF-8''{quote(name)}"})


def _get(db: Session, doc_id: int) -> WorkBillingDoc:
    d = db.get(WorkBillingDoc, doc_id)
    if not d:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    return d


# ─────────────────────────────────────────────────────────────────────────────
# 우리업무 화면
# ─────────────────────────────────────────────────────────────────────────────

def billing_user(user: WorkUser = Depends(current_user), db: Session = Depends(get_db)) -> WorkUser:
    if not can_issue(db, user):
        raise HTTPException(status_code=403, detail="견적서·영수증 발행 권한이 없습니다.")
    return user


@router.get("/access")
def access(user: WorkUser = Depends(current_user), db: Session = Depends(get_db)):
    return {"ok": can_issue(db, user)}


@router.get("/docs")
def w_list(kind: str = "", q: str = "", user: WorkUser = Depends(billing_user), db: Session = Depends(get_db)):
    return list_docs(db, kind, q)


@router.post("/docs")
def w_create(body: DocIn, user: WorkUser = Depends(billing_user), db: Session = Depends(get_db)):
    return doc_out(create_doc(db, body, "work", user.id, user.name))


@router.get("/docs/{doc_id}/pdf")
def w_pdf(doc_id: int, user: WorkUser = Depends(billing_user), db: Session = Depends(get_db)):
    return pdf_response(_get(db, doc_id))


@router.post("/docs/{doc_id}/cancel")
def w_cancel(doc_id: int, body: CancelIn, user: WorkUser = Depends(billing_user), db: Session = Depends(get_db)):
    return doc_out(cancel_doc(db, doc_id, body.reason, user.name))


@router.get("/sources")
def w_sources(q: str = "", user: WorkUser = Depends(billing_user)):
    return sources(q)


@router.get("/schools")
def w_schools(q: str = "", user: WorkUser = Depends(billing_user)):
    return search_schools(q)


# ─────────────────────────────────────────────────────────────────────────────
# 운영실 창구 — 운영실 서버(같은 서버)가 OPS_BRIDGE_TOKEN 으로 부른다
# ─────────────────────────────────────────────────────────────────────────────

def ops_caller(authorization: str = Header(""), x_ops_user: str = Header("")) -> str:
    token = _env("OPS_BRIDGE_TOKEN")
    got = authorization[7:] if authorization.startswith("Bearer ") else ""
    if len(token) < 24 or not hmac.compare_digest(got, token):
        raise HTTPException(status_code=404, detail="Not Found")
    from urllib.parse import unquote
    name = unquote(x_ops_user or "").strip()[:50]
    return f"{name} (운영실)" if name else "운영실"


@bridge.get("/docs")
def o_list(kind: str = "", q: str = "", who: str = Depends(ops_caller), db: Session = Depends(get_db)):
    return list_docs(db, kind, q)


@bridge.post("/docs")
def o_create(body: DocIn, who: str = Depends(ops_caller), db: Session = Depends(get_db)):
    return doc_out(create_doc(db, body, "ops", None, who))


@bridge.get("/docs/{doc_id}/pdf")
def o_pdf(doc_id: int, who: str = Depends(ops_caller), db: Session = Depends(get_db)):
    return pdf_response(_get(db, doc_id))


@bridge.post("/docs/{doc_id}/cancel")
def o_cancel(doc_id: int, body: CancelIn, who: str = Depends(ops_caller), db: Session = Depends(get_db)):
    return doc_out(cancel_doc(db, doc_id, body.reason, who))


@bridge.get("/sources")
def o_sources(q: str = "", who: str = Depends(ops_caller)):
    return sources(q)


@bridge.get("/schools")
def o_schools(q: str = "", who: str = Depends(ops_caller)):
    return search_schools(q)
