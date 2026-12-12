"""우리동네 직업계고·기록해 선생님 → 준비해에서도 그 학교 선생님(2026-12-03 사용자 결정:
"세 플랫폼 중 한 곳이라도 선생님으로 등록돼 있으면 셋 다 선생님 계정으로").

기록해 선생님 권한은 UDJ 계정의 선생님 권한과 같다(기록해가 UDJ 파트너 API 로 준다). 그래서 UDJ 프로필이
role=teacher 이면 준비해 회원도 그 학교(School.udj_school_id) 선생님으로 바꾼다. 반대 방향(준비해 → UDJ)은
routes_school.give_udj_teacher.
- 이미 준비해 선생님·최종관리자면 건드리지 않는다(준비해에서 정한 학교·총괄 여부가 먼저).
- 학생이었으면 같은 회원 행을 선생님으로 바꾼다. 학과·가입 코드·입학 연도는 비우고 학생 때 기록은 남긴다.
- 총괄은 아니고, 볼 수 있는 학과는 전체. 총괄 지정·학과 제한은 그 학교 총괄이 준비해에서 정한다.
- 그 학교가 준비해에 등록되지 않았으면 바꿀 학교가 없다. 로그인 때(strict) 아직 학교에 연결되지 않은
  회원이면 학교 계정과 같이 '아직 준비해에 등록되지 않은 학교' 안내로 막는다.
"""
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import Member, School

NOT_REGISTERED = ("선생님의 학교는 아직 준비해에 등록되지 않았습니다. "
                  "학교에서 이용 신청을 하시면 등록해 드립니다.")


def udj_teacher_school(db: Session, profile: Optional[dict]) -> Optional[School]:
    """UDJ 선생님이면 그 학교의 준비해 School. 선생님이 아니면 None. 학교가 준비해에 없으면 False."""
    if not profile or profile.get("role") != "teacher" or not profile.get("school_id"):
        return None
    school = db.query(School).filter(School.udj_school_id == profile["school_id"]).first()
    return school or False


def adopt_udj_teacher(db: Session, m: Member, profile: Optional[dict], strict: bool = False) -> bool:
    """UDJ 선생님이면 준비해 회원을 그 학교 선생님으로. 바꿨으면 True."""
    if m.role in ("teacher", "super"):
        return False
    school = udj_teacher_school(db, profile)
    if school is None:
        return False
    if school is False:
        if strict and not m.school_id:
            raise HTTPException(status_code=403, detail=NOT_REGISTERED)
        return False
    m.role, m.school_id, m.major_id, m.join_code, m.entry_year = "teacher", school.id, None, "", None
    m.is_chief, m.scope_major_id = False, None
    db.commit()
    return True
