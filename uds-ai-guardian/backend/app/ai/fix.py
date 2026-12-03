"""PHASE 5~7 연결: 수정안 만들기 → 격리 브랜치에 커밋 → 시험(수정 전·후 비교) → 실패면 제한된 재수정 → 보고서 → 승인 요청.

지키는 것
- 저장소 복사본의 기본 브랜치·main·master·production 에는 쓰지 않는다. 브랜치 guardian/fix/{service}/error-{id}.
- 수정 전 상태 = base_commit(백업). 재수정은 매번 base 에서 다시 시작하고, 이전 시도의 diff 는 history 에 남긴다.
- 허용 경로 밖·제외 파일·search 가 정확히 한 번 나오지 않는 수정은 적용하지 않는다.
- 보호 영역(인증·권한·결제·개인정보·DB·암호화·보안·배포 설정)은 '특별 위험'으로 분리해 시험·승인 요청으로 가지 않는다
  (관리자가 '특별 검토 후 계속'을 눌러야 진행).
- 같은 실패가 반복되면 멈춘다. 최대 재수정 횟수·비용 상한을 지킨다. AI 는 승인할 수 없다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import AIRun, ErrorAnalysis, ErrorEvent, ErrorGroup, FixJob, Service, ServiceRepo, SystemSetting, TestRun
from . import budget, checks, prompts, repo, testing
from .analyze import _usage
from .provider import NoKey, get_provider, unwrap

log = logging.getLogger("guardian.fix")
MAX_EDITS, MAX_CHANGED_CHARS = 10, 6000


async def _setting(db, key, default):
    row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    return row.value.get("v", default) if row else default


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hist(job: FixJob, **e) -> None:
    job.history = [*job.history, {"at": _now(), **e}]


async def create_job(db: AsyncSession, group_id: uuid.UUID, *, user_id=None, special_ok: bool = False) -> FixJob:
    g = await db.get(ErrorGroup, group_id)
    if g is None:
        raise LookupError("없는 오류 묶음")
    from .policy import policy
    pol = policy(await db.get(Service, g.service_id))
    if not pol["fix_enabled"]:
        raise LookupError("이 서비스는 AI 수정이 꺼져 있습니다(서비스 AI 정책)")
    if pol["paused"]:
        raise LookupError("이 서비스의 AI 호출이 일시 중지되어 있습니다")
    a = await db.scalar(select(ErrorAnalysis).where(ErrorAnalysis.group_id == g.id, ErrorAnalysis.status == "completed")
                        .order_by(ErrorAnalysis.created_at.desc()))
    if a is None:
        raise LookupError("먼저 AI 분석이 완료돼야 합니다")
    active = await db.scalar(select(FixJob).where(FixJob.group_id == g.id, FixJob.status.in_(
        ("queued", "generating", "testing", "awaiting_approval", "approved", "deploying"))))
    if active is not None:
        raise ValueError("이 오류에 진행 중인 수정 작업이 있습니다")
    n = len(list(await db.scalars(select(FixJob.id).where(FixJob.group_id == g.id))))
    max_att = min(5, int(await _setting(db, "ai_max_fix_attempts", 2)))
    job = FixJob(service_id=g.service_id, group_id=g.id, analysis_id=a.id, status="queued", is_mock=a.is_mock,
                 max_attempts=max_att, created_by_id=user_id, history=[{"at": _now(), "event": "created", "version": n + 1}])
    db.add(job)
    await db.commit()
    return job


def _validate_edits(edits: list[dict], files: dict[str, str], allowed: list[str], exclude: list[str]) -> list[str]:
    errs = []
    if not edits:
        errs.append("수정 내용이 비어 있음")
    if len(edits) > MAX_EDITS:
        errs.append(f"수정이 너무 많음({len(edits)}개, 최대 {MAX_EDITS})")
    total = 0
    for e in edits:
        p = e.get("path", "")
        if ".." in p.split("/") or p.startswith("/"):
            errs.append(f"이상한 경로: {p}")
            continue
        if not repo.match_any(p, allowed):
            errs.append(f"허용 경로 밖: {p}")
        if repo.excluded(p, exclude):
            errs.append(f"제외 파일: {p}")
        src = files.get(p)
        if src is None:
            errs.append(f"보여 주지 않은 파일은 고칠 수 없음: {p}")
            continue
        c = src.count(e.get("search", "\0")) if e.get("search") else 0
        if c != 1:
            errs.append(f"{p}: 찾을 원문이 {c}번 나옴(정확히 1번이어야 함)")
        total += len(e.get("search", "")) + len(e.get("replace", ""))
    if total > MAX_CHANGED_CHARS:
        errs.append(f"바뀌는 양이 너무 큼({total}자)")
    return errs


def _apply(wt: str, edits: list[dict]) -> None:
    for e in edits:
        p = Path(wt) / e["path"]
        raw = p.read_bytes().decode("utf-8")
        crlf = "\r\n" in raw
        text = raw.replace("\r\n", "\n")
        text = text.replace(e["search"].replace("\r\n", "\n"), e["replace"].replace("\r\n", "\n"), 1)
        p.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))


async def run_job(db: AsyncSession, job_id: uuid.UUID) -> FixJob:
    """한 작업을 끝까지(재수정 포함). Celery 작업 본체. 어떤 단계에서 멈췄는지는 status·last_error·history 에."""
    job = await db.get(FixJob, job_id)
    g = await db.get(ErrorGroup, job.group_id)
    svc = await db.get(Service, job.service_id)
    a = await db.get(ErrorAnalysis, job.analysis_id)
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == svc.id))

    async def stop(status: str, msg: str) -> FixJob:
        job.status, job.last_error = status, msg[:1000]
        _hist(job, event=status, detail=msg[:300])
        job.report = render_report(job, g, svc, a, await _runs(db, job))
        await db.commit()
        await _notify(db, svc, job, "failed" if status in ("failed", "blocked", "tests_failed") else "proposed")
        return job

    if r is None:
        return await stop("blocked", "이 서비스의 저장소 복사본이 등록되지 않았습니다")
    if not await _setting(db, "ai_fix_enabled", False) or await _setting(db, "emergency_stop", False):
        return await stop("blocked", "AI 수정안 만들기가 꺼져 있거나 긴급 정지 중")
    s = get_settings()
    if not job.branch:
        version = len(list(await db.scalars(select(FixJob.id).where(FixJob.group_id == g.id, FixJob.branch != ""))))
        job.branch = repo.branch_name(svc.key, str(g.id), version + 1)
        job.base_commit = await asyncio.to_thread(repo.head, r.repo_path, r.default_branch)
        job.workspace_path = str((Path(s.workspace_dir) / svc.key / str(job.id)).resolve())
        try:
            await asyncio.to_thread(repo.create_worktree, r.repo_path, job.workspace_path, job.branch, job.base_commit)
        except repo.RepoError as e:
            return await stop("failed", f"작업 폴더를 만들지 못함: {e}")
        _hist(job, event="workspace", branch=job.branch, base=job.base_commit)
        await db.commit()
    profile = r.test_profile or {}
    files_all = await asyncio.to_thread(repo.ls_files, r.repo_path, job.base_commit)
    ev = await db.scalar(select(ErrorEvent).where(ErrorEvent.group_id == g.id, ErrorEvent.ai_eligible.is_(True))
                         .order_by(ErrorEvent.occurred_at.desc()))
    repro = _repro_paths(profile, g, ev)
    baseline = None
    previous_failure = ""
    while job.attempt < job.max_attempts + 1:   # 처음 1번 + 재수정 max_attempts 번
        await db.refresh(job, ["status"])
        if job.status == "cancelled":           # 도는 중에 취소됨 → 여기서 멈춤(다음 단계로 가지 않음)
            _hist(job, event="stopped_after_cancel", attempt=job.attempt)
            await db.commit()
            return job
        job.attempt += 1
        job.status = "generating"
        await db.commit()
        # 문맥: 분석이 지목한 파일 + 스택의 파일(수정 전 커밋 기준)
        targets = list(dict.fromkeys([*(a.expected_files or []), *[c["path"] for c in (a.code_locations or [])]]))
        files = {}
        for p in targets[:5]:
            if p in files_all:
                t = await asyncio.to_thread(repo.read, r.repo_path, job.base_commit, p, r.exclude_paths)
                if t is not None:
                    files[p] = t
        if not files:
            return await stop("blocked", "AI 가 고칠 파일을 저장소에서 찾지 못했습니다(분석의 예상 파일이 비어 있음)")
        ctx = {"kind": "fix" if job.attempt == 1 else "refix", "analysis": {
            "summary": a.summary, "cause": a.cause, "recommended_fix": a.recommended_fix, "fix_risk": a.fix_risk,
            "code_locations": a.code_locations}, "event": {"error_type": ev.error_type if ev else g.exception_type,
                                                         "message": ev.message if ev else g.title,
                                                         "request_path": ev.request_path if ev else ""},
               "files": files, "allowed": r.allowed_fix_paths, "previous_failure": previous_failure,
               "primary_location": (a.code_locations or [{}])[0] if a.code_locations else {}}
        data, err = await _call(db, job, svc, g, ctx)
        if err:
            return await stop("failed" if err != "budget" else "blocked", err if err != "budget" else "AI 비용 상한")
        if not data.get("can_fix"):
            return await stop("failed", "AI 가 고칠 수 없다고 판단: " + str(data.get("reason", ""))[:300])
        edits = data.get("edits", [])
        problems = _validate_edits(edits, files, r.allowed_fix_paths, r.exclude_paths)
        if problems:
            previous_failure = "수정안이 규칙에 맞지 않음: " + "; ".join(problems)
            _hist(job, event="invalid_edits", attempt=job.attempt, problems=problems[:10])
            if job.attempt > job.max_attempts:
                return await stop("failed", previous_failure)
            await db.commit()
            continue
        # 매 시도를 수정 전 상태에서 다시 시작
        await asyncio.to_thread(repo.git, job.workspace_path, "reset", "--hard", job.base_commit)
        await asyncio.to_thread(_apply, job.workspace_path, edits)
        try:
            head = await asyncio.to_thread(repo.commit_all, job.workspace_path,
                                           f"guardian: {g.title[:60]}\n\nfix job {job.id} attempt {job.attempt}\n"
                                           f"{(data.get('rationale') or '')[:400]}")
        except repo.RepoError as e:
            return await stop("failed", f"커밋 실패: {e}")
        d, names = await asyncio.to_thread(repo.diff, job.workspace_path, job.base_commit, head)
        job.head_commit, job.diff, job.changed_files = head, d[:200_000], names
        job.rationale, job.behavior_change = str(data.get("rationale", ""))[:4000], str(data.get("behavior_change", ""))[:4000]
        findings = checks.pattern_findings(d)
        job.security_findings = findings
        special = checks.classify_special(names, d, r.protected_paths, a.fix_risk)
        job.special_reasons = special
        job.risk_class = "special" if special else "normal"
        _hist(job, event="generated", attempt=job.attempt, commit=head, files=names,
              diff_sha=hashlib.sha256(d.encode()).hexdigest()[:16])
        await db.commit()
        if special and not job_special_ok(job):
            return await stop("needs_special_review", "특별 위험 영역: " + "; ".join(special))
        # 시험
        job.status = "testing"
        await db.commit()
        await _notify(db, svc, job, "testing")
        if baseline is None:
            baseline = await _test(db, job, profile, job.base_commit, "baseline", names, repro)
        after = await _test(db, job, profile, head, "after", names, repro, baseline=baseline, findings=findings)
        verdict = after.summary["verdict"]
        if verdict == "passed":
            job.status = "tests_passed"
            _hist(job, event="tests_passed", attempt=job.attempt)
            job.report = render_report(job, g, svc, a, await _runs(db, job))
            await db.commit()
            return await request_approval_for(db, job, svc, g, a)
        failing = sorted(after.summary["required_failed"] + after.summary["required_blocked"])
        sig = hashlib.sha256(json.dumps(failing).encode()).hexdigest()[:16]
        repeated = sig in job.fail_signatures
        job.fail_signatures = [*job.fail_signatures, sig]
        _hist(job, event="tests_" + verdict, attempt=job.attempt, failing=failing[:20])
        if verdict == "blocked":
            return await stop("tests_failed", "필수 시험을 실행할 수 없음(BLOCKED): " + ", ".join(after.summary["required_blocked"]))
        if repeated:
            return await stop("tests_failed", "같은 시험 실패가 반복되어 멈춤: " + ", ".join(failing))
        if job.attempt > job.max_attempts:
            return await stop("tests_failed", f"재수정 {job.max_attempts}번을 넘겨 멈춤: " + ", ".join(failing))
        details = [f"{r_['name']}: {r_['detail'][:400]}" for r_ in after.results if r_["name"] in failing]
        previous_failure = "이전 수정안이 시험에 실패했다:\n" + "\n".join(details)
        await db.commit()
    return await stop("tests_failed", "시도 횟수 초과")


def job_special_ok(job: FixJob) -> bool:
    return any(h.get("event") == "special_review_ok" for h in job.history)


async def _call(db, job, svc, g, ctx) -> tuple[dict, str]:
    run = AIRun(service_id=svc.id, group_id=g.id, fix_job_id=job.id, kind=ctx["kind"], provider=get_settings().ai_provider,
                prompt_version=prompts.PROMPT_VERSION, status="skipped_disabled",
                input_hash=hashlib.sha256(json.dumps(ctx, sort_keys=True, default=str).encode()).hexdigest())
    db.add(run)
    reason = await budget.check(db)
    if reason:
        run.status, run.error = "skipped_budget", reason[:500]
        await db.commit()
        return {}, "budget"
    try:
        prov = get_provider()
        if prov is None:
            raise NoKey("AI 제공자가 설정되지 않았습니다")
    except NoKey as e:
        run.status, run.error = "blocked_no_key", str(e)[:500]
        await db.commit()
        return {}, f"AI 키 없음: {e}"
    run.provider, run.is_mock, run.model = prov.name, prov.is_mock, prov.model
    try:
        res = await prov.complete(system=prompts.SYSTEM_FIX, user=prompts.fix_user(ctx), schema=prompts.FIX_SCHEMA,
                                  context=ctx)
    except Exception as e:  # noqa: BLE001
        err, partial = unwrap(e)
        if partial:
            _usage(run, partial)
        run.status, run.error = (err.status if err else "failed"), (str(err) if err else e.__class__.__name__)[:500]
        await db.commit()
        return {}, f"AI 호출 실패: {run.error}"
    _usage(run, res)
    run.status = "succeeded"
    await db.commit()
    return res.data, ""


def _repro_paths(profile: dict, g: ErrorGroup, ev: ErrorEvent | None) -> list[str]:
    if not ev or ev.request_method not in ("", "GET"):
        return []
    m = (profile.get("repro") or {}).get(ev.request_path)
    return list(m or [])[:5]


async def _test(db, job, profile, commit, stage, changed, repro, baseline=None, findings=None) -> TestRun:
    import time
    t0 = time.perf_counter()
    await asyncio.to_thread(repo.git, job.workspace_path, "checkout", "--quiet", "--detach", commit)
    try:
        results = await asyncio.to_thread(testing.run_suite, profile, job.workspace_path, changed, stage, repro)
    finally:
        await asyncio.to_thread(repo.git, job.workspace_path, "checkout", "--quiet", job.branch)
    summary = {}
    if stage == "after":
        results, summary = testing.compare(baseline.results if baseline else [], results, findings or [])
    tr = TestRun(fix_job_id=job.id, stage=stage, attempt=job.attempt, commit_sha=commit, results=results,
                 summary=summary, duration_ms=int((time.perf_counter() - t0) * 1000))
    db.add(tr)
    await db.commit()
    return tr


async def _runs(db, job) -> list[TestRun]:
    return list(await db.scalars(select(TestRun).where(TestRun.fix_job_id == job.id).order_by(TestRun.created_at)))


async def request_approval_for(db, job, svc, g, a) -> FixJob:
    from ..opsroom.service import enqueue_delivery, request_approval
    risk = "special" if job.risk_class == "special" else (a.fix_risk if a.fix_risk in ("low", "medium", "high") else "high")
    prefix = "[시험용 모의] " if job.is_mock else ""
    last = (await _runs(db, job))[-1]
    c = last.summary.get("counts", {})
    summary = (f"{a.summary[:300]}\n수정 파일: {', '.join(job.changed_files)}\n시험: 통과 {c.get('PASS', 0)} · 실패 {c.get('FAIL', 0)} · "
               f"미실행 {c.get('BLOCKED', 0)} · 해당 없음 {c.get('NOT_APPLICABLE', 0)}\n브랜치 {job.branch} @ {job.head_commit[:12]}")
    ap = await request_approval(db, svc, title=(prefix + f"{svc.name} 오류 수정안: {g.title}")[:200], summary=summary,
                                risk=risk, kind="deploy", fix_job_id=job.id, commit_sha=job.head_commit, branch=job.branch)
    job.status = "awaiting_approval"
    _hist(job, event="approval_requested", approval=str(ap.id), commit=job.head_commit)
    await db.commit()
    enqueue_delivery(ap.notification_id)
    return job


def render_report(job: FixJob, g: ErrorGroup, svc: Service, a: ErrorAnalysis | None, runs: list[TestRun]) -> str:
    L = [f"# 수정 결과 보고서 — {svc.name}", "", f"- 오류: {g.title} (심각도 {g.severity}, {g.event_count}회)",
         f"- 작업: {job.id} · 상태 **{job.status}** · 시도 {job.attempt}/{job.max_attempts + 1}" + (" · **시험용 모의 AI**" if job.is_mock else ""),
         f"- 브랜치: `{job.branch}` · 수정 전 `{job.base_commit[:12]}` → 수정 후 `{job.head_commit[:12] or '-'}`",
         f"- 위험 등급: {job.risk_class}" + (f" ({'; '.join(job.special_reasons)})" if job.special_reasons else "")]
    if a:
        L += ["", "## AI 분석", f"- 요약: {a.summary}", f"- 원인: {a.cause}", f"- 신뢰도 {a.confidence:.2f} · 수정 위험 {a.fix_risk}"]
    L += ["", "## 변경", f"- 파일: {', '.join(job.changed_files) or '-'}", f"- 이유: {job.rationale or '-'}",
          f"- 동작 변화: {job.behavior_change or '-'}"]
    if job.security_findings:
        L += ["", "## 보안 검사 발견"] + [f"- {f['file']}: {f['issue']}" for f in job.security_findings]
    for t in runs:
        if t.stage != "after":
            continue
        s = t.summary
        L += ["", f"## 시험(시도 {t.attempt}) — {s.get('verdict')}", "| 항목 | 결과 | 수정 전 | 내용 |", "|---|---|---|---|"]
        for r_ in t.results:
            L.append(f"| {r_['name']} | {r_['status']}{' (회귀)' if r_.get('regression') else ''} | {r_.get('baseline', '-')} | "
                     f"{r_['detail'][:80].replace('|', '/').replace(chr(10), ' ')} |")
    if job.last_error:
        L += ["", f"## 멈춘 이유\n{job.last_error}"]
    return "\n".join(L)


async def _notify(db, svc, job, stage) -> None:
    from ..opsroom.contract import AiTaskStatus
    from ..opsroom.service import enqueue_delivery, queue_event
    link = f"{get_settings().public_base_url.rstrip('/')}/ai/jobs/{job.id}"
    env = AiTaskStatus(service_key=svc.key, link=link, task_id=job.id, stage=stage,  # type: ignore[arg-type]
                       summary=(("[시험용 모의] " if job.is_mock else "") + f"수정 작업 {job.status}: {job.last_error or job.branch}")[:300])
    n = await queue_event(db, env, service_id=svc.id)
    await db.commit()
    enqueue_delivery(n.id)
