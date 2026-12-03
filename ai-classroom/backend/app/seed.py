"""기본 데이터(제공자·모델 가격)와 개발용 데모 데이터.

모델 가격은 이 파일에 '초기값'으로만 있고, 운영 중에는 최고 관리자 화면(ai_models 표)에서 고친다.
- Anthropic: 2026-11 기준 공개 가격(입력/출력 100만 토큰당 USD)
- OpenAI: 공개 가격을 확인하지 못한 값이므로 price_checked_on 을 비워 두었다 → 관리자 화면에 '가격 확인 필요'로 보인다.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AIModel, AIProvider, ClassGroup, ClassMember, School, SchoolLicense, SystemSetting, User
from .security import hash_password

# 프롬프트 캐시 단가(쓰기, 읽기). 없는 모델은 입력가 × 1.25 / × 0.1 로 계산한다.
# Opus 5.5·Sonnet 5.5 읽기 단가는 2026-11 공개가(0.05×), 쓰기는 5분 캐시 1.25×. Haiku 5.5 읽기 단가는 확인하지 못해 기본 배율을 쓴다.
CACHE_PRICES = {"claude-opus-5-5": ("5", "0.20"), "claude-sonnet-5-5": ("2.5", "0.10")}

PROVIDERS = [("anthropic", "Anthropic Claude"), ("openai", "OpenAI GPT"), ("mock", "Mock (개발·시험용)")]

MODELS = [
    # provider, model_id, 표시 이름, 입력가, 출력가, 확인일, 최대 출력, 옵션, 순서
    ("anthropic", "claude-opus-5-5", "Claude Opus 5.5", "4", "20", date(2026, 11, 3), 4096, {"effort": "low", "fallbacks": "default"}, 10),
    ("anthropic", "claude-sonnet-5-5", "Claude Sonnet 5.5", "2", "10", date(2026, 11, 3), 4096, {"effort": "low", "fallbacks": "default"}, 20),
    ("anthropic", "claude-haiku-5-5", "Claude Haiku 5.5", "0.10", "0.50", date(2026, 11, 3), 4096, {"effort": "low"}, 30),
    ("openai", "gpt-5", "GPT-5", "1.25", "10", None, 4096, {"reasoning_effort": "low"}, 40),
    ("openai", "gpt-5-mini", "GPT-5 mini", "0.25", "2", None, 4096, {"reasoning_effort": "low"}, 50),
    ("mock", "mock-tutor", "Mock 튜터(개발용)", "1", "2", None, 2048, {}, 90),
]


async def seed_base(db: AsyncSession) -> None:
    for pid, name in PROVIDERS:
        if not await db.get(AIProvider, pid):
            db.add(AIProvider(id=pid, display_name=name, enabled=True))
    await db.flush()
    for prov, mid, name, pin, pout, checked, mx, opts, order in MODELS:
        exists = (await db.execute(select(AIModel.id).where(AIModel.provider_id == prov, AIModel.model_id == mid))).first()
        if not exists:
            db.add(
                AIModel(
                    provider_id=prov,
                    model_id=mid,
                    display_name=name,
                    input_price_per_mtok=Decimal(pin),
                    output_price_per_mtok=Decimal(pout),
                    price_checked_on=checked,
                    max_output_tokens=mx,
                    options=opts,
                    sort_order=order,
                    cache_write_price_per_mtok=Decimal(CACHE_PRICES[mid][0]) if mid in CACHE_PRICES else None,
                    cache_read_price_per_mtok=Decimal(CACHE_PRICES[mid][1]) if mid in CACHE_PRICES else None,
                )
            )
    if not await db.get(SystemSetting, "usd_krw"):
        db.add(SystemSetting(key="usd_krw", value={"rate": 1400}))
    await db.commit()


async def create_super_admin(db: AsyncSession, username: str, password: str, name: str = "최고 관리자") -> User:
    u = User(username=username, name=name, role="super_admin", password_hash=hash_password(password))
    db.add(u)
    await db.commit()
    return u


DEMO_PASSWORD = "demo-pass-2026"


async def seed_demo(db: AsyncSession, students: int = 24) -> dict:
    """개발용: 학교 2곳(격리 시험용), 관리자·교사·학생 계정. 모든 비밀번호는 DEMO_PASSWORD."""
    await seed_base(db)
    if (await db.execute(select(User.id).where(User.username == "super"))).first():
        return {"skipped": True}
    pw = hash_password(DEMO_PASSWORD)
    db.add(User(username="super", name="플랫폼 관리자", role="super_admin", password_hash=pw))
    out = {}
    for code, name in (("demo", "데모고등학교"), ("other", "다른중학교")):
        s = School(name=name, code=code, region="서울", policy={})
        db.add(s)
        await db.flush()
        today = date.today()
        db.add(SchoolLicense(school_id=s.id, plan="school", starts_on=today - timedelta(days=1), ends_on=today + timedelta(days=365), max_teachers=20, max_students=500, features={"screen_monitoring": True, "ai_practice": True}, monthly_ai_budget_usd=Decimal("50")))
        db.add(User(username=f"{code}-admin", name=f"{name} 관리자", role="school_admin", school_id=s.id, password_hash=pw))
        db.add(User(username=f"{code}-teacher", name="김교사" if code == "demo" else "박교사", role="teacher", school_id=s.id, password_hash=pw))
        db.add(User(username=f"{code}-teacher2", name="이보조" if code == "demo" else "최보조", role="teacher", school_id=s.id, password_hash=pw))
        cg = ClassGroup(school_id=s.id, name="1학년 3반" if code == "demo" else "2학년 1반", year=today.year)
        db.add(cg)
        await db.flush()
        n = students if code == "demo" else 3
        surnames = "김이박최정강조윤장임한오서신권황안송류홍"
        given = ["민준", "서연", "도윤", "하은", "시우", "지유", "주원", "서윤", "예준", "하린", "지호", "수아"]
        for i in range(1, n + 1):
            u = User(
                username=f"{code}-s{i:02d}",
                name=surnames[i % len(surnames)] + given[i % len(given)],
                role="student",
                school_id=s.id,
                student_number=f"10{i:02d}" if code == "demo" else f"20{i:02d}",
                password_hash=pw,
            )
            db.add(u)
            await db.flush()
            db.add(ClassMember(class_id=cg.id, user_id=u.id, role="student"))
        out[code] = {"school_id": s.id, "class_id": cg.id}
    await db.commit()
    return out
