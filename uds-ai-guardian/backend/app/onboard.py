"""PHASE 10(가정): 서비스 등록만으로 연동 — 프로필(JSON) 하나로 서비스·환경·저장소 규칙·시험 설정·AI 정책을 넣는다.

    python -m app.cli onboard-service --profile ../onboarding/profiles/udj.json [--repo PATH] \
           [--ingest-key production --key-out ../.local/keys/udj-production.env]

- 이미 있으면 고친다(여러 번 돌려도 같음). 서비스 원본 코드·운영 서버에는 아무것도 하지 않는다.
- 저장소(--repo)는 Guardian 이 관리하는 '읽기 전용 복사본'(git). 없으면 저장소 규칙만 적어 두고 AI 수정은 막힌 채로 둔다.
- 수집 키는 --key-out 파일(권한 600)에만 쓴다(화면에 찍지 않음).
"""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from sqlalchemy import select

from .ai import repo as R
from .models import Service, ServiceCredential, ServiceEnvironment, ServiceRepo
from .security import encrypt

REQUIRED = ("key", "name", "data_sensitivity")


def load_profile(path: str) -> dict:
    return validate_profile(json.loads(Path(path).read_text(encoding="utf-8")))


def validate_profile(p: dict) -> dict:
    if not isinstance(p, dict) or not isinstance(p.get("service"), dict):
        raise ValueError("프로필에 service 가 없습니다")
    for k in REQUIRED:
        if k not in p.get("service", {}):
            raise ValueError(f"프로필 service.{k} 가 없습니다")
    if p["service"]["data_sensitivity"] not in ("low", "medium", "high", "very_high"):
        raise ValueError("data_sensitivity 값")
    for e in p.get("environments", []):
        if e["name"] not in ("production", "staging", "development"):
            raise ValueError("환경 이름")
    return p


async def onboard(db, profile: dict, repo_path: str | None = None, ingest_env: str | None = None,
                  key_out: str | None = None) -> dict:
    sp = profile["service"]
    svc = await db.scalar(select(Service).where(Service.key == sp["key"], Service.deleted_at.is_(None)))
    created = svc is None
    if svc is None:
        svc = Service(key=sp["key"], name=sp["name"])
        db.add(svc)
    svc.name, svc.description = sp["name"], sp.get("description", "")
    svc.data_sensitivity, svc.is_pilot = sp["data_sensitivity"], bool(sp.get("is_pilot", False))
    ap = profile.get("ai_policy") or {}
    svc.ai_policy = {k: bool(ap[k]) for k in ("ai_allowed", "auto_analyze", "fix_enabled", "paused") if k in ap}
    from .collect.policy import validate as _cv
    if profile.get("collect_policy") is not None:
        svc.collect_policy = _cv(profile["collect_policy"])
    await db.flush()
    await db.refresh(svc, ["environments"])
    have = {e.name: e for e in svc.environments}
    for e in profile.get("environments", []):
        row = have.get(e["name"]) or ServiceEnvironment(service_id=svc.id, name=e["name"])
        row.base_url, row.health_url = e.get("base_url", ""), e.get("health_url", "")
        row.server_label, row.notes = e.get("server_label", ""), e.get("notes", "")
        if e["name"] not in have:
            db.add(row)
    rp = profile.get("repo", {})
    r = await db.scalar(select(ServiceRepo).where(ServiceRepo.service_id == svc.id))
    repo_state = "없음(AI 수정 막힘)"
    if repo_path:
        repo_path = R.check_repo_path(repo_path)                    # Guardian 사본 폴더 안만
        R.head(repo_path, rp.get("default_branch", "main"))        # git 저장소·브랜치 확인
        if r is None:
            r = ServiceRepo(service_id=svc.id, repo_path=repo_path)
            db.add(r)
        r.repo_path, r.default_branch = repo_path, rp.get("default_branch", "main")
        r.allowed_fix_paths = rp.get("allowed_fix_paths", [])
        r.protected_paths = list(dict.fromkeys(R.PROTECTED_DEFAULT + rp.get("protected_paths", [])))
        r.exclude_paths = rp.get("exclude_paths", [])
        r.test_profile = profile.get("test_profile", {})
        r.notes = profile.get("notes", "")
        repo_state = "등록"
    key_info = None
    if ingest_env:
        await db.flush()
        env = await db.scalar(select(ServiceEnvironment).where(ServiceEnvironment.service_id == svc.id,
                                                               ServiceEnvironment.name == ingest_env))
        if env is None:
            raise ValueError("그 환경이 프로필에 없습니다")
        sec = secrets.token_urlsafe(32)
        c = ServiceCredential(service_id=svc.id, name=f"ingest-{ingest_env}-{secrets.token_hex(3)}", kind="ingest_key",
                              secret_encrypted=encrypt(sec), secret_last4=sec[-4:])
        db.add(c)
        await db.flush()
        if key_out:
            out = Path(key_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(f"GUARDIAN_KEY_ID={c.id}\nGUARDIAN_KEY_SECRET={sec}\nGUARDIAN_SERVICE={svc.key}\n"
                           f"GUARDIAN_ENVIRONMENT={ingest_env}\n", encoding="utf-8")
            try:
                os.chmod(out, 0o600)
            except OSError:
                pass
        key_info = {"key_id": str(c.id), "written_to": key_out}
    await db.commit()
    return {"service": svc.key, "created": created, "environments": [e["name"] for e in profile.get("environments", [])],
            "repo": repo_state, "ingest_key": key_info, "ai_policy": profile.get("ai_policy", {})}
