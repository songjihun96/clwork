"""관리 명령.

  python -m app.manage init                       표 만들기·분야 넣기
  python -m app.manage create-admin 메일 이름 [--ceo]   첫 관리자(대표) 만들기 — 비밀번호를 묻고 OTP 키를 보여 준다
  python -m app.manage daily                      매일 도는 일
  python -m app.manage seed                       개발용 예시 데이터(운영에서는 거부)
"""
import getpass
import sys

import pyotp

from . import config
from .db import Base, SessionLocal, engine
from .models import User
from .security import hash_pw, pw_rule
from .services import ensure_fields


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    Base.metadata.create_all(engine)
    db = SessionLocal()
    ensure_fields(db)
    cmd = argv[0]
    if cmd == "init":
        print("준비 완료")
    elif cmd == "create-admin":
        email, name = argv[1].lower(), (argv[2] if len(argv) > 2 else "총괄관리자")
        if db.query(User).filter(User.email == email).first():
            print("이미 있는 이메일이에요")
            return 1
        pw = getpass.getpass("비밀번호(8자 이상, 영문·숫자): ")
        pw_rule(pw)
        secret = pyotp.random_base32()
        db.add(User(role="admin", email=email, pw_hash=hash_pw(pw), email_verified=True, admin_name=name,
                    is_ceo="--ceo" in argv, otp_secret=secret))
        db.commit()
        print("관리자를 만들었어요. 인증 앱(Google Authenticator 등)에 아래 키를 등록하세요.")
        print("OTP 키:", secret)
        print("등록 주소:", pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="강사잇다 관리자"))
    elif cmd == "invite-admin":
        # 비밀번호를 남이 정하지 않게: 초대 링크(72시간)를 만들어 본인이 비밀번호·OTP 를 설정한다
        from .models import AuditLog
        from .security import make_token
        email, name = argv[1].lower(), (argv[2] if len(argv) > 2 and not argv[2].startswith("--") else "총괄관리자")
        u = db.query(User).filter(User.email == email).first()
        if u and (u.role != "admin" or u.pw_hash):
            print("이미 가입된 이메일이에요")
            return 1
        if not u:
            u = User(role="admin", email=email, admin_name=name, is_ceo="--ceo" in argv, otp_secret=pyotp.random_base32())
            db.add(u)
            db.flush()
            db.add(AuditLog(admin_id=None, action="admin.invite", target=f"user:{u.id}", after={"email": email, "ceo": u.is_ceo, "by": "manage"}))
            db.commit()
        print(f"{config.PUBLIC_BASE_URL}/admin/invite?token={make_token('invite', u.id, minutes=60 * 72)}")
    elif cmd == "daily":
        from .jobs import run_daily
        print(run_daily(db))
    elif cmd == "seed":
        if config.IS_PRODUCTION:
            print("운영 서버에는 예시 데이터를 넣지 않아요")
            return 1
        from .seed import seed
        seed(db)
    else:
        print(__doc__)
        return 1
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
