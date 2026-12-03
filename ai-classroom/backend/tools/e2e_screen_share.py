"""브라우저 종단 시험: 실제 화면 공유(WebRTC) · 질문 · AI 실습 · 재접속 · 수업 종료.

개발 서버(API 8510, 화면 5210)와 데모 데이터(seed-demo)가 떠 있어야 한다.
Chromium 계열(Edge)의 가짜 화면 캡처(--use-fake-device-for-media-stream)로 getDisplayMedia 를 실행한다.
학생은 화면의 '화면 공유 시작' 버튼을 실제로 누르고, 교사 화면에서 <video> 가 실제 프레임을 받는지 확인한다.

    .venv/Scripts/python tools/e2e_screen_share.py --students 20
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

SHOTS = Path(__file__).resolve().parents[2] / "docs" / "screenshots"
import asyncio
import json
import sys
import time

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

BASE = os.environ.get("E2E_BASE", "http://localhost:5210")
PW = "demo-pass-2026"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(("  PASS " if ok else "  FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)


async def api(ctx: BrowserContext, method: str, path: str, body: dict | None = None):
    if method != "GET":
        cookies = {c["name"]: c["value"] for c in await ctx.cookies()}
        if "ac_csrf" not in cookies:
            await ctx.request.get(BASE + "/api/auth/csrf")
            cookies = {c["name"]: c["value"] for c in await ctx.cookies()}
        r = await ctx.request.fetch(BASE + path, method=method, data=json.dumps(body or {}), headers={"Content-Type": "application/json", "X-CSRF-Token": cookies["ac_csrf"]})
    else:
        r = await ctx.request.get(BASE + path)
    if not r.ok:
        raise RuntimeError(f"{method} {path} → {r.status} {await r.text()}")
    return await r.json()


async def login(browser: Browser, username: str, viewport=(1280, 800)) -> BrowserContext:
    ctx = await browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, locale="ko-KR")
    await api(ctx, "POST", "/api/auth/login", {"username": username, "password": PW})
    return ctx


async def video_frames(page: Page) -> int:
    return await page.evaluate("() => [...document.querySelectorAll('.tile video')].filter(v => v.videoWidth > 0 && v.readyState >= 2).length")


async def wait_for(fn, timeout: float, interval: float = 0.5):
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        last = await fn()
        if last:
            return last
        await asyncio.sleep(interval)
    return last


async def main(n: int, headless: bool) -> int:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            channel="msedge",
            headless=headless,
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                "--auto-select-desktop-capture-source=Entire screen",
                "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
            ],
        )
        # ── 교사: 수업 만들고 시작 ──
        tctx = await login(browser, "demo-teacher", viewport=(1920, 3000))
        sess = await api(tctx, "POST", "/api/teacher/sessions", {"title": f"E2E 화면 공유 {n}명", "class_id": 1, "ai_max_messages_per_student": 5})
        sess = await api(tctx, "POST", f"/api/teacher/sessions/{sess['id']}/start")
        sid, code = sess["id"], sess["join_code"]
        print(f"수업 {sid} 시작, 코드 {code}", flush=True)
        tpage = await tctx.new_page()
        await tpage.goto(f"{BASE}/teacher/sessions/{sid}")
        await tpage.wait_for_selector("text=실시간 연결됨", timeout=15000)
        check("교사 관제실 실시간 연결", True)

        # ── 학생 n명: 코드 입장 → 안내 확인 → 화면 공유 시작(버튼 클릭) ──
        students: list[tuple[BrowserContext, Page, str]] = []

        async def student(i: int):
            uname = f"demo-s{i:02d}"
            ctx = await login(browser, uname, viewport=(1100, 720))
            page = await ctx.new_page()
            await page.goto(f"{BASE}/student")
            await page.fill("input[aria-label='참여 코드']", code)
            await page.click("button:has-text('입장')")
            await page.wait_for_selector("text=수업 이용 안내", timeout=15000)
            await page.check("input[type=checkbox]")
            await page.click("button:has-text('확인하고 수업 들어가기')")
            await page.wait_for_selector("button:has-text('화면 공유 시작'):not([disabled])", timeout=20000)
            await page.click("button:has-text('화면 공유 시작')")
            await page.wait_for_selector("text=화면 공유 중", timeout=15000)
            students.append((ctx, page, uname))

        t0 = time.monotonic()
        for batch in range(0, n, 5):  # 5명씩 동시에
            await asyncio.gather(*(student(i) for i in range(batch + 1, min(n, batch + 5) + 1)))
        check(f"학생 {n}명 코드 입장·안내 확인·화면 공유 승인", len(students) == n, f"{time.monotonic() - t0:.1f}s")

        # ── 교사 화면에서 n개 영상이 실제 프레임을 받는지 ──
        t1 = time.monotonic()
        got = await wait_for(lambda: _at_least(tpage, n), timeout=60)
        frames = await video_frames(tpage)
        check(f"교사 화면에 학생 {n}명 실시간 화면 표시", frames >= n, f"재생 중 영상 {frames}개, {time.monotonic() - t1:.1f}s")
        await asyncio.sleep(7)  # 인코더가 낮춘 해상도·통계(3초 주기)가 반영될 시간
        thumbs = await tpage.evaluate("() => [...document.querySelectorAll('.tile video')].map(v => v.videoWidth)")
        stats_text = await tpage.evaluate("() => [...document.querySelectorAll('.tile .overlay .badge')].map(b => b.textContent).filter(t => t.includes('fps')).slice(0,3)")
        check("썸네일은 낮은 해상도·프레임으로 수신", bool(thumbs) and max(thumbs) <= 700, f"썸네일 폭 {sorted(set(thumbs))}px, {', '.join(stats_text)}")
        mini = await tpage.evaluate("() => [...document.querySelectorAll('.mini-stat')].map(e => e.innerText.replace(/\\n/g, ' '))")
        check("관제 통계(접속·공유 수)", any(f"{n} 화면 공유 중" in m for m in mini), " / ".join(mini))

        SHOTS.mkdir(parents=True, exist_ok=True)
        await tpage.set_viewport_size({"width": 1680, "height": 1000})
        await asyncio.sleep(3)
        await tpage.screenshot(path=str(SHOTS / "teacher-control-room.png"))
        await tpage.set_viewport_size({"width": 1920, "height": 3000})

        # ── 확대 보기: 고화질 전환 ──
        await tpage.click(".tile >> nth=0")
        await tpage.wait_for_selector(".focus-screen video", timeout=10000)
        size = await wait_for(lambda: tpage.evaluate("() => { const v = document.querySelector('.focus-screen video'); return v && v.videoWidth > 0 ? [v.videoWidth, v.videoHeight] : null }"), timeout=15)
        check("학생 화면 확대 보기", bool(size), f"{size}")
        await tpage.set_viewport_size({"width": 1680, "height": 1000})
        await asyncio.sleep(2)
        await tpage.screenshot(path=str(SHOTS / "teacher-focus-view.png"))
        await tpage.set_viewport_size({"width": 1920, "height": 3000})
        await tpage.keyboard.press("Escape")

        # ── 질문 → 교사 실시간 수신 → 답변 → 학생 실시간 수신 ──
        sctx, spage, sname = students[0]
        await spage.click("button[role=tab]:has-text('질문')")
        await spage.fill("textarea[placeholder^='모르는 부분']", "반복문에서 range(1, 10)은 몇 번 돌아요?")
        await spage.click("button:has-text('선생님께 질문하기')")
        q_ok = await wait_for(lambda: tpage.locator("text=반복문에서 range(1, 10)은 몇 번 돌아요?").count(), timeout=10)
        check("학생 질문 → 교사 실시간 수신", bool(q_ok))
        await tpage.fill("input[placeholder='답변 입력 후 Enter']", "9번이에요. 끝 숫자는 포함되지 않아요.")
        await tpage.press("input[placeholder='답변 입력 후 Enter']", "Enter")
        a_ok = await wait_for(lambda: spage.locator("text=9번이에요. 끝 숫자는 포함되지 않아요.").count(), timeout=10)
        check("교사 답변 → 학생 실시간 수신", bool(a_ok))

        # ── 공지 ──
        await tpage.click("button[role=tab]:has-text('공지')")
        await tpage.fill("textarea[placeholder='학생 화면에 바로 보이는 공지']", "10분 뒤 결과를 발표합니다.")
        await tpage.click("button:has-text('보내기')")
        n_ok = await wait_for(lambda: students[1][1].locator("text=10분 뒤 결과를 발표합니다.").count(), timeout=10)
        check("전체 공지 → 학생 실시간 표시", bool(n_ok))

        # ── AI 실습(Mock 제공자, 스트리밍) ──
        await spage.fill(".composer textarea", "파이썬으로 인사하는 함수를 만들어 줘")
        await spage.press(".composer textarea", "Enter")
        ai_ok = await wait_for(lambda: spage.locator(".code-block").count(), timeout=20)
        check("학생 AI 대화(스트리밍·코드 블록)", bool(ai_ok))
        await spage.click(".code-block button:has-text('복사')")
        copied = await wait_for(lambda: spage.locator(".code-block button:has-text('복사됨')").count(), timeout=3)
        check("코드 복사 버튼", bool(copied))
        await spage.screenshot(path=str(SHOTS / "student-workspace.png"))

        # ── 학생 공유 중지 → 교사 즉시 반영 ──
        s2ctx, s2page, s2name = students[1]
        before = await video_frames(tpage)
        await s2page.click("button:has-text('공유 중지')")
        stopped = await wait_for(lambda: _frames_below(tpage, before), timeout=10)
        check("학생 공유 중지 → 교사 화면에서 즉시 사라짐", bool(stopped), f"{before} → {await video_frames(tpage)}")
        await s2page.click("button:has-text('화면 공유 시작')")
        back = await wait_for(lambda: _at_least(tpage, before), timeout=20)
        check("공유 다시 시작 → 교사 화면 복구", bool(back))

        # ── 네트워크 끊김 → 복구 ──
        s3ctx, s3page, s3name = students[2]
        await tpage.evaluate("() => { window.__rtLog = [] }")
        await s3ctx.set_offline(True)
        await s3page.evaluate("() => 0")
        t_off = time.monotonic()

        async def offline_shown():
            return await tpage.evaluate("() => [...document.querySelectorAll('.tile')].some(t => t.innerText.includes('접속 끊김'))")

        offline_seen = await wait_for(offline_shown, timeout=60, interval=1)
        live_now = await api(tctx, "GET", f"/api/teacher/sessions/{sid}/live")
        offline_ids = [x["student_id"] for x in live_now["students"] if not x["online"]]
        check("학생 네트워크 끊김 → 교사 화면에 접속 끊김 표시", bool(offline_seen), f"{time.monotonic() - t_off:.0f}s, 서버가 본 오프라인 학생 {offline_ids}")
        if not offline_seen:
            parts = await api(tctx, "GET", f"/api/teacher/sessions/{sid}/participants")
            names = [p_["name"] for p_ in parts if p_["student_id"] in offline_ids]
            diag = await tpage.evaluate("(names) => ({rt: [...document.querySelectorAll('.control-head .badge')].map(b => b.innerText).join('|'), tiles: [...document.querySelectorAll('.tile')].filter(t => names.some(n => t.innerText.includes(n))).map(t => t.innerText.split(String.fromCharCode(10)).join(' / '))})", names)
            print("    진단:", names, diag, flush=True)
            msgs = await tpage.evaluate("(ids) => window.__rtLog.filter(m => (m.state && ids.includes(m.state.student_id)) || ids.includes(m.student_id)).map(m => JSON.stringify(m.state ? {t: m.type, on: m.state.online, sh: m.state.sharing, c: m.state.conn_id} : {t: m.type, d: m.data && m.data.kind}))", offline_ids)
            print("    교사가 받은 메시지:", msgs[-15:], flush=True)
        await s3ctx.set_offline(False)
        recovered = await wait_for(lambda: _at_least(tpage, n), timeout=60, interval=1)
        check("네트워크 복구 → 자동 재접속·화면 공유 복구", bool(recovered), f"재생 중 {await video_frames(tpage)}개")

        # ── 화면 밖 카드는 구독 해제(스트림 구독 최적화) ──
        await tpage.set_viewport_size({"width": 1920, "height": 700})
        await asyncio.sleep(5)
        in_view = await tpage.evaluate("() => [...document.querySelectorAll('.tile')].filter(t => { const r = t.getBoundingClientRect(); return r.bottom > -120 && r.top < innerHeight + 120 }).length")
        visible_only = await video_frames(tpage)
        if in_view < n:
            check("보이지 않는 학생 화면은 연결 해제", visible_only <= in_view and visible_only < n, f"화면 안 카드 {in_view}개 → 연결 {visible_only}개 (전체 {n})")
        else:
            print(f"  SKIP 화면 밖 연결 해제 — {n}명이 모두 화면 안에 있음", flush=True)
        await tpage.set_viewport_size({"width": 1920, "height": 3000})

        # ── 화면 공유 권한 거부 → 안내 ──
        dctx = await login(browser, "demo-s21", viewport=(1100, 720))
        await dctx.add_init_script("navigator.mediaDevices.getDisplayMedia = () => Promise.reject(new DOMException('Permission denied', 'NotAllowedError'))")
        await api(dctx, "POST", "/api/student/join", {"code": code})
        await api(dctx, "POST", f"/api/student/sessions/{sid}/ack-notice")
        dpage = await dctx.new_page()
        await dpage.goto(f"{BASE}/student/sessions/{sid}")
        await dpage.wait_for_selector("button:has-text('화면 공유 시작'):not([disabled])", timeout=20000)
        await dpage.click("button:has-text('화면 공유 시작')")
        denied = await wait_for(lambda: dpage.locator("text=화면 공유를 허용하지 않았습니다").count(), timeout=5)
        check("화면 공유 거부 시 다시 시도 안내", bool(denied))
        st = await tpage.evaluate("() => document.body.innerText.includes('화면 공유 안 함')")
        check("거부한 학생은 교사 화면에 '공유 안 함'으로 표시(몰래 캡처 없음)", st)

        # ── 수업 종료 → 학생 퇴장·공유 종료 ──
        tpage.once("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await tpage.click("button:has-text('수업 종료')")
        await tpage.wait_for_url(f"**/teacher/sessions/{sid}/result", timeout=15000)
        ended = await wait_for(lambda: students[3][1].locator("text=수업이 종료되었습니다").count(), timeout=10)
        check("수업 종료 → 학생 화면 종료 안내", bool(ended))
        still = await students[3][1].evaluate("() => document.body.innerText.includes('화면 공유 중')")
        check("수업 종료 → 학생 화면 공유 자동 중지", not still)
        summ = await api(tctx, "GET", f"/api/teacher/sessions/{sid}/summary")
        check("수업 결과 통계 생성", summ["summary"]["screen_share_students"] >= n and summ["summary"]["questions_total"] >= 1, json.dumps({k: summ["summary"][k] for k in ("joined", "screen_share_students", "questions_total", "ai_requests")}, ensure_ascii=False))
        await tpage.set_viewport_size({"width": 1680, "height": 1000})
        await tpage.screenshot(path=str(SHOTS / "teacher-session-result.png"))
        await browser.close()
    failed = [r for r in results if not r[1]]
    print(f"\n결과: {len(results) - len(failed)}/{len(results)} 통과", flush=True)
    return 1 if failed else 0


async def _at_least(page: Page, k: int):
    return (await video_frames(page)) >= k


async def _frames_below(page: Page, k: int):
    return (await video_frames(page)) < k


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--students", type=int, default=20)
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    sys.exit(asyncio.run(main(a.students, not a.headed)))
