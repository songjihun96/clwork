"""개인 이용권 결제 영수증 메일(2026-11-22 사용자 요청).

개인 결제가 확정되어 이용권이 붙는 순간(카드 승인 · 관리자 입금 확인) 신청한 계정 메일로 보낸다.
결제 확인용 영수증이다 — 카드는 토스 카드 영수증 링크를 같이 넣는다.
"""
from __future__ import annotations

import threading
from datetime import timedelta
from html import escape

SELLER = "특성화고신문"
CEO = "강승구"
BIZ_NO = "214-13-75982"
CONTACT = "news@sinmoon.net · 070-7867-7970"
SITE = "https://diary.ggm.kr"


def _kst(dt):
    return dt + timedelta(hours=9) if dt else None


def compose(o, name: str, expires_at, plan_label: str):
    """(제목, 글 본문, HTML 본문). o = SubscriptionOrder, expires_at = 이용권이 끝나는 시각(UTC)."""
    paid = _kst(o.paid_at)
    last_day = _kst(expires_at - timedelta(microseconds=1)) if expires_at else None
    method = "카드 결제" if o.pay_method == "card" else "계좌 입금"
    rows = [
        ("주문 번호", o.order_uid or str(o.id)),
        ("상품", f"기록해 {plan_label}"),
        ("결제 금액", f"{int(o.amount or 0):,}원 (부가세 포함)"),
        ("결제 방법", method + (f" · 입금자명 {o.depositor_name}" if o.pay_method == "bank" and o.depositor_name else "")),
        ("결제일", paid.strftime("%Y년 %m월 %d일 %H:%M") if paid else "-"),
        ("이용 기간", f"{last_day.strftime('%Y년 %m월 %d일')}까지" if last_day else "-"),
    ]
    if o.applicant_name:
        rows.append(("신청자", o.applicant_name))
    who = f"{name}님, " if name else ""
    title = "결제가 완료되었습니다"
    lead = f"{who}기록해 이용권 결제가 완료되어 이용권이 열렸어요. 아래는 결제 영수증입니다."
    seller = f"판매자 {SELLER} · 대표 {CEO} · 사업자등록번호 {BIZ_NO}"

    text = "\n".join([lead, ""] + [f"{k}: {v}" for k, v in rows]) + "\n"
    if o.receipt_url:
        text += f"카드 영수증: {o.receipt_url}\n"
    text += (f"\n기록해 열기: {SITE}\n\n{seller}\n문의 {CONTACT}\n"
             "현금영수증·세금계산서가 필요하거나 결제 내용이 다르면 위 연락처로 알려 주세요.\n")

    trs = "".join(
        f'<tr><td style="padding:8px 10px;color:#6b7280;white-space:nowrap;border-bottom:1px solid #eee">'
        f'{escape(k)}</td><td style="padding:8px 10px;border-bottom:1px solid #eee"><b>{escape(v)}</b></td></tr>'
        for k, v in rows)
    receipt_btn = (
        f'<a href="{escape(o.receipt_url)}" style="display:inline-block;margin:0 8px 8px 0;background:#fff;'
        'color:#b42800;border:1px solid #b42800;text-decoration:none;padding:10px 16px;border-radius:10px;'
        'font-weight:700">카드 영수증 보기</a>' if o.receipt_url else "")
    html = (
        '<div style="font-family:-apple-system,\'Apple SD Gothic Neo\',\'Malgun Gothic\',sans-serif;'
        'max-width:520px;margin:0 auto;padding:24px;color:#1f2937;font-size:15px">'
        f'<h2 style="margin:0 0 6px;font-size:20px">{escape(title)}</h2>'
        '<p style="margin:0 0 14px;color:#6b7280;font-size:13px">기록해 결제 영수증</p>'
        f'<p style="margin:0 0 14px;line-height:1.7">{escape(lead)}</p>'
        f'<table style="width:100%;border-collapse:collapse;font-size:14px;margin:0 0 18px">{trs}</table>'
        f'<p style="margin:0 0 18px">{receipt_btn}'
        f'<a href="{SITE}" style="display:inline-block;margin:0 8px 8px 0;background:#b42800;color:#fff;'
        'text-decoration:none;padding:10px 16px;border-radius:10px;font-weight:700">기록해 열기</a></p>'
        '<p style="margin:18px 0 0;font-size:12.5px;color:#6b7280;line-height:1.6">'
        f'{escape(seller)}<br>문의 {escape(CONTACT)}<br>'
        '현금영수증·세금계산서가 필요하거나 결제 내용이 다르면 위 연락처로 알려 주세요.</p></div>')
    return f"[기록해] {title} (영수증)", text, html


def _send(email, subject, text, html):
    from . import mailer

    if not email or not mailer.is_ready():
        return False
    ok, err = mailer.send(email, subject, text, html=html)
    if not ok:
        print(f"[결제 영수증 메일] {email} 실패: {err}", flush=True)
    return ok


def send_receipt(db, o) -> bool:
    """이용권이 붙은 주문의 영수증을 신청 계정 메일로(뒤에서 보냄). 보낼 곳이 없으면 False."""
    from .main import personal_plan_label
    from .models import Subscription, User

    u = db.get(User, o.user_id) if o.user_id else None
    email = (u.email if u else "") or o.user_email or ""
    if not email:
        return False
    sub = db.query(Subscription).filter(Subscription.user_id == o.user_id).first()
    subject, text, html = compose(o, (u.name if u else "") or "", sub.expires_at if sub else None,
                                  personal_plan_label(o.months))
    threading.Thread(target=_send, args=(email, subject, text, html), daemon=True).start()
    return True
