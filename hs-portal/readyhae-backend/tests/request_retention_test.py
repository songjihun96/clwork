"""이용권 신청·개발자에게 보내기 보관 기간 파기(retention.purge_requests, 2026-11-26) 시험. 서버 없이 돈다.

    python tests/request_retention_test.py

처리 끝난 지 1년 지난 신청·문의는 지우고, 입금·개통까지 간 신청은 5년, 처리 중·답 안 한 것과 최근 것은 남는지 본다.
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

DB = Path(tempfile.gettempdir()) / "readyhae_request_retention.db"
if DB.exists():
    DB.unlink()
os.environ["ENV"] = "development"
os.environ.setdefault("SECRET_KEY", "readyhae-dev-api-only-secret-key-0000000000")
os.environ["READYHAE_DB_FILE"] = str(DB)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import DevInquiry, LicenseApplication  # noqa: E402
from app import retention  # noqa: E402

Base.metadata.create_all(engine)
ok = fail = 0


def chk(name, cond):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(("  OK  " if cond else "  FAIL") + "  " + name)


now = datetime.utcnow()
old1 = now - timedelta(days=400)        # 1년 넘음
old6 = now - timedelta(days=365 * 5 + 30)  # 5년 넘음
recent = now - timedelta(days=30)

with SessionLocal() as db:
    def lic(name, status, when):
        db.add(LicenseApplication(school_name=name, contact_name="가상", contact_phone="010-0000-0000",
                                  plan="flat", status=status, created_at=when, updated_at=when))

    def inq(title, status, when):
        db.add(DevInquiry(title=title, status=status, created_at=when, updated_at=when))

    lic("취소 1년 지남", "cancelled", old1)
    lic("연락만 1년 지남", "contacted", old1)
    lic("취소 최근", "cancelled", recent)
    lic("개통 1년 지남", "done", old1)
    lic("입금 5년 지남", "paid", old6)
    inq("답함 1년 지남", "answered", old1)
    inq("닫음 1년 지남", "closed", old1)
    inq("답 안 함 1년 지남", "new", old1)
    inq("답함 최근", "answered", recent)
    db.commit()
    r = retention.purge_requests(db, now)
    db.commit()
    left_lic = {x.school_name for x in db.query(LicenseApplication)}
    left_inq = {x.title for x in db.query(DevInquiry)}

chk("취소·연락만 된 신청 1년 지나면 지움", "취소 1년 지남" not in left_lic and "연락만 1년 지남" not in left_lic)
chk("최근 신청은 남음", "취소 최근" in left_lic)
chk("개통한 신청은 1년 지나도 남음(5년)", "개통 1년 지남" in left_lic)
chk("입금한 신청도 5년 지나면 지움", "입금 5년 지남" not in left_lic)
chk("답한·닫은 문의 1년 지나면 지움", "답함 1년 지남" not in left_inq and "닫음 1년 지남" not in left_inq)
chk("아직 답 안 한 문의는 남음", "답 안 함 1년 지남" in left_inq)
chk("최근 문의는 남음", "답함 최근" in left_inq)
chk("지운 개수 보고", r == {"license_contract": 1, "license_other": 2, "dev_inquiry": 2})

print(f"\n{ok}/{ok + fail} 통과")
sys.exit(1 if fail else 0)
