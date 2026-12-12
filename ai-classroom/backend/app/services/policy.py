"""학교 정책·라이선스 판단."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AIUsageLog, School, SchoolLicense, User

DEFAULT_NOTICE = (
    "이 수업에서는 다음을 안내합니다.\n"
    "1) 화면 공유: 선생님이 수업 시간 동안 내가 직접 고른 화면(전체 화면·창·탭)을 실시간으로 볼 수 있습니다. "
    "공유는 내가 '화면 공유 시작'을 누르고 브라우저에서 승인해야만 시작되며, 언제든 '공유 중지'로 끌 수 있습니다. "
    "화면은 녹화·저장하지 않습니다. 카메라·마이크·키보드 입력·내 파일은 수집하지 않습니다.\n"
    "2) AI 실습: AI 와 나눈 대화는 학교가 정한 기간({retention}일) 동안 보관된 뒤 자동으로 지워집니다. "
    "{teacher_view}\n"
    "3) AI 에 이름·전화번호·주민등록번호·비밀번호 같은 개인정보를 입력하지 마세요. 안전 필터는 모든 위험을 막아 주지는 못합니다."
)

DEFAULT_SCHOOL_POLICY: dict = {
    "ai_enabled": True,
    "allowed_model_ids": [],  # 빈 목록 = 최고 관리자가 켠 모든 모델
    "teacher_can_view_ai": True,  # 교사가 학생 AI 대화를 열람할 수 있는지(학생에게 미리 알림)
    "pii_mode": "warn",  # warn(가리고 보내기 선택) | block
    "extra_blocked_keywords": [],
    "ai_retention_days": 30,
    "question_retention_days": 180,
    "notice_text": "",  # 비우면 DEFAULT_NOTICE 로 만든 문구
    # 학생 프로젝트 임시 배포
    "deploy_enabled": True,
    "deploy_retention_days": 7,  # 1 | 3 | 7 | 14 | 30
    "deploy_max_mb": 30,  # 프로젝트 1개 최대 용량
    "deploy_max_files": 2000,
    "deploys_per_student_per_day": 20,  # 다시 배포 포함
    "projects_per_student": 3,  # 수업 1개에서 학생 1명이 만들 수 있는 프로젝트 수
    "school_storage_mb": 5000,  # 학교 전체 배포 저장 용량
    "deploy_block_secrets": True,  # API 키·비밀 키가 보이면 배포를 막음(끄면 경고만)
}


def school_policy(school: School) -> dict:
    p = dict(DEFAULT_SCHOOL_POLICY)
    p.update(school.policy or {})
    return p


def notice_text(school: School) -> str:
    p = school_policy(school)
    if p.get("notice_text"):
        return p["notice_text"]
    teacher_view = (
        "담당 선생님은 수업 지도를 위해 내 AI 대화 내용을 볼 수 있으며, 열람 기록이 남습니다."
        if p["teacher_can_view_ai"]
        else "선생님은 내 AI 대화 내용은 볼 수 없고 사용량(횟수·토큰)만 봅니다."
    )
    return DEFAULT_NOTICE.format(retention=p["ai_retention_days"], teacher_view=teacher_view)


async def active_license(db: AsyncSession, school_id: int, today: date | None = None) -> SchoolLicense | None:
    today = today or datetime.now(timezone.utc).date()
    res = await db.execute(
        select(SchoolLicense)
        .where(
            SchoolLicense.school_id == school_id,
            SchoolLicense.status == "active",
            SchoolLicense.starts_on <= today,
            SchoolLicense.ends_on >= today,
        )
        .order_by(SchoolLicense.ends_on.desc())
    )
    return res.scalars().first()


def license_feature(lic: SchoolLicense | None, feature: str) -> bool:
    if not lic:
        return False
    return bool((lic.features or {}).get(feature, True))


async def count_users(db: AsyncSession, school_id: int, role: str) -> int:
    return (
        await db.execute(select(func.count()).select_from(User).where(User.school_id == school_id, User.role == role, User.is_active.is_(True)))
    ).scalar_one()


async def school_month_cost(db: AsyncSession, school_id: int) -> Decimal:
    now = datetime.now(timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    v = (
        await db.execute(
            select(func.coalesce(func.sum(AIUsageLog.cost_usd), 0)).where(AIUsageLog.school_id == school_id, AIUsageLog.created_at >= start)
        )
    ).scalar_one()
    return Decimal(str(v))
