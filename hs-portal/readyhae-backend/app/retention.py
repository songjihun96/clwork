"""보관 기간이 지난 개인정보 파기(2026-11-18). 운영 서버에서 하루 한 번 systemd 타이머로 돌린다.

    python -m app.retention            # 무엇을 지울지 세어 보기만 한다(아무것도 안 지움)
    python -m app.retention --apply    # 실제로 지운다

규칙(개인정보 수집·이용 안내 '4. 보관 기간'과 같아야 한다):
  1. 학교 이용 기간이 끝나고 RETENTION_DAYS(기본 90일)가 지난 학교의 학생 → 학생 기록과 준비해 회원 정보를 지운다.
     그 사이 학교가 이용권을 연장하면 이용 기간 끝이 늦춰져 지우지 않는다.
  2. 학교에 연결하지 않은 학생 → 마지막 로그인(없으면 가입) 뒤 UNLINKED_DAYS(기본 365일)가 지나면 지운다.
  3. UDJ 계정이 지워진 회원(우리동네 직업계고·기록해에서 계정을 지운 경우) → 준비해 자료도 지운다.
  4. 다 쓴 일회용 값: 만료 7일 지난 비밀번호 토큰, 하루 지난 휴대폰 인증 기록·횟수 제한 기록,
     2년 지난 접속 기록(개인정보 안전성 확보조치 기준은 1년 이상 보관).
선생님·학교 정보는 지우지 않는다(학교가 다시 이용권을 열 수 있다).

안전장치
  · UDJ 를 확인하지 못하면(서버 오류·연결 실패) 그 회원은 지우지 않는다. '없다(404)'고 답할 때만 지운다.
  · 3번에서 한 번에 학생의 MAX_GONE_RATIO(20%)를 넘게 지우게 되면 아무것도 지우지 않고 멈춘다(설정 실수 대비).
"""

import os
import sys
from datetime import date, datetime, timedelta

from dotenv import load_dotenv

load_dotenv()

from .database import SessionLocal  # noqa: E402
from .models import (AccessLog, DevInquiry, LicenseApplication, Member, PasswordToken, PhoneProof,  # noqa: E402
                     RateEvent, School)
from . import udj  # noqa: E402


def _days(name: str, default: int) -> int:
    try:
        return max(int(os.getenv(name, "") or default), 1)
    except ValueError:
        return default


RETENTION_DAYS = _days("RETENTION_DAYS", 90)
UNLINKED_DAYS = _days("UNLINKED_DAYS", 365)
MAX_GONE_RATIO = 0.2


def plan(db, check_udj: bool = True) -> dict:
    """지울 대상을 고른다(지우지는 않는다)."""
    today = date.today()
    ended = [s for s in db.query(School).all()
             if s.period_end and s.period_end + timedelta(days=RETENTION_DAYS) < today]
    ended_ids = {s.id for s in ended}
    students = db.query(Member).filter(Member.role == "student").all()

    by_school = [m for m in students if m.school_id in ended_ids]
    cutoff = datetime.utcnow() - timedelta(days=UNLINKED_DAYS)
    unlinked = [m for m in students if not m.school_id and (m.last_login_at or m.created_at or datetime.utcnow()) < cutoff]

    gone, unknown = [], 0
    if check_udj:
        picked = {m.id for m in by_school + unlinked}
        for m in db.query(Member).filter(Member.role == "student").all():
            if m.id in picked:
                continue
            state = udj.account_state(m.udj_user_id)
            if state is False:
                gone.append(m)
            elif state is None:
                unknown += 1
    return {"ended_schools": ended, "by_school": by_school, "unlinked": unlinked, "gone": gone,
            "unknown": unknown, "students": len(students)}


def run(apply: bool = False, check_udj: bool = True, out=print) -> dict:
    from .routes_auth import purge_student
    with SessionLocal() as db:
        p = plan(db, check_udj)
        out(f"[파기] 학생 {p['students']}명 중 — 이용 기간 끝난 학교({len(p['ended_schools'])}곳) 학생 {len(p['by_school'])}명, "
            f"학교 미연결 {UNLINKED_DAYS}일 지난 학생 {len(p['unlinked'])}명, UDJ 계정이 지워진 학생 {len(p['gone'])}명"
            + (f", UDJ 확인 못 함 {p['unknown']}명(건너뜀)" if p["unknown"] else ""))
        if p["students"] and len(p["gone"]) > max(3, p["students"] * MAX_GONE_RATIO):
            out("[파기] UDJ 계정이 지워진 학생이 너무 많아 멈춥니다(설정 확인 필요). 아무것도 지우지 않았습니다.")
            return {**_counts(p), "applied": False, "stopped": True}
        if not apply:
            out("[파기] 확인만 했습니다. 지우려면 --apply")
            return {**_counts(p), "applied": False}
        for m in p["by_school"] + p["unlinked"] + p["gone"]:
            purge_student(db, m)
        now = datetime.utcnow()
        db.query(PasswordToken).filter(PasswordToken.expires_at < now - timedelta(days=7)).delete(synchronize_session=False)
        db.query(PhoneProof).filter(PhoneProof.expires_at < now - timedelta(days=1)).delete(synchronize_session=False)
        db.query(RateEvent).filter(RateEvent.created_at < now - timedelta(days=1)).delete(synchronize_session=False)
        db.query(AccessLog).filter(AccessLog.created_at < now - timedelta(days=730)).delete(synchronize_session=False)
        purge_requests(db, now)
        db.commit()
        out("[파기] 지웠습니다.")
        return {**_counts(p), "applied": True}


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
            "unknown": p["unknown"]}


if __name__ == "__main__":
    run(apply="--apply" in sys.argv)
