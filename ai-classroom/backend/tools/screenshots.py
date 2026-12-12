"""관리자·학생 화면 캡처(개발 서버 + 데모 데이터 필요). docs/screenshots 에 저장."""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from e2e_screen_share import BASE, login  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

SHOTS = Path(__file__).resolve().parents[2] / "docs" / "screenshots"


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="msedge", headless=True)
        for user, pages in (
            ("super", [("/super", "super-overview"), ("/super/schools", "super-schools"), ("/super/ai", "super-ai-models"), ("/super/usage", "super-usage"), ("/super/deploy", "super-deploy"), ("/super/licenses", "super-licenses")]),
            ("demo-admin", [("/school", "school-overview"), ("/school/students", "school-students"), ("/school/policy", "school-policy"), ("/school/records", "school-records"), ("/school/deploy", "school-deploy-licenses")]),
            ("demo-teacher", [("/teacher/sessions/new", "teacher-new-session")]),
        ):
            ctx = await login(b, user, viewport=(1440, 900))
            pg = await ctx.new_page()
            for path, name in pages:
                await pg.goto(BASE + path)
                await pg.wait_for_load_state("networkidle")
                await asyncio.sleep(0.6)
                await pg.screenshot(path=str(SHOTS / f"{name}.png"))
            if user == "demo-teacher":
                await pg.evaluate("() => localStorage.setItem('theme', 'dark')")
                await pg.goto(BASE + "/teacher")
                await pg.wait_for_load_state("networkidle")
                await asyncio.sleep(0.6)
                await pg.screenshot(path=str(SHOTS / "teacher-home-dark.png"))
            await ctx.close()
        ctx = await login(b, "demo-s24", viewport=(390, 844))
        pg = await ctx.new_page()
        await pg.goto(BASE + "/student")
        await pg.wait_for_load_state("networkidle")
        await pg.screenshot(path=str(SHOTS / "student-join-mobile.png"))
        await b.close()
    print("saved to", SHOTS)


asyncio.run(main())
