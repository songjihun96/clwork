"""시험용: 새로 만드는 학생에게 무료 체험(=이용권)을 준다.

2026-11-22부터 일지도 이용권이 있어야 쓴다(main.require_journal_writer). 일지 쓰기를 시험하는 파일은
`import tests._pass as _pass; _pass.enable()` 을 학생을 만들기 전에 부른다.
무료 체험·이용권 자체를 시험하는 파일(free_trial·trial_notice·journal_lock)은 쓰지 않는다.
"""
from datetime import datetime, timedelta

from sqlalchemy import event


def enable():
    from app.models import Role, User

    @event.listens_for(User, "before_insert")
    def _give_trial(mapper, conn, target):   # noqa: ARG001
        if target.role == Role.student and target.free_trial_start_at is None:
            now = datetime.utcnow()
            target.free_trial_start_at = now - timedelta(days=1)
            target.free_trial_end_at = now + timedelta(days=60)
