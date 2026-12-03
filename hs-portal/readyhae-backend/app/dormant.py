"""휴면 회원(2026-11-30 대표님 결정, 개인정보 안내 2027-01-04 시행분).

학교에 연결하지 않은 학생이 1년 동안 준비해를 이용하지 않으면(로그인·이용 모두 없음)
  1) 30일 전에 안내 메일을 보내고(app/retention.py 가 하루 한 번),
  2) 휴면으로 바꾼다: 이름·이메일·휴대폰을 dormant_members 로 떼어 두고, 로그인을 끊고, 앱 알림 기기를 지운다.
     학습 기록(시청·요약·3년 플랜·질문)은 그대로 둔다.
  3) 다시 로그인하면 바로 되돌린다(UDJ 로그인이 곧 본인 확인).
  4) 휴면이 되고 5년이 지나면 파기한다(retention.py, 지금까지의 파기와 같은 purge_student).
UDJ(우리동네 직업계고) 계정은 건드리지 않는다.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from .models import DormantMember, Member, PushDevice

DORMANT_NAME = "휴면 회원"


def last_active(m: Member) -> datetime:
    """마지막으로 준비해를 쓴 때: 로그인·이용 중 늦은 쪽, 둘 다 없으면 가입한 때."""
    times = [t for t in (m.last_login_at, m.last_seen_at, m.created_at) if t]
    return max(times) if times else datetime.utcnow()


def make_dormant(db: Session, m: Member, now: Optional[datetime] = None) -> bool:
    """휴면으로 바꾼다(커밋은 부르는 쪽). 이미 휴면이면 False."""
    if m.dormant_at:
        return False
    now = now or datetime.utcnow()
    row = db.query(DormantMember).filter(DormantMember.member_id == m.id).first()
    if not row:
        row = DormantMember(member_id=m.id)
        db.add(row)
    row.name, row.email, row.phone, row.moved_at = m.name or "", m.email or "", m.phone or "", now
    # email_hash 는 남긴다: 해시라 원문이 아니고, 같은 이메일의 중복 회원을 막고 비밀번호 찾기를 이어 주는 데 쓴다.
    m.name, m.email, m.phone = DORMANT_NAME, "", ""
    m.dormant_at = now
    m.tokens_after = now          # 쓰던 로그인을 모두 끊는다 → 다시 로그인하면 깨어난다
    db.query(PushDevice).filter(PushDevice.member_id == m.id).delete(synchronize_session=False)
    return True


def wake(db: Session, m: Member) -> bool:
    """휴면을 푼다(커밋은 부르는 쪽). 휴면이 아니면 False."""
    if not m.dormant_at:
        return False
    row = db.query(DormantMember).filter(DormantMember.member_id == m.id).first()
    if row:
        # 로그인 쪽에서 UDJ 값으로 다시 맞추지만, 그 전에 비어 있지 않게 먼저 되돌린다
        if m.name == DORMANT_NAME and row.name:
            m.name = row.name
        m.email = m.email or row.email or ""
        m.phone = m.phone or row.phone or ""
        db.delete(row)
    m.dormant_at = None
    m.dormant_notice_at = None
    return True


def contact_email(db: Session, m: Member) -> str:
    """메일을 보낼 주소. 휴면 회원은 떼어 둔 곳에서 찾는다(비밀번호 찾기)."""
    if m.email:
        return m.email
    row = db.query(DormantMember).filter(DormantMember.member_id == m.id).first()
    return row.email if row else ""


def contact_name(db: Session, m: Member) -> str:
    if not m.dormant_at:
        return m.name or ""
    row = db.query(DormantMember).filter(DormantMember.member_id == m.id).first()
    return (row.name if row else "") or "회원"
