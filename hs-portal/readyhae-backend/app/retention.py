"""보관 기간이 지난 개인정보 파기(2026-11-18). 운영 서버에서 하루 한 번 systemd 타이머로 돌린다.

    python -m app.retention            # 무엇을 지울지 세어 보기만 한다(아무것도 안 지우고 메일도 안 보냄)
    python -m app.retention --apply    # 실제로 지운다

규칙(개인정보 수집·이용 안내 '4. 보관 기간'과 같아야 한다). NEW_RULES_FROM(2027-01-04) 시행 개정 전후가 다르다:
  1. 학교 이용 기간이 끝나고 RETENTION_DAYS 가 지난 학교의 학생 → 학생 기록과 준비해 회원 정보를 지운다.
     시행 전 90일, 시행 뒤 1년(RETENTION_DAYS_NEW). 그 사이 학교가 이용권을 연장하면 이용 기간 끝이 늦춰져 지우지 않는다.
  2. 학교에 연결하지 않은 학생
     · 시행 전: 마지막 이용(로그인·이용, 없으면 가입) 뒤 UNLINKED_DAYS(365일)가 지나면 지운다.
     · 시행 뒤(휴면, 2026-11-30 대표님 결정): 1년 미이용 30일 전에 안내 메일 → 1년이 되면 휴면(app/dormant.py,
       이름·이메일·휴대폰 분리 보관, 학습 기록 유지, 다시 로그인하면 복구) → 휴면 DORMANT_KEEP_DAYS(5년)가 지나면 지운다.
  3. UDJ 계정이 지워진 회원(우리동네 직업계고·기록해에서 계정을 지운 경우) → 준비해 자료도 지운다(휴면 회원 포함).
  4. 다 쓴 일회용 값: 만료 7일 지난 비밀번호 토큰, 하루 지난 휴대폰 인증 기록·횟수 제한 기록,
     2년 지난 접속 기록(개인정보 안전성 확보조치 기준은 1년 이상 보관).
선생님·학교 정보는 지우지 않는다(학교가 다시 이용권을 열 수 있다).

안전장치
  · UDJ 를 확인하지 못하면(서버 오류·연결 실패) 그 회원은 지우지 않는다. '없다(404)'고 답할 때만 지운다.
  · 3번에서 한 번에 학생의 MAX_GONE_RATIO(20%)를 넘게 지우게 되면 아무것도 지우지 않고 멈춘다(설정 실수 대비).
  · 휴면 안내·전환이 한 번에 학생의 MAX_DORMANT_RATIO(50%)를 넘으면 메일을 보내지 않고 멈춘다(시계·설정 실수 대비).
"""

import os
import sys
from datetime import date, datetime, timedelta

from dotenv import load_dotenv

load_dotenv()

from .database import SessionLocal  # noqa: E402
from .models import (AccessLog, DevInquiry, LicenseApplication, MailLog, Member, PasswordToken,  # noqa: E402
                     PhoneProof, RateEvent, School)
from . import dormant, mailer, udj  # noqa: E402


def _days(name: str, default: int) -> int:
    try:
        return max(int(os.getenv(name, "") or default), 1)
    except ValueError:
        return default


def _date(name: str, default: date) -> date:
    try:
        return date.fromisoformat(os.getenv(name, "") or default.isoformat())
    except ValueError:
        return default


RETENTION_DAYS = _days("RETENTION_DAYS", 90)              # 1번, 시행 전
RETENTION_DAYS_NEW = _days("RETENTION_DAYS_NEW", 365)     # 1번, 시행 뒤
UNLINKED_DAYS = _days("UNLINKED_DAYS", 365)               # 2번, 시행 전 파기 / 시행 뒤 휴면까지
DORMANT_NOTICE_DAYS = 30                                  # 휴면 안내 → 휴면 사이 최소 기간
DORMANT_KEEP_DAYS = _days("DORMANT_KEEP_DAYS", 365 * 5)   # 휴면 뒤 파기까지
NEW_RULES_FROM = _date("RETENTION_RULES_FROM", date(2027, 1, 4))   # 개인정보 안내 개정 시행일(Legal.jsx NEXT3 과 같게)
MAX_GONE_RATIO = 0.2
MAX_DORMANT_RATIO = 0.5


def new_rules(today: date) -> bool:
    return today >= NEW_RULES_FROM


