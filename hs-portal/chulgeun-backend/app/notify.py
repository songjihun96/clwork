"""알림 보내기(메일·문자) — 2026-12-03 사용자 결정: 웹은 메일이 기본, 문자도 같이(학생·선생님이 번호를 넣고 받기로 한 경우만).

알림 본문에는 학생 이름·고민 내용을 넣지 않는다. 메일·문자는 남이 볼 수 있으니 '출근해에 들어와 확인하세요'만 쓴다.
보내는 일은 뒤에서(스레드) 한다 — 메일 서버가 느려도 학생 화면이 기다리지 않게. 시험에서는 CHULGEUN_SYNC_NOTIFY=1.

2026-12-06(T-20261206-75e91c): 금요일 한 주 체크 안내에만 웹 푸시·카카오 알림톡을 '더한다'(메일·문자를 대신하지 않음).
  · 어떤 통로를 쓸지는 settings_flags.friday_channels(기본 메일·문자, 푸시·카카오는 스위치가 켜져야 들어감)
  · 학생마다: 메일 email_ok, 문자 sms_ok(지금과 같음), 푸시 notify_prefs.push_ok, 카카오 notify_prefs.kakao_ok
    notify_prefs 줄이 없으면 푸시·카카오는 받지 않는 것으로 본다 → 지금 동작 그대로.
  · 다른 알림(위험 신호·답변·코멘트·채택)은 지금처럼 메일·문자만.
notify_logs.channel 은 String(6) 이라 'push'·'kakao' 만 쓴다.
"""

import logging
import os
import threading
from typing import Iterable, List, Optional, Sequence

from . import kakao, mailer, models, push, sms
from .common import phone_of
from .database import SessionLocal
from .models import Member, NotifyLog

log = logging.getLogger("chulgeun.notify")
BASE_CHANNELS = ("email", "sms")      # 지금까지의 통로(설정이 없을 때)


def _run(fn, *args) -> None:
    if (os.getenv("CHULGEUN_SYNC_NOTIFY", "") or "").strip() == "1":
        fn(*args)
    else:
        threading.Thread(target=fn, args=args, daemon=True).start()


def _log(db, kind: str, channel: str, member_id, ok: bool, err: str) -> None:
    db.add(NotifyLog(kind=kind, channel=channel, member_id=member_id, ok=ok, error=(err or "")[:300]))


def channels_for(db, kind: str) -> Sequence[str]:
    """이 알림에 쓸 통로. 금요일 안내만 설정(friday_channels)을 따르고, 나머지는 메일·문자."""
    if kind != "check_remind":
        return BASE_CHANNELS
    try:
        from . import settings_flags
    except ImportError:
        return BASE_CHANNELS
    ch = settings_flags.friday_channels(db)
    return tuple(c for c in ch if c in ("email", "sms", "push", "kakao"))


def _pref(db, member_id: int):
    T = getattr(models, "NotifyPref", None)
    return db.get(T, member_id) if T is not None else None


def _send_to(member_ids: List[int], kind: str, subject: str, body: str, sms_text: str,
             push_text: str = "", url: str = "") -> None:
    db = SessionLocal()
    try:
        chans = channels_for(db, kind)
        for mid in member_ids:
            m = db.get(Member, mid)
            if not m or not m.is_active:
                continue
            if "email" in chans and m.email_ok and m.email:
                ok, err = mailer.send(m.email, subject, body)
                _log(db, kind, "email", m.id, ok, err)
            phone = phone_of(m)
            if "sms" in chans and sms_text and m.sms_ok and phone:
                ok, err = sms.send_sms(phone, sms_text)
                _log(db, kind, "sms", m.id, ok, err)
            if not (("push" in chans and push_text) or ("kakao" in chans and sms_text)):
                continue
            pref = _pref(db, m.id)
            if not pref:
                continue
            if "push" in chans and push_text and pref.push_ok:
                for ok, err in push.send(db, m.id, subject, push_text, url):
                    _log(db, kind, "push", m.id, ok, err)
            if "kakao" in chans and sms_text and pref.kakao_ok and phone:
                res = kakao.send(phone, kind, sms_text, db)
                if res is not None:
                    _log(db, kind, "kakao", m.id, res[0], res[1])
        db.commit()
    finally:
        db.close()


def send(member_ids: Iterable[int], kind: str, subject: str, body: str, sms_text: str = "",
         push_text: str = "", url: str = "") -> None:
    ids = [i for i in member_ids if i]
    if ids:
        _run(_send_to, ids, kind, subject, body, sms_text, push_text, url)


def site(path: str = "") -> str:
    return mailer.site_url() + path


# ── 정해진 알림 문구 ───────────────────────────────────────
def teacher_alert(teacher_ids: Iterable[int], count: int = 1) -> None:
    url = site("/t/alerts")
    send(teacher_ids, "alert", "[출근해] 확인이 필요한 학생이 있어요",
         f"선생님, 출근해에 확인이 필요한 위험 신호 {count}건이 들어왔어요.\n"
         f"학생 이름과 내용은 출근해에 로그인해서 확인해 주세요.\n\n{url}\n\n"
         "이 메일은 출근해 담당 선생님께만 보내요.",
         f"[출근해] 위험 신호 {count}건이 들어왔어요. 확인: {url}")


def check_remind(student_ids: Iterable[int]) -> None:
    url = site("/checkin")
    send(student_ids, "check_remind", "[출근해] 오늘은 한 주 체크하는 날이에요",
         f"이번 주 회사 생활은 어땠어요? 맑음·흐림을 고르면 30초면 끝나요.\n\n{url}\n\n"
         "고른 내용은 담당 선생님만 봐요. 알림은 출근해 '내 정보'에서 끌 수 있어요.",
         f"[출근해] 오늘은 한 주 체크하는 날이에요. 30초면 끝나요 {url}",
         push_text="이번 주 회사 생활은 어땠어요? 30초면 끝나요.", url="/checkin")  # 푸시는 sw.js 규칙대로 상대 경로


def answer_arrived(student_id: int) -> None:
    url = site("/board")
    send([student_id], "answer", "[출근해] 내 고민에 강사님 답변이 달렸어요",
         f"고민 게시판에 강사님 답변이 달렸어요. 마음에 드는 답변을 채택해 주세요.\n\n{url}", "")


def teacher_comment(student_id: int) -> None:
    url = site("/board")
    send([student_id], "comment", "[출근해] 담당 선생님이 내 고민에 코멘트를 남겼어요",
         f"고민 게시판의 내 글에 담당 선생님 코멘트가 달렸어요. 출근해에 들어와 확인해 주세요.\n\n{url}",
         f"[출근해] 담당 선생님이 내 고민에 코멘트를 남겼어요. 확인: {url}")


def adopt_remind(student_id: int) -> None:
    url = site("/board")
    send([student_id], "adopt_remind", "[출근해] 도움이 된 답변을 채택해 주세요",
         f"고민 게시판에 달린 답변 중 도움이 된 답변을 채택해 주세요.\n"
         f"도움이 된 답변이 없으면 '답변 다시 받기'를 누르면 돼요.\n\n{url}", "")
