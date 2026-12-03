"""서비스별 '시험 환경 점검'을 바로 돌린다(API·Celery 없이) — 결과는 Guardian DB(test_runs, stage=service)와
.local/e2e-results/service-tests-<key>.json 에 남는다. 사용: (backend 폴더에서) python ../pilot/service_tests.py udj diary"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


async def main(keys: list[str]) -> int:
    from sqlalchemy import select

    from app.db import dispose, sessionmaker
    from app.models import Service
    from app.routers.platform import run_service_tests
    out_dir = ROOT / ".local" / "e2e-results"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        for k in keys:
            async with sessionmaker()() as db:
                svc = await db.scalar(select(Service).where(Service.key == k, Service.deleted_at.is_(None)))
                tr = await run_service_tests(db, svc.id)
                rows = [{x: r.get(x) for x in ("name", "category", "status", "ms")} | {"detail": (r.get("detail") or "")[-300:]}
                        for r in tr.results]
                rec = {"service": k, "commit": tr.commit_sha[:12], "summary": tr.summary, "duration_ms": tr.duration_ms,
                       "results": rows}
                (out_dir / f"service-tests-{k}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1),
                                                                 encoding="utf-8")
                print(k, tr.summary, f"{tr.duration_ms / 1000:.0f}s")
                for r in rows:
                    print(f"   {r['status']:<15} {r['name']}  {r['ms'] or 0}ms")
    finally:
        await dispose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