def plan(db, check_udj: bool = True, now: datetime | None = None) -> dict:
    """지울 대상·휴면 안내·휴면 전환 대상을 고른다(바꾸지는 않는다)."""
    now = now or datetime.utcnow()
    today = now.date()
    newr = new_rules(today)
    keep = RETENTION_DAYS_NEW if newr else RETENTION_DAYS
    ended = [s for s in db.query(School).all()
             if s.period_end and s.period_end + timedelta(days=keep) < today]
    ended_ids = {s.id for s in ended}
    students = db.query(Member).filter(Member.role == "student").all()

    by_school = [m for m in students if m.school_id in ended_ids]
    idle_cut = now - timedelta(days=UNLINKED_DAYS)
    unlinked, notice, to_dormant, dormant_expired = [], [], [], []
    for m in students:
        if m.school_id:
            continue
        if not newr:
            if not m.dormant_at and dormant.last_active(m) < idle_cut:
                unlinked.append(m)
            continue
        if m.dormant_at:
            if m.dormant_at < now - timedelta(days=DORMANT_KEEP_DAYS):
                dormant_expired.append(m)
            continue
        last = dormant.last_active(m)
        noticed = m.dormant_notice_at and m.dormant_notice_at >= last   # 이번 미이용 기간에 안내를 보냈나
        if not noticed:
            if last < idle_cut + timedelta(days=DORMANT_NOTICE_DAYS):     # 1년 미이용 30일 전부터
                notice.append(m)
        elif last < idle_cut and m.dormant_notice_at <= now - timedelta(days=DORMANT_NOTICE_DAYS):
            to_dormant.append(m)

    gone, unknown = [], 0
    if check_udj:
        picked = {m.id for m in by_school + unlinked + dormant_expired}
        for m in students:
            if m.id in picked:
                continue
            state = udj.account_state(m.udj_user_id)
            if state is False:
                gone.append(m)
            elif state is None:
                unknown += 1
    return {"new_rules": newr, "ended_schools": ended, "by_school": by_school, "unlinked": unlinked,
            "notice": notice, "to_dormant": to_dormant, "dormant_expired": dormant_expired,
            "gone": gone, "unknown": unknown, "students": len(students)}


def notice_text(m: Member, last: datetime, when: date) -> tuple[str, str]:
    site = mailer.site_url().rstrip("/")
    subject = "[준비해] 1년 동안 이용하지 않아 곧 휴면 회원으로 바뀝니다"
    body = (
        f"{m.name or '회원'}님, 준비해를 {last.date().isoformat()} 뒤로 이용하지 않으셨습니다.\n\n"
        f"개인정보 보호를 위해 {when.isoformat()}에 휴면 회원으로 바뀝니다.\n"
        "  · 휴면이 되면 이름·이메일·휴대폰 번호는 다른 정보와 따로 떼어 보관합니다.\n"
        "  · 공부한 기록(영상 시청, 요약·느낀 점, 3년 플랜, 질문)은 그대로 둡니다.\n"
        "  · 다시 로그인하면 바로 원래대로 돌아옵니다.\n"
        "  · 휴면이 되고 5년 동안 로그인하지 않으면 준비해 기록을 모두 파기합니다.\n\n"
        f"계속 쓰시려면 로그인만 하시면 됩니다: {site}/login\n"
        "우리동네 직업계고·기록해 계정은 그대로이며, 이 안내는 준비해 기록에만 해당합니다.\n"
    )
    return subject, body


