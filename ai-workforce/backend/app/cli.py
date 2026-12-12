"""명령줄: python -m app.cli <명령>

run-now      문서 확인부터 업무 파이프라인 실행(토글이 켜진 단계까지만)
dry-run      문서 읽기·요청 분석·배정 계획만(코드·문서 수정 없음). --with-agents 면 팀장에게 계획을 물어봄
status       전체 업무·직원 상태
retry        재시도 가능한 실패·차단 업무 다시 실행
report       오늘 보고서 출력
auth-google  Google OAuth 승인(브라우저) 및 권한 점검
agents       직원 목록·활성·설정 버전·검증 상태 (--verify <id|all> 로 실제 호출 검증)
projects     등록 프로젝트·연결 상태
scheduled    예약 실행 진입점(OS 스케줄러가 부름)
"""
from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import select


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    ap = argparse.ArgumentParser(prog="aiw", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run-now", "dry-run", "status", "retry", "report", "auth-google", "agents",
                                    "projects", "scheduled"])
    ap.add_argument("--doc-json", help="Google API 대신 documents.get JSON 파일로 읽기(시험·오프라인)")
    ap.add_argument("--with-agents", action="store_true")
    ap.add_argument("--verify", help="agents: 실제 호출 검증할 직원 ID 또는 all")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    from .main import bootstrap
    bootstrap()
    from . import models as M
    from .db import session

    if a.cmd in ("run-now", "dry-run", "retry"):
        from .orchestrator import run_pipeline
        r = run_pipeline(a.cmd, trigger="manual", doc_json=a.doc_json, with_agents=a.with_agents)
        if a.json:
            print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
        else:
            from pathlib import Path
            print(Path(r["report"]).read_text(encoding="utf-8").split("<details>")[0])
            print(f"\n보고서: {r['report']}")
        return 0 if r["status"] == "success" else 1
    if a.cmd == "scheduled":
        from .scheduler import scheduled_run
        print(json.dumps(scheduled_run(), ensure_ascii=False, default=str)[:2000])
        return 0
    if a.cmd == "status":
        with session() as s:
            for t in s.scalars(select(M.Task).where(M.Task.parent_id.is_(None)).order_by(M.Task.request_date)):
                print(f"{t.id}  {t.status:15} {t.project_id or '-':12} {t.title[:60]}")
            print()
            for ag in s.scalars(select(M.Agent)):
                print(f"{ag.id:25} {ag.employment:8} {ag.status:12} {ag.current_task_id or ''}")
        return 0
    if a.cmd == "report":
        from .report import build_report
        print(build_report())
        return 0
    if a.cmd == "auth-google":
        from .google_ws import client as g
        st = g.auth_status()
        if not st["valid"] and st["client_secret"]:
            print("브라우저에서 Google 계정 승인을 진행하세요…")
            st = g.run_oauth_flow()
        print(json.dumps(st, ensure_ascii=False, indent=1))
        if st["valid"]:
            from .core import get_setting
            from . import config
            doc_id = get_setting("google").get("doc_id") or config.DEFAULT_DOC_ID
            doc = g.GoogleClient.from_saved().get_document(doc_id)
            print(f"문서 읽기 확인: '{doc.get('title')}' 탭 {len(doc.get('tabs', []))}개, revision {doc.get('revisionId', '')[:12]}…")
        return 0 if st["valid"] else 2
    if a.cmd == "agents":
        from . import registry
        if a.verify:
            with session() as s:
                ids = [x.id for x in s.scalars(select(M.Agent))] if a.verify == "all" else [a.verify]
            for i in ids:
                print(json.dumps(registry.verify_agent(i), ensure_ascii=False))
        with session() as s:
            for ag in s.scalars(select(M.Agent)):
                print(f"{ag.id:25} {ag.name:12} 모델 {ag.model:7} 설정 v{ag.config_version} 검증 {ag.verified:10} {ag.verify_detail[:50]}")
        from .runner import cli_status
        print("\nClaude CLI:", json.dumps(cli_status(force=True), ensure_ascii=False))
        return 0
    if a.cmd == "projects":
        from . import config, registry
        print(f"설정 파일: {config.PROJECTS_FILE} ({'있음' if config.PROJECTS_FILE.exists() else '없음 — config/projects.example.yaml 참고'})")
        for p in registry.project_list():
            print(f"{p.id:15} {p.connected:8} {p.path}  {p.connect_detail}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
