"""운영실 관리 명령.

  python -m app.manage invite 송지훈 --owner     # 초대 링크(72시간) — 처음 사람은 --owner
  python -m app.manage users                     # 등록된 사람
  python -m app.manage deactivate 2              # 사람 끄기(로그인·알림 멈춤)
  python -m app.manage test-sms 01012345678      # 문자 시험
  python -m app.manage summary                   # 어제 요약 글
  python -m app.manage agent-token               # 수집기 토큰 새로 만들기(.env 의 OPS_AGENT_TOKENS 에 넣기)
"""

from __future__ import annotations

import secrets
import sys

from . import auth, ingest, sms
from .core import PUBLIC_URL, ex, fmt_phone, norm_phone, q


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    cmd, rest = argv[0], argv[1:]
    if cmd == "invite":
        names = [a for a in rest if not a.startswith("--")]
        if not names:
            print("이름을 적어 주세요")
            return 1
        tok = auth.create_invite(" ".join(names), "owner" if "--owner" in rest else "member", None)
        print(f"{PUBLIC_URL}/join/{tok}")
        print("72시간 안에 휴대폰에서 열어 번호를 등록하세요.")
        return 0
    if cmd == "users":
        for u in q("SELECT * FROM users ORDER BY id"):
            print(u["id"], u["name"], fmt_phone(u["phone"]), u["role"], "켜짐" if u["active"] else "꺼짐",
                  u["last_login_at"] or "-")
        return 0
    if cmd == "deactivate":
        ex("UPDATE users SET active=0 WHERE id=?", int(rest[0]))
        ex("DELETE FROM sessions WHERE user_id=?", int(rest[0]))
        print("껐습니다")
        return 0
    if cmd == "test-sms":
        print(sms.send([norm_phone(rest[0])], "[운영실] 시험 문자입니다."))
        return 0
    if cmd == "summary":
        print(ingest.daily_summary(rest[0] if rest else None))
        return 0
    if cmd == "agent-token":
        print(secrets.token_urlsafe(32))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
