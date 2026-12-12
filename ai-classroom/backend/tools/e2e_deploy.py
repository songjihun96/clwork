"""브라우저 종단 시험: 학생 20명이 화면에서 동시에 프로젝트를 올려 임시 배포 → 교사 갤러리·검토.

API 서버(8510, 빌드된 화면), 미리보기 서버(8590, app.preview_server), 데모 데이터가 떠 있어야 한다.
    E2E_BASE=http://localhost:8510 .venv/Scripts/python tools/e2e_deploy.py --students 20
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).parent))
from e2e_screen_share import api, check, login, results  # noqa: E402

BASE = os.environ.get("E2E_BASE", "http://localhost:8510")
SHOTS = Path(__file__).resolve().parents[2] / "docs" / "screenshots"
TMP = Path(tempfile.mkdtemp(prefix="aiclass-e2e-"))


def site_zip(i: int, kind: str) -> Path:
    """학생마다 다른 내용의 결과물을 만든다(React 빌드 모양 / 일반 HTML / 폴더로 감싼 Vite dist)."""
    color = ["#4f46e5", "#0ea5e9", "#16a34a", "#f59e0b", "#dc2626"][i % 5]
    page = f'<!doctype html><html><head><meta charset="utf-8"><title>학생 {i}</title><link rel="stylesheet" href="./assets/style.css"></head><body><div id="root"></div><script src="./assets/app.js"></script></body></html>'
    js = f"document.getElementById('root').innerHTML = '<h1>학생 {i}의 웹사이트</h1><p>Claude Code 로 만들었어요.</p>'"
    css = f"body{{font-family:sans-serif;background:{color};color:white;display:grid;place-items:center;height:100vh;margin:0}}"
    files = {"index.html": page, "assets/app.js": js, "assets/style.css": css}
    if kind == "vite-wrapped":
        files = {f"my-app/dist/{k}": v for k, v in files.items()} | {"my-app/package.json": "{}", "my-app/src/main.jsx": "x", "my-app/node_modules/x/index.js": "x", "my-app/.env": "SECRET=1"}
    elif kind == "plain":
        files = {"index.html": f"<!doctype html><meta charset=utf-8><h1>학생 {i}의 웹사이트</h1><p>HTML 로 만들었어요.</p>"}
    p = TMP / f"site{i}.zip"
    with zipfile.ZipFile(p, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return p


def folder(i: int) -> Path:
    d = TMP / f"folder{i}" / "dist"
    (d / "assets").mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(f'<!doctype html><meta charset=utf-8><link rel=stylesheet href="assets/s.css"><h1>학생 {i}의 웹사이트</h1><p>폴더로 올렸어요.</p>', encoding="utf-8")
    (d / "assets" / "s.css").write_text("h1{color:teal}")
    return d


async def fetch_site(url: str) -> tuple[int, str]:
    # *.localhost 를 운영체제가 못 풀 수 있어 127.0.0.1 로 보내고 Host 머리글을 붙인다
    host = url.split("://", 1)[1].split("/")[0]
    port = host.split(":")[1] if ":" in host else "80"
    async with httpx.AsyncClient() as c:
        r = await c.get(f"http://127.0.0.1:{port}/", headers={"host": host})
        return r.status_code, r.text


async def main(n: int) -> int:
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="msedge", headless=True)
        t = await login(b, "demo-teacher", viewport=(1600, 1000))
        sess = await api(t, "POST", "/api/teacher/sessions", {"title": f"E2E 임시 배포 {n}명", "class_id": 1})
        sess = await api(t, "POST", f"/api/teacher/sessions/{sess['id']}/start")
        sid, code = sess["id"], sess["join_code"]
        print(f"수업 {sid}", flush=True)

        pages = []

        async def setup(i: int):
            c = await login(b, f"demo-s{i:02d}", viewport=(1200, 860))
            await api(c, "POST", "/api/student/join", {"code": code})
            await api(c, "POST", f"/api/student/sessions/{sid}/ack-notice")
            pg = await c.new_page()
            await pg.goto(f"{BASE}/student/sessions/{sid}")
            await pg.click("button[role=tab]:has-text('프로젝트')")
            await pg.fill("input[placeholder='새 프로젝트 이름']", f"학생 {i} 소개 사이트")
            await pg.press("input[placeholder='새 프로젝트 이름']", "Enter") if False else await pg.click(".q-item ~ .row button, .row:has(input[placeholder='새 프로젝트 이름']) button")
            await pg.wait_for_selector("button:has-text('올리고 배포하기')", timeout=10000)
            pages.append((i, c, pg))

        for k in range(0, n, 5):
            await asyncio.gather(*(setup(i) for i in range(k + 1, min(n, k + 5) + 1)))
        pages.sort()
        check(f"학생 {n}명 프로젝트 생성(화면)", len(pages) == n)

        # ── 동시 업로드·배포 ──
        async def deploy(i, pg):
            await pg.click("button:has-text('올리고 배포하기')")
            await pg.wait_for_selector("text=폴더 고르기")
            if i % 4 == 0:  # 폴더 선택 업로드
                await pg.set_input_files("input[type=file][multiple]", folder(i))
            else:
                await pg.set_input_files("input[type=file][accept*=zip]", site_zip(i, ["react", "vite-wrapped", "plain"][i % 3]))
            await pg.wait_for_selector("text=파일 검사를 통과했어요", timeout=30000)
            await pg.click(".modal button:has-text('확인')")

        t0 = time.monotonic()
        await asyncio.gather(*(deploy(i, pg) for i, _, pg in pages))
        t_upload = time.monotonic() - t0

        async def all_live():
            projs = (await api(t, "GET", f"/api/teacher/sessions/{sid}/projects"))["projects"]
            return projs if len(projs) == n and all(x["status"] == "live" for x in projs) else None

        projs = None
        end = time.monotonic() + 120
        while time.monotonic() < end and not projs:
            projs = await all_live()
            await asyncio.sleep(1)
        check(f"학생 {n}명 동시 배포 → 전원 배포 완료", bool(projs), f"업로드 {t_upload:.1f}s, 전체 {time.monotonic() - t0:.1f}s")
        projs = projs or (await api(t, "GET", f"/api/teacher/sessions/{sid}/projects"))["projects"]
        urls = {x["url"] for x in projs if x["url"]}
        check("학생마다 다른 주소", len(urls) == n, f"{len(urls)}개")
        ok = 0
        for x in projs:
            num = int(x["title"].split()[1])
            st, body = await fetch_site(x["url"]) if x["url"] else (0, "")
            if st == 200 and (f"학생 {num}의 웹사이트" in body or f"학생 {num}</title>" in body):
                ok += 1
        check("각 주소가 그 학생의 사이트를 보여 줌", ok == n, f"{ok}/{n}")
        badge = await pages[0][2].locator(".badge:has-text('배포 완료')").count()
        check("학생 화면에 '배포 완료' 실시간 표시", badge >= 1)
        # 브라우저에서 학생 사이트 열기(별도 origin)
        sp = await pages[1][1].new_page()
        await sp.goto(projs[1]["url"])
        h1 = await sp.text_content("h1")
        check("브라우저에서 학생 사이트 열림(React 모양은 JS 실행 결과)", h1 is not None and "웹사이트" in h1, h1 or "")
        cookie_visible = await sp.evaluate("() => document.cookie")
        check("학생 사이트에서 관제 툴 쿠키가 보이지 않음", "ac_session" not in cookie_visible and "ac_csrf" not in cookie_visible, repr(cookie_visible))
        await sp.close()

        # ── 다시 배포: 한 학생만 바뀌고 나머지는 그대로 ──
        i0, _, pg0 = pages[0]
        before = {x["id"]: (await fetch_site(x["url"]))[1] for x in projs}
        await pg0.click("button:has-text('다시 배포하기')")
        z = TMP / "redeploy.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("index.html", "<!doctype html><meta charset=utf-8><h1>두 번째 버전</h1>")
        await pg0.set_input_files("input[type=file][accept*=zip]", z)
        await pg0.wait_for_selector("text=파일 검사를 통과했어요", timeout=30000)
        await pg0.click(".modal button:has-text('확인')")
        await asyncio.sleep(4)
        changed = 0
        for x in projs:
            body = (await fetch_site(x["url"]))[1]
            if body != before[x["id"]]:
                changed += 1
                mine = x
        check("다시 배포는 그 학생 사이트만 바꿈", changed == 1 and "두 번째 버전" in (await fetch_site(mine["url"]))[1])

        # ── 잘못된 업로드 안내 ──
        _, _, pg2 = pages[2]
        await pg2.click("button:has-text('다시 배포하기')")
        bad = TMP / "source.zip"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("package.json", "{}")
            zf.writestr("src/App.jsx", "x")
        await pg2.set_input_files("input[type=file][accept*=zip]", bad)
        await pg2.wait_for_selector("text=아직 빌드하지 않은 원본 프로젝트 같아요", timeout=15000)
        check("빌드 전 원본을 올리면 쉬운 안내", True)
        secret = TMP / "secret.zip"
        with zipfile.ZipFile(secret, "w") as zf:
            zf.writestr("index.html", "<h1>x</h1>")
            zf.writestr("app.js", "const key='sk-ant-api03-" + "a" * 40 + "'")
        await pg2.set_input_files("input[type=file][accept*=zip]", secret)
        await pg2.wait_for_selector("text=비밀 정보가 들어 있어 배포를 멈췄어요", timeout=15000)
        check("API 키가 든 결과물은 배포 차단", True)
        await pg2.keyboard.press("Escape")
        st_after = (await fetch_site(projs[2]["url"]))[0]
        check("차단된 재배포 후에도 기존 사이트 유지", st_after == 200)

        # ── 제출 → 교사 갤러리·검토 → 학생에게 의견 ──
        _, _, pg3 = pages[3]
        await pg3.click("button:has-text('제출')")
        await pg3.fill(".modal textarea", "완성했어요! 확인 부탁드려요")
        await pg3.click(".modal button:has-text('제출하기')")
        await asyncio.sleep(1)
        tp = await t.new_page()
        await tp.goto(f"{BASE}/teacher/sessions/{sid}/projects")
        await tp.wait_for_selector(".card iframe", timeout=15000)
        await asyncio.sleep(4)
        frames = await tp.locator(".card iframe").count()
        check("교사 갤러리에 학생 사이트 미리보기", frames >= min(n, 8), f"보이는 미리보기 {frames}개(화면에 보이는 카드만 불러옴)")
        SHOTS.mkdir(parents=True, exist_ok=True)
        await tp.screenshot(path=str(SHOTS / "teacher-project-gallery.png"))
        await tp.click(".card:has-text('제출함') button:has-text('검토')")
        await tp.select_option(".modal select", "revision_requested")
        await tp.fill(".modal textarea >> nth=0", "제목 글자를 더 크게 해 주세요")
        await tp.click(".modal button:has-text('저장')")
        got = await pg3.wait_for_selector("text=제목 글자를 더 크게 해 주세요", timeout=10000)
        check("교사 수정 요청 → 학생 화면 실시간 표시", bool(got))
        await pages[1][2].screenshot(path=str(SHOTS / "student-projects.png"))

        # ── 교사 삭제 → 주소 404, 제출 기록 유지 ──
        target = next(x for x in projs if int(x["title"].split()[1]) == pages[3][0])  # 제출한 학생의 프로젝트
        await api(t, "DELETE", f"/api/teacher/projects/{target['id']}")
        await asyncio.sleep(3)
        check("교사 삭제 → 사이트 사라짐", (await fetch_site(target["url"]))[0] == 404)
        data = await api(t, "GET", f"/api/teacher/sessions/{sid}/projects")
        check("삭제 후에도 제출 기록 유지", any(s["title"] == target["title"] for s in data["archived_submissions"]))
        await api(t, "POST", f"/api/teacher/sessions/{sid}/end")
        await b.close()
    failed = [r for r in results if not r[1]]
    print(f"\n결과: {len(results) - len(failed)}/{len(results)} 통과", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--students", type=int, default=20)
    sys.exit(asyncio.run(main(ap.parse_args().students)))
