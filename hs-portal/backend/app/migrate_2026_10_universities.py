"""2026-10 마이그레이션: 대학 정보 · 대학 공시 지표 · 대학 순위 · 진학 실적 검토.

    python -m app.migrate_2026_10_universities status              # 무엇이 적용됐는지 확인
    python -m app.migrate_2026_10_universities upgrade             # 적용(여러 번 돌려도 안전)
    python -m app.migrate_2026_10_universities downgrade --confirm # 되돌리기(새 표·새 칸 삭제)

이 프로젝트는 alembic 을 쓰지 않는다. 서버를 다시 켜면 main.py 의 create_all ·
_ensure_columns · _ensure_indexes 가 같은 일을 하므로 **보통은 upgrade 를 따로 돌릴
필요가 없다.** 이 파일은 (1) 배포 전에 미리 적용·확인하거나 (2) 되돌릴 때 쓴다.

**기존 데이터** — 지우거나 바꾸지 않는다.
  · admission_records.university_id : 새 칸, 기존 행은 비어 있다(NULL). 이름으로 집계는 그대로.
  · admission_settings.admin_hold    : 새 칸, 기존 학교는 모두 '보류 아님'.
  · 새 표 universities · university_metrics · ranking_sources · university_rankings ·
    university_sync_logs · university_requests · data_change_logs · metric_rank_settings 는
    비어서 시작한다. region_groups · region_sidos(권역 설정)는 처음 읽을 때 기본 7개 권역으로 채운다.
    → 배포만으로 학생 화면에 새로 공개되는 데이터는 없다(대학·순위를 관리자가 넣어야 보인다).

**downgrade 주의** — 새 표를 지우므로 그동안 넣은 대학·순위·지표·변경 이력이 사라진다.
반드시 DB 를 백업한 뒤 `--confirm` 을 붙여 실행한다. SQLite 는 외래키가 걸린 칸을 지울 수
없어 admission_records.university_id 는 값만 비우고 칸은 남긴다(쓰는 코드가 없으면 무해하다).
"""
from __future__ import annotations

import sys

from sqlalchemy import inspect, text

from .database import engine

NEW_COLUMNS = {
    "admission_records": {
        "university_id": "INTEGER REFERENCES universities(id)",
    },
    "metric_sources": {
        "per_school": "BOOLEAN NOT NULL DEFAULT {TRUE}",
        "started_at": "{TS}",
        "progress_done": "INTEGER NOT NULL DEFAULT 0",
        "progress_total": "INTEGER NOT NULL DEFAULT 0",
    },
    "admission_settings": {
        "admin_hold": "BOOLEAN NOT NULL DEFAULT {FALSE}",
        "admin_hold_reason": "VARCHAR(300) DEFAULT ''",
        "admin_reviewed_at": "{TS}",
    },
}
# 지울 때는 이 순서(외래키를 거는 쪽부터)
NEW_TABLES = ("metric_sources", "eval_results", "eval_runs", "eval_indicators", "eval_areas", "eval_models",
              "university_external_ids", "university_rankings", "university_metrics", "university_requests",
              "university_sync_logs", "data_change_logs", "ranking_sources", "metric_rank_settings",
              "region_sidos", "region_groups", "universities")
NEW_INDEXES = {"ix_admission_records_university_id": ("admission_records", "university_id")}


def _ddl(sql: str) -> str:
    pg = engine.dialect.name == "postgresql"
    return (sql.replace("{TRUE}", "TRUE" if pg else "1")
               .replace("{FALSE}", "FALSE" if pg else "0")
               .replace("{TS}", "TIMESTAMP" if pg else "DATETIME"))


def status() -> dict:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    out = {"tables": {t: t in tables for t in NEW_TABLES}, "columns": {}, "indexes": {}}
    for table, cols in NEW_COLUMNS.items():
        have = {c["name"] for c in insp.get_columns(table)} if table in tables else set()
        out["columns"][table] = {c: c in have for c in cols}
    for name, (table, _col) in NEW_INDEXES.items():
        have = {i["name"] for i in insp.get_indexes(table)} if table in tables else set()
        out["indexes"][name] = name in have
    return out


def ensure_indexes() -> None:
    """이미 있던 표에 새로 단 칸의 색인. create_all 은 기존 표의 색인을 만들지 않는다."""
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for name, (table, col) in NEW_INDEXES.items():
            if table in tables and col in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({col})"))


def upgrade() -> None:
    from . import models  # noqa: F401 (메타데이터 등록)
    from .database import Base
    # 새 표를 먼저 만든다 — admission_records.university_id 가 universities 를 가리킨다.
    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables[t] for t in reversed(NEW_TABLES)])
    print("  + 표 " + ", ".join(reversed(NEW_TABLES)) + " (없으면 만듦)")
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, cols in NEW_COLUMNS.items():
            if table not in tables:
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for col, ddl in cols.items():
                if col not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {_ddl(ddl)}"))
                    print(f"  + {table}.{col}")
    ensure_indexes()
    print("  + 색인 " + ", ".join(NEW_INDEXES))


def downgrade() -> None:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    sqlite = engine.dialect.name == "sqlite"
    with engine.begin() as conn:
        for name, (table, _c) in NEW_INDEXES.items():
            if table in tables:
                conn.execute(text(f"DROP INDEX IF EXISTS {name}"))
        for table, cols in NEW_COLUMNS.items():
            if table not in tables:
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for col in cols:
                if col not in have:
                    continue
                if sqlite and col == "university_id":
                    conn.execute(text(f"UPDATE {table} SET {col} = NULL"))
                    print(f"  ~ {table}.{col} 값 비움(SQLite 는 외래키 칸을 지울 수 없어 칸은 남김)")
                    continue
                conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {col}"))
                print(f"  - {table}.{col}")
        for t in NEW_TABLES:
            if t in tables:
                conn.execute(text(f"DROP TABLE {t}"))
                print(f"  - 표 {t}")


def main(argv) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "upgrade":
        upgrade()
    elif cmd == "downgrade":
        if "--confirm" not in argv:
            print("downgrade 는 대학·순위·지표·변경 이력 표를 지웁니다. DB 를 백업한 뒤 --confirm 을 붙여 실행하세요.")
            return 1
        downgrade()
    elif cmd != "status":
        print(__doc__)
        return 1
    st = status()
    for t, ok in st["tables"].items():
        print(f"표 {t}: {'있음' if ok else '없음'}")
    for table, cols in st["columns"].items():
        print(f"{table}: " + ", ".join(f"{c}{'' if ok else '(없음)'}" for c, ok in cols.items()))
    for name, ok in st["indexes"].items():
        print(f"색인 {name}: {'있음' if ok else '없음'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
