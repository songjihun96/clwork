"""학생 프로젝트 임시 배포: 업로드 검증·보안·배포·재배포·격리·한도·만료·삭제·제출."""
import io
import zipfile
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import live_session, ready_student

from app.deploy.providers import PROVIDERS, DeployError, LocalProvider
from app.deploy.validate import Limits, ValidationError, read_zip, validate
from app.preview_server import app as preview_app
from app.services.deploy_service import drain_queue, expire_and_warn

VITE_DIST = {
    "index.html": b'<!doctype html><html><head><script type="module" src="/assets/index-abc.js"></script></head><body><div id="root"></div></body></html>',
    "assets/index-abc.js": b"document.getElementById('root').textContent='hello from react'",
    "assets/index-abc.css": b"body{margin:0}",
}


def make_zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


def preview(site_url: str, path: str = "/"):
    host = site_url.split("://", 1)[1].split("/")[0]
    with TestClient(preview_app) as c:
        return c.get(path, headers={"host": host})


# ── 검증(단위) ──


def test_zip_path_traversal_blocked():
    with pytest.raises(ValidationError) as e:
        read_zip(make_zip({"index.html": b"x", "../../evil.html": b"x"}), Limits())
    assert "경로" in e.value.message


def test_excludes_dev_files_and_picks_dist():
    files = {
        "my-site/package.json": b"{}",
        "my-site/src/main.tsx": b"x",
        "my-site/node_modules/react/index.js": b"x",
        "my-site/.env": b"API_KEY=secret",
        "my-site/.git/config": b"x",
        **{f"my-site/dist/{k}": v for k, v in VITE_DIST.items()},
    }
    res, picked = validate(read_zip(make_zip(files), Limits()), Limits())
    assert res.root == "my-site/dist" and set(picked) == set(VITE_DIST)
    assert any(".env" in x for x in res.excluded) and any("node_modules" in x for x in res.excluded)


def test_source_project_without_build_is_explained():
    with pytest.raises(ValidationError) as e:
        validate({"package.json": b"{}", "src/main.tsx": b"x"}, Limits())
    assert "빌드" in e.value.message and "npm run build" in e.value.hint
    with pytest.raises(ValidationError) as e:
        validate({"index.html": b'<script type="module" src="/src/main.tsx"></script>'}, Limits())
    assert "빌드 전" in e.value.message


def test_secrets_blocked_and_pii_warned():
    leaky = {"index.html": b"<h1>hi</h1>", "app.js": b"const KEY='sk-ant-api03-" + b"a" * 40 + b"'"}
    with pytest.raises(ValidationError) as e:
        validate(leaky, Limits())
    assert "비밀 정보" in e.value.message and any("Anthropic" in d for d in e.value.details)
    res, _ = validate(leaky, Limits(block_secrets=False))
    assert any("공개되면 안 되는" in w for w in res.warnings)
    res, _ = validate({"index.html": b"<p>contact: 010-1234-5678</p>"}, Limits())
    assert any("전화번호" in w for w in res.warnings)


def test_limits_size_count_and_server_files():
    with pytest.raises(ValidationError):
        validate({"index.html": b"x", **{f"img/{i}.png": b"x" for i in range(20)}}, Limits(max_files=5))
    with pytest.raises(ValidationError):
        validate({"index.html": b"x" * 2000}, Limits(max_total_bytes=1000))
    res, picked = validate({"index.html": b"x", "server.py": b"import os", "run.exe": b"MZ"}, Limits())
    assert set(picked) == {"index.html"} and len(res.excluded) == 2


def test_zip_bomb_ratio_blocked():
    with pytest.raises(ValidationError):
        read_zip(make_zip({"index.html": b"x", "big.txt": b"0" * (5 * 1024 * 1024)}), Limits(max_ratio=50))


# ── 배포 흐름 ──


def _project(student, sess, title="내 첫 웹사이트"):
    r = student.post(f"/api/student/sessions/{sess['id']}/projects", json={"title": title, "tool": "claude_code"})
    assert r.status_code == 200, r.text
    return r.json()


def _deploy_zip(student, pid, files):
    return student.post(f"/api/student/projects/{pid}/deploy", files={"zip": ("site.zip", make_zip(files), "application/zip")})


