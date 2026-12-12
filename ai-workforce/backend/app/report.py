"""일일 업무 보고. 실제로 실행·수정·테스트된 항목만 적는다."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from . import config
from . import models as M
from .db import now, session


def _fmt_dur(a, b) -> str:
    if not a or not b:
        return "-"
    m = int((b - a).total_seconds() // 60)
    return f"{m}분"


def build_report(start: datetime | None = None, end: datetime | None = None, summary: dict | None = None) -> str:
    end = end or now()
    start = start or end.replace(hour=0, minute=0, second=0, microsecond=0)
    ing = (summary or {}).get("ingest") or {}
    with session() as s:
        tasks = list(s.scalars(select(M.Task).where(M.Task.parent_id.is_(None), M.Task.updated_at >= start)))
        runs = list(s.scalars(select(M.AgentRun).where(M.AgentRun.started_at >= start, M.AgentRun.started_at <= end)))
        agents = {a.id: a for a in s.scalars(select(M.Agent))}
        qa = list(s.scalars(select(M.QARun).where(M.QARun.created_at >= start)))
        secs = list(s.scalars(select(M.SecurityReview).where(M.SecurityReview.created_at >= start)))
        docs = list(s.scalars(select(M.DocumentUpdate).where(M.DocumentUpdate.created_at >= start)))
    by = lambda st: [t for t in tasks if t.status in st]  # noqa: E731
    L = ["[AI 직원 일일 업무 보고]",
         f"실행 날짜 및 시간: {end:%Y-%m-%d %H:%M} (Asia/Seoul) · 집계 {start:%m-%d %H:%M}~",
         f"Google Docs 확인 상태: {'오류 ' + summary['error'] if summary and summary.get('error') else ('읽음, revision ' + str(summary.get('doc_revision', ''))[:16] if summary and summary.get('doc_revision') else '이번 실행에서 읽지 않음')}",
         f"마지막 확인 이후 신규 요청: {len(ing.get('new', []))}",
         f"수정된 요청: {len(ing.get('modified', []))}",
         f"중복/기존 완료 요청: {len(ing.get('duplicate', []))} / {len(ing.get('already_done', []))}",
         f"문서에서 이미 처리됨(취소선·처리함 표시): {len(ing.get('struck_outside', [])) + len(ing.get('marked_done', []))}",
         "", "[업무 요약]",
         f"신규: {len(by({'NEW'}))}", f"완료: {len(by({'DONE'}))}", f"부분 완료: {len(by({'PARTIAL'}))}",
         f"진행 중: {len(by({'ANALYZING', 'QUEUED', 'IN_PROGRESS', 'COLLABORATING', 'QA_IN_PROGRESS', 'REVIEW_REQUIRED'}))}",
         f"확인 필요/차단: {len(by({'BLOCKED'}))}", f"실패: {len(by({'FAILED'}))}",
         "", "[직원별 업무]"]
    if not runs:
        L.append("실제 실행된 직원 업무 없음")
    for r in runs:
        a = agents.get(r.agent_id)
        L.append(f"{a.name if a else r.agent_id} / {r.purpose} {r.task_id or ''} / {r.status}"
                 f"{(' — ' + r.error[:80]) if r.error else ''} / {_fmt_dur(r.started_at, r.finished_at)}"
                 f"{f' / 비용 ${r.cost_usd:.4f}' if r.cost_usd is not None else ''}")
    L += ["", "[개발 변경사항]"]
    changed = [t for t in tasks if (t.result or {}).get("files")]
    if not changed:
        L.append("코드 변경 없음")
    for t in changed:
        r = t.result
        tq = [q for q in qa if q.task_id == t.id]
        L += [f"- {t.id} 프로젝트: {t.project_id} / 작업 브랜치: {r.get('branch')} {('@' + r['commit'][:8]) if r.get('commit') else '(미커밋)'}",
              f"  수정 파일: {', '.join(r.get('files', [])[:10])}",
              f"  실행한 테스트: {', '.join(f'{q.name}={q.result}' for q in tq) or '없음'}",
              f"  보안 검토: {next((('통과' if x.passed else '실패') + ' ' + x.summary[:60] for x in secs if x.task_id == t.id), '미실행')}"]
    L += ["", "[Google Docs 반영]",
          "취소선 적용 항목: " + (", ".join(d.task_id for d in docs if d.kind == "strikethrough" and d.status == "applied") or "없음"),
          "댓글 작성 항목: " + (", ".join(d.task_id for d in docs if d.kind in ("comment", "reply") and d.status == "applied") or "없음"),
          "미반영 항목 및 이유: " + ("; ".join(f"{d.task_id} {d.kind} {d.error[:60]}" for d in docs if d.status != "applied") or "없음"),
          "", "[다음 작업]",
          "남은 업무: " + (", ".join(t.id for t in by({'NEW', 'QUEUED', 'PARTIAL'})) or "없음"),
          "확인이 필요한 사항: " + ("; ".join(f"{t.id} {t.blocked_reason[:80]}" for t in by({'BLOCKED'})) or "없음"),
          "재시도 대상: " + (", ".join(t.id for t in by({'FAILED', 'BLOCKED'})) or "없음")]
    items = [("신규", x) for x in ing.get("new", [])] + [("수정", x) for x in ing.get("modified", [])] + \
            [("중복", x) for x in ing.get("duplicate", [])] + [("시스템 밖 처리", x) for x in ing.get("struck_outside", [])] + [("문서에 처리함", x) for x in ing.get("marked_done", [])]
    if items:
        L += ["", "[요청 목록·배정 제안]" + (" (규칙 기반 추정 — 실제 배정은 팀장 분석 후)" if summary.get("mode") == "dry-run" else "")]
        for kind, x in items:
            proj = x.get("project_id") or (f"'{x.get('project_tag')}' 미등록" if x.get("project_tag") else "알 수 없음")
            L.append(f"- [{kind}] {x.get('date')} {x.get('task_id', '')} | {x['text'][:70]}")
            L.append(f"    분류 {x.get('category_guess')} · 담당 제안 {x.get('assignee_guess')} · 프로젝트 {proj}"
                     f" · 상세 매칭 {x.get('detail_match')}" + (f" · 이전 원문: {x['previous'][:40]}" if x.get("previous") else ""))
            if x.get("note"):
                L.append(f"    {x['note']}")
            elif not x.get("project_id"):
                L.append("    위험/필요 권한: 프로젝트 경로 등록 전에는 코드 수정 불가(BLOCKED 예정)")
    dc = (summary or {}).get("doc_changes") or {}
    if dc.get("changed") or dc.get("baseline"):
        L += ["", f"[문서에서 달라진 줄] {dc.get('changed', 0)}줄" + (f" — {dc['note']}" if dc.get("note") else "")]
        if dc.get("error"):
            L.append(f"  {dc['error']}")
        names = {"new": "새 요청", "updated": "요구 변경", "detail": "설명 보충", "ignored": "요청 아님/메모"}
        for k, label in names.items():
            for x in dc.get(k, []) or []:
                L.append(f"- [{label}] {x.get('task_id') or ''} | {x.get('text', '')[:70]}"
                         + (f" ({x['note']})" if x.get("note") else "") + (f" — {x['reason'][:60]}" if x.get("reason") else ""))
        for t in dc.get("unclassified", []) or []:
            L.append(f"- [판단 빠짐] {t[:70]}")
        if not any(dc.get(k) for k in names) and dc.get("lines") and not dc.get("error"):
            for t in dc["lines"][:10]:
                L.append(f"- (판단 전) {t[:70]}")
    for p in (summary or {}).get("plans", []) or []:
        L.append(f"  팀장 계획: {p['text'][:40]} → {json.dumps(p['plan'], ensure_ascii=False)[:300] if p['plan'] else '실패: ' + p['error']}")
    if summary and summary.get("note"):
        L += ["", f"참고: {summary['note']}"]
    if summary and summary.get("mode") == "dry-run":
        L.insert(1, "※ DRY RUN — 코드·문서·업무 상태를 바꾸지 않았습니다")
    return "\n".join(L)


def write_report(summary: dict, mode: str) -> Path:
    t = now()
    path = config.REPORTS / f"{t:%Y%m%d-%H%M%S}-{mode}.md"
    body = build_report(summary=summary)
    import json
    path.write_text(body + "\n\n<details><summary>원자료</summary>\n\n```json\n"
                    + json.dumps(summary, ensure_ascii=False, indent=1, default=str) + "\n```\n</details>\n",
                    encoding="utf-8")
    return path


def period(days: int) -> tuple[datetime, datetime]:
    e = now()
    return e - timedelta(days=days), e
