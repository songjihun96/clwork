// 사용법 영상 촬영 환경: 시연 서버를 띄우고/끄고, 브라우저·찍기 도우미를 준다.
//  - 준비해: readyhae-backend/dev/data 를 video/howto/rdy_demo/data 로 복사해 8810(계정)·8410(API)·5192(화면)로 띄운다.
//  - 기록해: video/recordhae/demo 를 다시 시드해 8801·8101·5191 로 띄운다(이름은 준비해 학생과 같게 맞춤).
import { chromium } from "playwright-core";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
export const HS = path.resolve(here, "../../..");
export const PY = path.resolve(here, "../../school-demo/.venv/Scripts/python.exe");
const RDY_DEMO = path.resolve(here, "../../howto/rdy_demo");
const RH_DEMO = path.resolve(here, "../../recordhae/demo");
const ENV = { ...process.env, PYTHONIOENCODING: "utf-8" };

const portOpen = (port) => new Promise((r) => {
  const s = net.connect(port, "127.0.0.1"); s.on("connect", () => { s.end(); r(true); }); s.on("error", () => r(false));
});
async function waitPort(port, sec = 90) {
  for (let i = 0; i < sec * 2; i++) { if (await portOpen(port)) return; await new Promise((r) => setTimeout(r, 500)); }
  throw new Error(`port ${port} 이 열리지 않음`);
}
const kill = (k) => { try { execFileSync("taskkill", ["/pid", String(k.pid), "/T", "/F"], { stdio: "ignore" }); } catch {} };

export const sqlite = (db, q, params = []) => execFileSync(PY, ["-c",
  `import sqlite3,sys,json;c=sqlite3.connect(sys.argv[1]);r=c.execute(sys.argv[2],json.loads(sys.argv[3])).fetchall();c.commit();print(json.dumps(r,ensure_ascii=False,default=str))`,
  db, q, JSON.stringify(params)], { env: ENV }).toString().trim();

/** 준비해 시연 환경. 돌려주는 stop() 으로 끈다. */
export async function startReadyhae() {
  for (const p of [8810, 8410, 5192]) if (await portOpen(p)) throw new Error(`포트 ${p} 사용 중`);
  const DATA = path.join(RDY_DEMO, "data");
  fs.rmSync(DATA, { recursive: true, force: true });
  fs.cpSync(path.join(HS, "readyhae-backend/dev/data"), DATA, { recursive: true });
  const kids = [
    spawn(PY, [path.join(RDY_DEMO, "run_udj.py")], { stdio: "ignore", env: ENV }),
    spawn(PY, [path.join(RDY_DEMO, "run_api.py")], { stdio: "ignore", env: ENV }),
    spawn("npx", ["vite", "--config", path.join(RDY_DEMO, "vite.rdy.config.mjs")], { cwd: path.join(HS, "frontend-readyhae"), shell: true, stdio: "ignore" }),
  ];
  await waitPort(8810); await waitPort(8410); await waitPort(5192);
  await new Promise((r) => setTimeout(r, 1500));
  return {
    base: "http://127.0.0.1:5192", db: path.join(DATA, "readyhae-dev.db"),
    acc: JSON.parse(fs.readFileSync(path.join(DATA, "dev_accounts.json"), "utf8")),
    stop: () => kids.forEach(kill),
  };
}

/** 기록해 시연 환경(다시 시드 + 이름 맞춤). */
export async function startRecordhae() {
  for (const p of [8801, 8101, 5191]) if (await portOpen(p)) throw new Error(`포트 ${p} 사용 중`);
  execFileSync(PY, [path.join(RH_DEMO, "seed_udj.py")], { stdio: "inherit", env: ENV });
  execFileSync(PY, [path.join(RH_DEMO, "seed_diary.py")], { stdio: "inherit", env: ENV });
  execFileSync(PY, ["-c", `
import re, sqlite3, sys
pairs = [("가상공업고등학교", "가상정보산업고등학교"), ("가상공업고", "가상정보산업고"), ("김가상", "김준비")]
dept = re.compile(r"(?<!컴퓨터)소프트웨어과")
for db in sys.argv[1:]:
    c = sqlite3.connect(db)
    for (t,) in c.execute("select name from sqlite_master where type='table'").fetchall():
        cols = [r[1] for r in c.execute(f'pragma table_info("{t}")') if (r[2] or '').upper() in ('', 'TEXT') or 'CHAR' in (r[2] or '').upper()]
        for col in cols:
            for rid, v in c.execute(f'select rowid, "{col}" from "{t}"').fetchall():
                if not isinstance(v, str): continue
                n = v
                for a, b in pairs: n = n.replace(a, b)
                n = dept.sub("컴퓨터소프트웨어과", n)
                if n != v: c.execute(f'update "{t}" set "{col}"=? where rowid=?', (n, rid))
    c.commit()
`, path.join(RH_DEMO, "data/udj.db"), path.join(RH_DEMO, "data/diary.db")], { stdio: "inherit", env: ENV });
  // 운영처럼 AI 도우미(하루 일기)를 켠다 — 시연 DB 만
  sqlite(path.join(RH_DEMO, "data/diary.db"), "insert or replace into settings(key, value) values ('help_enabled', 'on')");
  const kids = [
    spawn(PY, [path.join(RH_DEMO, "run_udj.py")], { cwd: RH_DEMO, stdio: "ignore", env: ENV }),
    spawn(PY, [path.join(RH_DEMO, "run_diary.py")], { cwd: RH_DEMO, stdio: "ignore", env: ENV }),
    spawn("npx", ["vite", "--config", "../video/recordhae/demo/vite.demo.config.mjs"], { cwd: path.join(HS, "frontend-journal"), shell: true, stdio: "ignore" }),
  ];
  await waitPort(8801); await waitPort(8101); await waitPort(5191);
  await new Promise((r) => setTimeout(r, 1500));
  return {
    base: "http://127.0.0.1:5191", db: path.join(RH_DEMO, "data/diary.db"),
    acc: JSON.parse(fs.readFileSync(path.join(RH_DEMO, "data/accounts.json"), "utf8")),
    stop: () => kids.forEach(kill),
  };
}