def run(apply: bool = False, check_udj: bool = True, out=print, now: datetime | None = None) -> dict:
    from .routes_auth import purge_student
    now = now or datetime.utcnow()
    with SessionLocal() as db:
        p = plan(db, check_udj, now)
        rule2 = (f"휴면 안내 {len(p['notice'])}명·휴면 전환 {len(p['to_dormant'])}명·휴면 5년 지난 학생 {len(p['dormant_expired'])}명"
                 if p["new_rules"] else f"학교 미연결 {UNLINKED_DAYS}일 지난 학생 {len(p['unlinked'])}명")
        out(f"[파기] 학생 {p['students']}명 중 — 이용 기간 끝난 학교({len(p['ended_schools'])}곳) 학생 {len(p['by_school'])}명, "
            f"{rule2}, UDJ 계정이 지워진 학생 {len(p['gone'])}명"
            + (f", UDJ 확인 못 함 {p['unknown']}명(건너뜀)" if p["unknown"] else ""))
        if p["students"] and len(p["gone"]) > max(3, p["students"] * MAX_GONE_RATIO):
            out("[파기] UDJ 계정이 지워진 학생이 너무 많아 멈춥니다(설정 확인 필요). 아무것도 지우지 않았습니다.")
            return {**_counts(p), "applied": False, "stopped": True}
        if p["students"] and len(p["notice"]) + len(p["to_dormant"]) > max(10, p["students"] * MAX_DORMANT_RATIO):
            out("[파기] 휴면 안내·전환 대상이 너무 많아 멈춥니다(시계·설정 확인 필요). 아무것도 바꾸지 않았습니다.")
            return {**_counts(p), "applied": False, "stopped": True}
        if not apply:
            out("[파기] 확인만 했습니다. 지우려면 --apply")
            return {**_counts(p), "applied": False}
        sent = failed = 0
        for m in p["notice"]:
            last = dormant.last_active(m)
            when = max(now + timedelta(days=DORMANT_NOTICE_DAYS), last + timedelta(days=UNLINKED_DAYS)).date()
            ok, err = mailer.send(m.email, *notice_text(m, last, when))
            if ok:
                m.dormant_notice_at = now   # 보내야 30일을 센다. 못 보내면 다음 날 다시 보낸다
                sent += 1
            else:
                failed += 1
            db.commit()
        if p["notice"]:
            db.add(MailLog(school_id=None, kind="dormant", subject="휴면 전환 안내", recipients=sent,
                           failed=failed, error="" if not failed else "일부 발송 실패(다음 날 다시 보냄)"))
        for m in p["to_dormant"]:
            dormant.make_dormant(db, m, now)
        db.commit()
        for m in p["by_school"] + p["unlinked"] + p["dormant_expired"] + p["gone"]:
            purge_student(db, m)
        db.query(PasswordToken).filter(PasswordToken.expires_at < now - timedelta(days=7)).delete(synchronize_session=False)
        db.query(PhoneProof).filter(PhoneProof.expires_at < now - timedelta(days=1)).delete(synchronize_session=False)
        db.query(RateEvent).filter(RateEvent.created_at < now - timedelta(days=1)).delete(synchronize_session=False)
        db.query(AccessLog).filter(AccessLog.created_at < now - timedelta(days=730)).delete(synchronize_session=False)
        purge_requests(db, now)
        db.commit()
        out(f"[파기] 지웠습니다." + (f" 휴면 안내 메일 {sent}통" + (f"(실패 {failed})" if failed else "") if p["notice"] else ""))
        return {**_counts(p), "applied": True, "notice_sent": sent, "notice_failed": failed}


# 이용권 신청·개발자에게 보내기 보관(개인정보 안내 4절, 2026-12-28 시행 — 2026-11-26 대표님 확인):
# 처리를 마친 날부터 1년, 학교 계약·입금으로 이어진 신청(paid·done)은 5년(전자상거래법).
REQUEST_DAYS = _days("REQUEST_RETENTION_DAYS", 365)
CONTRACT_DAYS = _days("CONTRACT_RETENTION_DAYS", 365 * 5)


def purge_requests(db, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    req_cut, con_cut = now - timedelta(days=REQUEST_DAYS), now - timedelta(days=CONTRACT_DAYS)
    lic = LicenseApplication.updated_at
    paid = LicenseApplication.status.in_(("paid", "done"))
    n1 = (db.query(LicenseApplication).filter(paid, lic < con_cut)
          .delete(synchronize_session=False))
    n2 = (db.query(LicenseApplication).filter(~paid, lic < req_cut)
          .delete(synchronize_session=False))
    n3 = (db.query(DevInquiry).filter(DevInquiry.status.in_(("answered", "closed")), DevInquiry.updated_at < req_cut)
          .delete(synchronize_session=False))
    return {"license_contract": n1, "license_other": n2, "dev_inquiry": n3}


def _counts(p: dict) -> dict:
    return {"by_school": len(p["by_school"]), "unlinked": len(p["unlinked"]), "gone": len(p["gone"]),
            "unknown": p["unknown"], "notice": len(p["notice"]), "to_dormant": len(p["to_dormant"]),
            "dormant_expired": len(p["dormant_expired"])}


if __name__ == "__main__":
    run(apply="--apply" in sys.argv)
