"""이력관리 표 모양(회의 결정 2026-12-06)과 횟수 제한 429 머리글 시험. DB 를 만들지 않고 모델만 본다."""

import os
import sys
import tempfile
from pathlib import Path

if "app.database" not in sys.modules:      # 혼자 돌릴 때도 개발 DB 파일을 건드리지 않게
    os.environ["CHULGEUN_DB_FILE"] = str(Path(tempfile.mkdtemp(prefix="chulgeun-schema-test-")) / "t.db")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app import ratelimit  # noqa: E402
from app.models import Base  # noqa: E402

NEW = ("chulgeun_resumes", "chulgeun_cover_letters", "resume_comments", "resume_ai_consents")


def test_index_names_do_not_clash():
    names = {ix.name for t in Base.metadata.tables.values() for ix in t.indexes}
    assert "ix_chulgeun_cover_letters_member_updated" in names
    assert "ix_chulgeun_resume_comments_target" in names
    assert "ix_cover_letters_member_updated" not in names and "ix_resume_comments_target" not in names
    all_ix = [ix.name for t in Base.metadata.tables.values() for ix in t.indexes]
    assert len(all_ix) == len(set(all_ix))


def test_columns():
    t = Base.metadata.tables
    assert all(n in t for n in NEW)
    assert "picked_records" not in t["chulgeun_cover_letters"].c        # 쓰지 않는 칸은 뺌
    cs = t["resume_ai_consents"].c
    assert cs.policy_date.nullable and cs.revoked_at.nullable
    # 기존 표는 그대로
    assert "picked_records" in t["cover_letters"].c


class _Q:
    def __init__(self, n):
        self.n = n

    def filter(self, *a):
        return self

    def count(self):
        return self.n


class _DB:
    def __init__(self, n):
        self.n = n

    def query(self, *_):
        return _Q(self.n)


def test_ratelimit_429_headers():
    with pytest.raises(HTTPException) as e:
        ratelimit.check(_DB(5), "b", "k", 5, 600)
    assert e.value.status_code == 429 and e.value.detail == ratelimit.BUSY
    assert e.value.headers == {"X-Error-Code": "rate_limited", "Retry-After": "600"}
    ratelimit.check(_DB(4), "b", "k", 5, 600)     # 한도 안이면 그냥 지나간다
