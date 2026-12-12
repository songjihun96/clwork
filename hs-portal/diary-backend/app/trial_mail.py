"""이용 기간 안내 메일(2026-11-22 사용자 결정 — 문자 말고 메일).

앱 밖에서 보내는 메일이라 웹 신청 페이지 링크를 넣어도 스토어 결제 규정에 걸리지 않는다.
판매 권유가 아니라 이용 상태 안내(정보성)로 쓴다 — 단추 이름도 '개인 가입자 이용 방법'
(사용자 결정), 할인·권유 문구 없음. 2026-11-22: 단추를 '이용권 결제하기'로 바꾸고 결제 화면(/subscribe,
로그인 뒤 바로 열림)으로 바로 보낸다(사용자 요청). 서비스 금액·환불 규정 링크는 아래에 작게. 보내는 때(app/trial_reminders.py 가 하루 한 번, 푸시와 함께):
  · 무료 체험 끝나기 일주일 전, 끝난 날
  · 무료 체험·개인 이용권·학교 이용권이 3일·2일·1일 남았을 때 매일 — 기록 내려받기·기간 연장 안내
  · 이용권 없이 '일지 작성 시작하기'를 누르거나 일지를 쓰려다 막혔을 때(학교 코드 학생 제외, 하루에 한 번)
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta
from html import escape

SITE = "https://diary.ggm.kr"
PRICING_URL = f"{SITE}/pricing"
PAY_URL = f"{SITE}/subscribe"       # 로그인 안 했으면 로그인 뒤 이 화면으로 돌아온다(Guard ?next=)
MY_RECORDS_URL = f"{SITE}/my-records"
BUTTON = "이용권 결제하기"
DOWNLOAD = "내 기록 내려받기"
CONTACT = "news@sinmoon.net · 070-7867-7970"
LOCKED_STAGE = -1                 # TrialReminder.stage — '막혔을 때' 메일 기록
LOCKED_EVERY = timedelta(days=1)  # 막혔을 때 메일은 하루에 한 번(학생이 직접 누르므로 2026-11-22 7일→1일)


def _md(last_day: str) -> str:
    return f"{int(last_day[5:7])}월 {int(last_day[8:10])}일" if last_day and len(last_day) >= 10 else ""


def pay_url_for(user) -> str:
    """그 학생의 결제 링크(로그인 없이 결제 화면만). 만들 수 없으면 로그인 결제 화면."""
    try:
        from .auth import create_pay_link_token

        return f"{SITE}/pay/{create_pay_link_token(user)}"
    except Exception:  # noqa: BLE001
        return PAY_URL


def compose(kind, name: str = "", last_day: str = "", days_left: int = 0, pay_url: str = ""):
    """(제목, 글 본문, HTML 본문).

    kind: 'trial'(무료 체험, days_left 로 일주일·3·2·1일) | 'pass'(개인 이용권) | 'pass_school'(학교 이용권)
          | 'ended'(체험 끝남) | 'locked'(이용권 없이 막힘). 예전 호출(7·3·1 숫자)은 'trial' 로 본다.
    """
    if isinstance(kind, int):
        kind = "trial"
    who = f"{name}님, " if name else ""
    md = _md(last_day)
    soon = kind in ("trial", "pass", "pass_school") and 0 < days_left <= 3
    if kind == "locked":
        title = "일지를 쓰려면 이용권이 필요해요"
        lines = [f"{who}지금은 이용권이 없어 일지·자기소개서를 새로 쓰거나 고칠 수 없어요."]
    elif kind == "ended":
        title = "무료 체험이 끝났어요"
        lines = [f"{who}기록해 무료 체험이 끝났어요."]
    elif kind == "trial":
        title = ("오늘이 무료 체험 마지막 날이에요" if days_left <= 1
                 else "무료 체험이 일주일 남았어요" if days_left == 7
                 else f"무료 체험이 {days_left}일 남았어요")
        lines = [f"{who}기록해 무료 체험은 {md}까지예요." if md else f"{who}{title}."]
    else:
        title = "오늘이 이용권 마지막 날이에요" if days_left <= 1 else f"이용권 기간이 {days_left}일 남았어요"
        lines = [f"{who}기록해 이용권은 {md}까지예요." if md else f"{who}{title}."]

    if soon:
        lines.append("기간이 끝나기 전에 그동안 쓴 기록을 내려받아 두거나, 계속 쓰려면 이용권을 연장해 주세요.")
    elif kind == "trial":
        lines.append("체험이 끝난 뒤 일지·자기소개서를 계속 쓰려면 이용권이 필요해요.")
    else:
        lines.append("일지·자기소개서를 계속 쓰려면 이용권이 필요해요.")
    lines.append("기간이 끝나도 그동안 쓴 기록은 지워지지 않고, 언제든 보고 내려받을 수 있어요(내 정보 → 내 기록 내려받기).")
    if kind == "pass_school":
        lines.append("학교 이용권 연장은 학교(담당 선생님)에 문의해 주세요.")
    elif kind in ("trial", "ended", "locked"):
        lines.append("학교에서 받은 코드가 있으면 내 정보에서 넣어 주세요.")
    if kind != "pass_school":
        lines.append(f"아래 '{BUTTON}'를 누르면 로그인하지 않아도 바로 결제 화면이 열려요"
                     f"(링크는 {7}일 동안 쓸 수 있어요). 보호자께 이 메일을 전달해 결제하셔도 돼요.")

    buttons = []
    if soon or kind == "pass_school":
        buttons.append((DOWNLOAD, MY_RECORDS_URL))
    if kind != "pass_school":
        buttons.append((BUTTON, pay_url or PAY_URL))

    subject = f"[기록해] {title}"
    price = kind != "pass_school"
    text = "\n".join(lines) + "\n\n" + "\n".join(f"{b}: {u}" for b, u in buttons) + (
        f"\n서비스 금액·환불 규정: {PRICING_URL}" if price else "") + (
        f"\n\n이 메일은 기록해 계정의 이용 기간 안내 메일입니다.\n문의 {CONTACT}\n")
    paras = "".join(f'<p style="margin:0 0 10px;line-height:1.7">{escape(l)}</p>' for l in lines)
    btns = "".join(
        f'<a href="{u}" style="display:inline-block;margin:0 8px 8px 0;'
        + ("background:#b42800;color:#fff;" if i == len(buttons) - 1 else "background:#fff;color:#b42800;border:1px solid #b42800;")
        + f'text-decoration:none;padding:11px 18px;border-radius:10px;font-weight:700">{escape(b)}</a>'
        for i, (b, u) in enumerate(buttons))
    html = (
        '<div style="font-family:-apple-system,\'Apple SD Gothic Neo\',\'Malgun Gothic\',sans-serif;'
        'max-width:520px;margin:0 auto;padding:24px;color:#1f2937;font-size:15px">'
        f'<h2 style="margin:0 0 16px;font-size:20px">{escape(title)}</h2>{paras}'
        f'<p style="margin:22px 0">{btns}</p>'
        + (f'<p style="margin:0;font-size:13px"><a href="{PRICING_URL}" style="color:#6b7280">'
           '서비스 금액·환불 규정 보기</a></p>' if price else '')
        + '<p style="margin:24px 0 0;font-size:12.5px;color:#6b7280;line-height:1.6">'
        f'이 메일은 기록해 계정의 이용 기간 안내 메일입니다.<br>문의 {escape(CONTACT)}</p></div>')
    return subject, text, html


def send_now(email: str, kind, name: str = "", last_day: str = "", days_left: int = 0,
             pay_url: str = "") -> bool:
    from . import mailer

    if not email or not mailer.is_ready():
        return False
    subject, text, html = compose(kind, name, last_day, days_left, pay_url)
    ok, err = mailer.send(email, subject, text, html=html)
    if not ok:
        print(f"[이용 안내 메일] {email} 실패: {err}", flush=True)
    return ok


def mask_email(email: str) -> str:
    """앱 안내용 'so***@gmail.com'."""
    if not email or "@" not in email:
        return ""
    local, domain = email.split("@", 1)
    return (local[:2] if len(local) > 2 else local[:1]) + "***@" + domain


def mailed_today(db, user) -> bool:
    """오늘(하루 안) '막혔을 때' 안내 메일을 이미 보냈는가."""
    from .models import TrialReminder

    last = (db.query(TrialReminder).filter(TrialReminder.user_id == user.id,
                                           TrialReminder.stage == LOCKED_STAGE)
            .order_by(TrialReminder.sent_at.desc()).first())
    return bool(last and last.sent_at and datetime.utcnow() - last.sent_at < LOCKED_EVERY)


def maybe_send_locked(db, user) -> bool:
    """이용권 없이 막힌 개인 학생에게 하루에 한 번 안내 메일. 학교 코드 학생은 학교에 문의."""
    from .main import has_school_code
    from .models import TrialReminder

    if not user.email or has_school_code(user):
        return False
    now = datetime.utcnow()
    last = (db.query(TrialReminder).filter(TrialReminder.user_id == user.id,
                                           TrialReminder.stage == LOCKED_STAGE)
            .order_by(TrialReminder.sent_at.desc()).first())
    if last and last.sent_at and now - last.sent_at < LOCKED_EVERY:
        return False
    db.add(TrialReminder(user_id=user.id, stage=LOCKED_STAGE, trial_end=now, devices=0))
    db.commit()
    email, name = user.email, user.name or ""
    url = pay_url_for(user)
    threading.Thread(target=send_now, args=(email, "locked", name, "", 0, url), daemon=True).start()
    return True