const CLEAN = `.fab{display:none!important}html{scroll-behavior:auto!important}
*,*::before,*::after{transition:none!important;animation-duration:0s!important;animation-delay:0s!important;caret-color:transparent!important}`;

/** 촬영기: shot() 은 전체 페이지를 찍고, 찍는 순간의 요소 위치(문서 좌표)를 meta 에 남긴다. */
export function makeCamera({ outDir, pubDir, prefix, metaFile }) {
  fs.mkdirSync(outDir, { recursive: true });
  fs.mkdirSync(path.dirname(metaFile), { recursive: true });
  const META = fs.existsSync(metaFile) ? JSON.parse(fs.readFileSync(metaFile, "utf8")) : { shots: {}, rects: {} };
  const save = () => fs.writeFileSync(metaFile, JSON.stringify(META, null, 1));
  let browser;
  return {
    META, save,
    async open(base, setup) {
      browser ??= await chromium.launch({ channel: "msedge" });
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "ko-KR",
        timezoneId: "Asia/Seoul", colorScheme: "light" });
      if (setup) await setup(ctx);
      const p = await ctx.newPage();
      p.base = base;
      p.on("pageerror", (e) => console.log("pageerror:", e.message));
      p.on("dialog", (d) => d.accept());
      return p;
    },
    async close() { await browser?.close(); save(); },
    async settle(p, ms = 600) {
      await p.waitForLoadState("networkidle").catch(() => {});
      await p.addStyleTag({ content: CLEAN }).catch(() => {});
      await p.evaluate(async () => {
        await document.fonts.ready;
        const imgs = [...document.images].filter((i) => !i.complete);
        await Promise.all(imgs.map((i) => new Promise((r) => { i.onload = i.onerror = r; setTimeout(r, 4000); })));
      });
      await p.waitForFunction(() => !/불러오는 중/.test(document.querySelector("main")?.innerText || ""), null, { timeout: 20000 }).catch(() => {});
      await p.waitForTimeout(ms);
    },
    async go(p, url, ms = 800) { await p.goto(p.base + url, { waitUntil: "domcontentloaded" }); await this.settle(p, ms); },
    /** name: 파일 이름, rects: {키: locator|css}, url: 주소창에 보일 주소 */
    async shot(p, name, { rects = {}, url, full = true } = {}) {
      const file = path.join(outDir, `${name}.png`);
      let h = 900;
      if (full) {
        await p.evaluate(() => window.scrollTo(0, 0));
        h = Math.max(900, await p.evaluate(() => document.documentElement.scrollHeight));
        await p.setViewportSize({ width: 1440, height: h });
        await p.waitForTimeout(600);
      }
      for (const [k, loc] of Object.entries(rects)) {
        const l = typeof loc === "string" ? p.locator(loc).first() : loc.first();
        if (!(await l.count().catch(() => 0))) { console.log("  (no rect)", name, k); continue; }
        // 전체 페이지 샷은 문서 좌표, 화면만 찍은 샷(full:false)은 화면 좌표
        META.rects[`${name}.${k}`] = await l.evaluate((el, doc) => {
          const b = el.getBoundingClientRect();
          return { x: Math.round(b.left + (doc ? scrollX : 0)), y: Math.round(b.top + (doc ? scrollY : 0)), w: Math.round(b.width), h: Math.round(b.height) };
        }, full);
      }
      await p.screenshot({ path: file });
      if (full) { await p.setViewportSize({ width: 1440, height: 900 }); await p.waitForTimeout(200); }
      fs.copyFileSync(file, path.join(pubDir, `${prefix}${name}.png`));
      const u = new URL(p.url());
      META.shots[name] = { h, url: url ?? decodeURIComponent(u.pathname + (u.search || "")) };
      save();
      console.log("shot", name, h);
    },
    async step(name, fn) {
      try { await fn(); } catch (e) { console.log(`!! ${name} 실패: ${e.message.split("\n")[0]}`); }
    },
  };
}
