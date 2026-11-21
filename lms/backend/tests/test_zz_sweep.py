"""전체 점검: 모든 GET 주소를 여러 사람(비로그인·학습자·강사·기관 관리자·다른 기관 관리자·플랫폼 관리자)으로
불러서 서버 오류(500)가 하나도 없는지 본다. 다른 테스트가 데이터를 많이 만든 뒤 돌도록 파일 이름을 zz 로 시작한다.

경로 변수는 이름만으로 무엇인지 알 수 없어(cid 가 강의일 수도 교육과정일 수도) 여러 번호를 넣어 본다.
4xx(권한 없음·없음)는 정상 응답이다. 500 과 처리되지 않은 예외만 실패로 친다.
"""

import re

from fastapi.testclient import TestClient

from app.main import app
from conftest import PW

IDS = ["1", "2", "3", "5", "999999"]
STR = {"code": ["nope"], "provider": ["google", "nope"], "lang": ["ko"], "path": ["master.m3u8", "../x"], "token": ["bad"],
       "ver": ["1", "2"], "pkg_id": ["1"]}
SKIP = {"/api/health"}


def _routes():
    for r in app.routes:
        if getattr(r, "methods", None) and "GET" in r.methods and r.path.startswith("/api") and r.path not in SKIP:
            yield r.path


def _expand(path):
    params = re.findall(r"{(\w+)(?::path)?}", path)
    combos = [path]
    for p in params:
        vals = STR.get(p, IDS)
        combos = [c.replace(re.search(r"{%s(?::path)?}" % p, c).group(0), v, 1) for c in combos for v in vals]
    return combos


def test_no_get_endpoint_crashes(client):
    raw = TestClient(app, raise_server_exceptions=False)

    def login(tenant, login_id):
        r = raw.post("/api/auth/login", json={"login_id": login_id, "password": PW}, headers={"X-Tenant": tenant})
        assert r.status_code == 200, r.text
        return {"X-Tenant": tenant, "Authorization": f"Bearer {r.json()['token']}"}

    plat = raw.post("/api/platform/auth/login", json={"login_id": "root", "password": PW}).json()["token"]
    who = {
        "비로그인": {"X-Tenant": "alpha"},
        "학습자": login("alpha", "kim"),
        "강사": login("alpha", "teacher"),
        "기관관리자": login("alpha", "admin"),
        "다른기관관리자": login("beta", "admin"),
        "플랫폼관리자": {"X-Tenant": "alpha", "Authorization": f"Bearer {plat}"},
    }
    errors, calls = [], 0
    for path in _routes():
        for url in _expand(path):
            for name, h in who.items():
                if path.startswith("/api/platform") and name not in ("플랫폼관리자", "학습자"):
                    continue
                calls += 1
                try:
                    r = raw.get(url, headers=h)
                except Exception as exc:  # 처리되지 않은 예외
                    errors.append(f"{name} GET {url} → 예외 {type(exc).__name__}: {exc}")
                    continue
                if r.status_code >= 500 and r.status_code != 503:   # 503 = 외부 서비스 미설정(의도된 응답)
                    errors.append(f"{name} GET {url} → {r.status_code} {r.text[:200]}")
    assert calls > 1000
    assert not errors, f"{len(errors)}건 / {calls}회 호출\n" + "\n".join(errors[:60])


WRITE_SKIP = ("/api/platform/backups", "/api/platform/maintenance", "/api/platform/restore", "/api/admin/backup")


def test_no_write_endpoint_crashes_on_bad_input(client):
    """쓰기 주소(POST·PUT·PATCH·DELETE)에 빈 값·엉뚱한 값을 보내도 500 없이 알맞은 오류(4xx)로 답해야 한다."""
    raw = TestClient(app, raise_server_exceptions=False)

    def login(tenant, login_id):
        r = raw.post("/api/auth/login", json={"login_id": login_id, "password": PW}, headers={"X-Tenant": tenant})
        return {"X-Tenant": tenant, "Authorization": f"Bearer {r.json()['token']}"}

    plat = raw.post("/api/platform/auth/login", json={"login_id": "root", "password": PW}).json()["token"]
    who = {"학습자": login("alpha", "kim"), "기관관리자": login("alpha", "admin"),
           "플랫폼관리자": {"X-Tenant": "alpha", "Authorization": f"Bearer {plat}"}}
    bodies = [{}, {"title": "", "body": "", "name": "x" * 5000}, {"id": "abc", "user_ids": "x", "items": None}]
    errors, calls = [], 0
    for r in app.routes:
        methods = (getattr(r, "methods", None) or set()) - {"GET", "HEAD"}
        if not methods or not r.path.startswith("/api") or r.path.startswith(WRITE_SKIP):
            continue
        if r.path.endswith(("/logout", "/withdraw", "/sessions/{sid}")):
            continue   # 점검용 로그인을 끊지 않게
        for method in methods:
            for url in _expand(r.path)[:3]:
                for name, h in who.items():
                    if r.path.startswith("/api/platform") and name != "플랫폼관리자":
                        continue
                    for body in (bodies if method != "DELETE" else [None]):
                        calls += 1
                        try:
                            resp = raw.request(method, url, headers=h, json=body)
                        except Exception as exc:
                            errors.append(f"{name} {method} {url} {body!s:.40} → 예외 {type(exc).__name__}: {exc}")
                            continue
                        if resp.status_code >= 500 and resp.status_code != 503:
                            errors.append(f"{name} {method} {url} {body!s:.40} → {resp.status_code} {resp.text[:160]}")
    assert calls > 500
    assert not errors, f"{len(errors)}건 / {calls}회 호출\n" + "\n".join(errors[:80])