def test_deploy_redeploy_isolation_and_preview(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t)
    a, b = as_user("demo-s14"), as_user("demo-s15")
    ready_student(a, sess)
    ready_student(b, sess)
    pa, pb = _project(a, sess), _project(b, sess, "B 사이트")
    r = _deploy_zip(a, pa["id"], VITE_DIST)
    assert r.status_code == 200, r.text
    assert r.json()["project"]["status"] == "queued"
    # 폴더 선택 업로드(브라우저가 보낸 상대 경로)
    r = b.post(f"/api/student/projects/{pb['id']}/deploy", files=[("files", ("dist/index.html", b"<h1>B site</h1>", "text/html"))])
    assert r.status_code == 200, r.text
    t.portal.call(drain_queue)
    pa = next(p for p in a.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"] if p["id"] == pa["id"])
    pb = next(p for p in b.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"] if p["id"] == pb["id"])
    assert pa["status"] == "live" and pb["status"] == "live" and pa["url"] != pb["url"]
    assert "demo" not in pa["url"] and "1014" not in pa["url"]  # 이름·학번 없는 주소
    assert b"react" in preview(pa["url"], "/assets/index-abc.js").content
    assert preview(pa["url"], "/about/team").text.startswith("<!doctype html>")  # SPA 대체
    assert preview(pa["url"], "/assets/nope.js").status_code == 404
    assert b"B site" in preview(pb["url"]).content
    # A 를 다시 배포해도 B 는 그대로
    _deploy_zip(a, pa["id"], {"index.html": b"<h1>A version 2</h1>"})
    t.portal.call(drain_queue)
    assert b"A version 2" in preview(pa["url"]).content and b"B site" in preview(pb["url"]).content
    pa2 = next(p for p in a.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"] if p["id"] == pa["id"])
    assert pa2["version"] == 2 and pa2["url"] == pa["url"]
    # 다른 학생·다른 학교 접근 차단
    assert b.patch(f"/api/student/projects/{pa['id']}", json={"title": "해킹"}).status_code == 404
    assert _deploy_zip(b, pa["id"], VITE_DIST).status_code == 404
    assert b.delete(f"/api/student/projects/{pa['id']}").status_code == 404
    other_t = as_user("other-teacher")
    assert other_t.get(f"/api/teacher/sessions/{sess['id']}/projects").status_code == 404
    assert other_t.post(f"/api/teacher/projects/{pa['id']}/extend", json={"days": 3}).status_code == 404
    # 교사는 학생별 목록을 본다
    lst = t.get(f"/api/teacher/sessions/{sess['id']}/projects").json()["projects"]
    assert {p["id"] for p in lst} >= {pa["id"], pb["id"]} and all(p["student_name"] for p in lst)
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_invalid_upload_message_and_status(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t)
    st = as_user("demo-s16")
    ready_student(st, sess)
    p = _project(st, sess)
    r = _deploy_zip(st, p["id"], {"package.json": b"{}", "src/App.jsx": b"x"})
    assert r.status_code == 422 and "빌드" in r.json()["detail"]["message"]
    proj = st.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"][0]
    assert proj["status"] == "failed" and "npm run build" in proj["error_message"]
    r = st.post(f"/api/student/projects/{p['id']}/deploy", files={"zip": ("x.zip", b"not a zip", "application/zip")})
    assert r.status_code == 422 and "ZIP" in r.json()["detail"]["message"]
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_limits_projects_daily_and_extra(as_user):
    admin = as_user("demo-admin")
    pol = admin.get("/api/school/policy").json()["policy"]
    admin.put("/api/school/policy", json={**pol, "projects_per_student": 1, "deploys_per_student_per_day": 1})
    try:
        t = as_user("demo-teacher")
        sess = live_session(t)
        st = as_user("demo-s17")
        ready_student(st, sess)
        p = _project(st, sess)
        r = st.post(f"/api/student/sessions/{sess['id']}/projects", json={"title": "둘째"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "project_limit"
        assert _deploy_zip(st, p["id"], VITE_DIST).status_code == 200
        t.portal.call(drain_queue)
        r = _deploy_zip(st, p["id"], VITE_DIST)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "daily_limit"
        pid = next(x["participant_id"] for x in t.get(f"/api/teacher/sessions/{sess['id']}/participants").json() if x["student_id"] == st.me["id"])
        t.post(f"/api/teacher/participants/{pid}/deploy-extra", json={"extra": 1})  # 교사가 추가 배포 승인
        assert _deploy_zip(st, p["id"], VITE_DIST).status_code == 200
        t.portal.call(drain_queue)
        t.post(f"/api/teacher/sessions/{sess['id']}/end")
    finally:
        admin.put("/api/school/policy", json=pol)


def test_school_storage_limit(as_user):
    admin = as_user("demo-admin")
    pol = admin.get("/api/school/policy").json()["policy"]
    admin.put("/api/school/policy", json={**pol, "school_storage_mb": 10})
    try:
        t = as_user("demo-teacher")
        sess = live_session(t)
        st = as_user("demo-s18")
        ready_student(st, sess)
        p = _project(st, sess)
        big = {"index.html": b"<h1>x</h1>", "video.mp4": __import__("os").urandom(11 * 1024 * 1024)}
        r = _deploy_zip(st, p["id"], big)
        assert r.status_code == 422 and "저장 용량" in r.json()["detail"]["message"]
        t.post(f"/api/teacher/sessions/{sess['id']}/end")
    finally:
        admin.put("/api/school/policy", json=pol)


def test_expiry_extend_delete_and_submission_retention(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t)
    st = as_user("demo-s19")
    ready_student(st, sess)
    p = _project(st, sess)
    _deploy_zip(st, p["id"], VITE_DIST)
    t.portal.call(drain_queue)
    proj = st.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"][0]
    assert proj["expires_at"]  # 기본 7일
    sub = st.post(f"/api/student/projects/{p['id']}/submit", json={"message": "완성했어요"}).json()
    assert sub["url_at_submit"] == proj["url"]
    # 교사 검토 → 학생에게 의견, 메모·점수는 학생에게 안 보임
    t.post(f"/api/teacher/submissions/{sub['id']}/review", json={"status": "revision_requested", "feedback": "메뉴 글자를 키워 주세요", "teacher_note": "디자인 우수", "score": "A"})
    mine = st.get(f"/api/student/sessions/{sess['id']}/projects").json()["submissions"][0]
    assert mine["status"] == "revision_requested" and mine["feedback"] == "메뉴 글자를 키워 주세요" and mine["score"] is None and "teacher_note" not in mine
    # 교사 연장
    ext = t.post(f"/api/teacher/projects/{p['id']}/extend", json={"days": 3}).json()
    assert ext["expires_at"] > proj["expires_at"]

    # 만료 처리: 시각을 과거로 → 미리보기는 즉시 410, 정리 작업 후 삭제
    from app import db as db_module
    from app.models import StudentProject, utcnow

    async def make_expired():
        async with db_module.SessionLocal() as db:
            obj = await db.get(StudentProject, p["id"])
            obj.expires_at = utcnow() - timedelta(minutes=1)
            await db.commit()
            LocalProvider().set_expiry(obj.site_id, obj.version, obj.expires_at)

    t.portal.call(make_expired)
    assert preview(proj["url"]).status_code == 410
    assert t.portal.call(expire_and_warn)["expired"] == 1
    t.portal.call(drain_queue)
    projs = t.get(f"/api/teacher/sessions/{sess['id']}/projects").json()
    assert projs["projects"][0]["status"] == "expired" and projs["projects"][0]["url"] is None
    assert preview(proj["url"]).status_code == 404
    # 배포가 지워져도 제출 기록은 남는다
    assert projs["projects"][0]["submission"]["id"] == sub["id"]
    # 교사 삭제 후에도 제출 기록 유지
    t.delete(f"/api/teacher/projects/{p['id']}")
    t.portal.call(drain_queue)
    projs = t.get(f"/api/teacher/sessions/{sess['id']}/projects").json()
    assert not projs["projects"] and projs["archived_submissions"][0]["id"] == sub["id"]
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_provider_failure_retries_then_succeeds(as_user, monkeypatch):
    calls = {"n": 0}
    real = PROVIDERS["local"].deploy

    def flaky(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise DeployError("일시적인 네트워크 오류")
        return real(*a, **kw)

    monkeypatch.setattr(PROVIDERS["local"], "deploy", flaky)
    t = as_user("demo-teacher")
    sess = live_session(t)
    st = as_user("demo-s20")
    ready_student(st, sess)
    p = _project(st, sess)
    _deploy_zip(st, p["id"], VITE_DIST)
    t.portal.call(drain_queue)
    proj = st.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"][0]
    assert proj["status"] == "queued" and "다시 시도" in proj["error_message"]

    from app import db as db_module
    from app.models import DeploymentJob, utcnow

    async def due_now():
        async with db_module.SessionLocal() as db:
            for j in (await db.execute(__import__("sqlalchemy").select(DeploymentJob).where(DeploymentJob.status == "queued"))).scalars().all():
                j.next_attempt_at = utcnow()
            await db.commit()

    t.portal.call(due_now)
    t.portal.call(drain_queue)
    proj = st.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"][0]
    assert proj["status"] == "live" and calls["n"] == 2
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_twenty_concurrent_deploys_stay_separate(as_user):
    t = as_user("demo-teacher")
    sess = live_session(t)
    students = []
    for i in range(1, 21):
        st = as_user(f"demo-s{i:02d}")
        ready_student(st, sess)
        p = _project(st, sess, f"사이트 {i}")
        assert _deploy_zip(st, p["id"], {"index.html": f"<h1>student page {i}</h1>".encode()}).status_code == 200
        students.append((st, p, i))
    t.portal.call(drain_queue, 60)
    urls = set()
    for st, p, i in students:
        proj = next(x for x in st.get(f"/api/student/sessions/{sess['id']}/projects").json()["projects"] if x["id"] == p["id"])
        assert proj["status"] == "live"
        assert f"student page {i}</h1>".encode() in preview(proj["url"]).content
        urls.add(proj["url"])
    assert len(urls) == 20
    t.post(f"/api/teacher/sessions/{sess['id']}/end")


def test_super_deploy_status_hides_secrets(as_user, monkeypatch):
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "r2_secret_access_key", "R2SECRET-should-not-leak-1234567890")
    sup = as_user("super")
    r = sup.get("/api/super/deploy")
    assert r.status_code == 200 and "R2SECRET" not in r.text
    d = r.json()
    assert d["provider"]["active"] == "local" and any(p["id"] == "cloudflare_r2" and p["configured"] is False for p in d["provider"]["providers"])
    st = as_user("demo-s21")
    assert st.get("/api/super/deploy").status_code == 403


def test_r2_provider_requests(monkeypatch, tmp_path):
    """Cloudflare R2(S3 API) 호출 모양을 botocore Stubber 로 확인(네트워크 없음)."""
    from datetime import datetime, timezone

    import boto3
    from botocore.stub import ANY, Stubber

    from app.config import get_settings
    from app.deploy.providers import CloudflareR2Provider

    s = get_settings()
    for k, v in {"r2_account_id": "acc", "r2_access_key_id": "k", "r2_secret_access_key": "s", "r2_bucket": "previews"}.items():
        monkeypatch.setattr(s, k, v)
    prov = CloudflareR2Provider()
    client = boto3.client("s3", endpoint_url="https://acc.r2.cloudflarestorage.com", aws_access_key_id="k", aws_secret_access_key="s", region_name="auto")
    prov._client = client
    (tmp_path / "index.html").write_text("<h1>x</h1>")
    stub = Stubber(client)
    stub.add_response("put_object", {}, {"Bucket": "previews", "Key": "abcdefabcdef1234/v2/index.html", "Body": ANY, "ContentType": "text/html; charset=utf-8", "CacheControl": "no-cache"})
    stub.add_response("put_object", {}, {"Bucket": "previews", "Key": "abcdefabcdef1234/_meta.json", "Body": ANY, "ContentType": "application/json"})
    stub.add_response(
        "list_objects_v2",
        {"Contents": [{"Key": "abcdefabcdef1234/_meta.json"}, {"Key": "abcdefabcdef1234/v1/index.html"}, {"Key": "abcdefabcdef1234/v2/index.html"}], "IsTruncated": False},
        {"Bucket": "previews", "Prefix": "abcdefabcdef1234/", "MaxKeys": 1000},
    )
    stub.add_response("delete_objects", {}, {"Bucket": "previews", "Delete": {"Objects": [{"Key": "abcdefabcdef1234/v1/index.html"}], "Quiet": True}})
    with stub:
        url = prov.deploy("abcdefabcdef1234", 2, tmp_path, datetime.now(timezone.utc))
    stub.assert_no_pending_responses()
    assert url.startswith("http") and "abcdefabcdef1234" in url
