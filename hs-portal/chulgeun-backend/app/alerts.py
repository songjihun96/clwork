"""선생님 위험 신호 만들기.

한 주 체크(작업지시서 3-② 가정값, 설정에서 바꿈): 흐림 N점 이상 / 안 좋았던 일 1개 이상 / '선생님께 알려 주세요'.
고민 글(2026-12-03 사용자 결정): 자해·폭행 같은 위험한 내용이면 강사 답변을 기다리지 않고 바로 알린다.
알림은 그 학교 담당 선생님 모두에게 간다.
"""

import json
from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from . import notify
from .common import alert_rules
from .content import ETC, HELPS, RISKS_SHORT
from .models import Alert, Member, WeeklyCheck


def check_reasons(db: Session, c: WeeklyCheck) -> List[str]:
    """이 체크가 알림 조건에 걸리는 이유들. 맑음이면 걸리지 않는다."""
    if c.weather != "c":
        return []
    rules = alert_rules(db)
    items = json.loads(c.items or "[]")
    out = []
    if rules.get("help_teacher") and c.help == 2:
        out.append(HELPS[2])
    if rules.get("any_risk") and items:
        names = []
        for i in items:
            if i == ETC:
                names.append(f'기타 (직접 입력) · "{(c.etc_text or "").strip()[:80]}"' if c.etc_text else "기타")
            elif 0 <= i < len(RISKS_SHORT):
                names.append(RISKS_SHORT[i])
        out.append("위험 신호: " + ", ".join(names))
    cmin = rules.get("cloud_min")
    if cmin and c.score >= int(cmin):
        out.append(f"흐림 · 나쁨 {c.score}점")
    return out


def teacher_ids(db: Session, school_id: int) -> List[int]:
    return [i for (i,) in db.query(Member.id).filter(Member.school_id == school_id, Member.role == "teacher",
                                                      Member.is_active.is_(True)).all()]


def from_check(db: Session, c: WeeklyCheck) -> Optional[Alert]:
    """체크를 내거나 고쳐 낼 때 부른다. 같은 주 체크로 이미 알림이 있으면 내용만 고치고(확인 상태는 그대로),
    다시 알리지 않는다. 고쳐 내서 조건에서 빠지면 '확인 전' 알림은 지운다."""
    reasons = check_reasons(db, c)
    a = db.query(Alert).filter(Alert.source == "check", Alert.ref_id == c.id).first()
    if not reasons:
        if a and a.status == 0 and not (a.memo or "").strip():
            db.delete(a)
            db.commit()
        return None
    text = " · ".join(reasons)
    if a:
        a.reason = text
        a.updated_at = datetime.utcnow()
        db.commit()
        return a
    a = Alert(school_id=c.school_id, member_id=c.member_id, source="check", ref_id=c.id, reason=text)
    db.add(a)
    db.commit()
    notify.teacher_alert(teacher_ids(db, c.school_id))
    return a


def from_post(db: Session, member: Member, post_id: int, words: List[str]) -> Alert:
    a = Alert(school_id=member.school_id, member_id=member.id, source="post", ref_id=post_id,
              reason="고민 게시판 · 위험할 수 있는 내용(" + ", ".join(words[:3]) + ")")
    db.add(a)
    db.commit()
    notify.teacher_alert(teacher_ids(db, member.school_id))
    return a
