// 세 서비스 홍보영상(우리동네 직업계고 → 준비해 → 기록해) 캡처
//
//   node capture/capture_trio.mjs            전부
//   node capture/capture_trio.mjs udj        우리동네 직업계고만(운영 사이트 공개 화면, 로그인 안 함)
//   node capture/capture_trio.mjs readyhae   준비해만(개발 서버 — readyhae-udj 8010 · readyhae-api 8400 이 떠 있어야 한다)
//   node capture/capture_trio.mjs recordhae  기록해만(영상용 시연 환경을 이 스크립트가 직접 띄웠다 끈다)
//
// - 준비해: 개발 서버의 가상 학교(가상정보산업고등학교)·가상 학생(김준비)으로 찍는다. 질문은 입력만 하고 올리지 않는다.
// - 기록해: video/recordhae/demo 시연 환경을 다시 시드한 뒤, 같은 학생으로 보이게 이름·학교·학과를
//   준비해와 맞춘다(김가상→김준비, 가상공업고등학교→가상정보산업고등학교, 소프트웨어과→컴퓨터소프트웨어과).
//   AI 는 run_diary.py 의 예시 응답이다(외부 전송 없음).
// - 결과: ../../trio/assets/shots/*.png, public/shots/t_*.png, remotion/trio/meta.json
import { chromium } from "playwright-core";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const HS = path.resolve(here, "../../..");
const OUT = path.resolve(here, "../../trio/assets/shots");
const PUB = path.resolve(here, "../public/shots");
const META_FILE = path.resolve(here, "../remotion/trio/meta.json");
const PY = path.resolve(here, "../../school-demo/.venv/Scripts/python.exe");
const ONLY = process.argv[2] || "all";
fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(path.dirname(META_FILE), { recursive: true });
const META = fs.existsSync(META_FILE) ? JSON.parse(fs.readFileSync(META_FILE, "utf8")) : { shots: {}, rects: {} };
const save = () => fs.writeFileSync(META_FILE, JSON.stringify(META, null, 1));

const CLEAN = `.fab{display:none!important}html{scroll-behavior:auto!important}
*,*::before,*::after{transition:none!important;animation-duration:0s!important;animation-delay:0s!important;caret-color:transparent!important}`;

const browser = await chromium.launch({ channel: "msedge" });

async function newPage(base, setup) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "ko-KR",
    timezoneId: "Asia/Seoul", colorScheme: "light" });
  if (setup) await setup(ctx);
  const p = await ctx.newPage();
  p.base = base;
  p.on("pageerror", (e) => console.log("pageerror:", e.message));
  p.on("dialog", (d) => d.accept());
  return p;
}
async function settle(p, ms = 600) {
  await p.waitForLoadState("networkidle").catch(() => {});
  await p.addStyleTag({ content: CLEAN }).catch(() => {});
  await p.evaluate(async () => {
    await document.fonts.ready;
    for (let i = 0; i < 40; i++) {
      if (!document.querySelector(".material-symbols-outlined") || document.fonts.check('20px "Material Symbols Outlined"')) break;
      await new Promise((r) => setTimeout(r, 150));
    }
    const imgs = [...document.images].filter((i) => !i.complete);
    await Promise.all(imgs.map((i) => new Promise((r) => { i.onload = i.onerror = r; setTimeout(r, 4000); })));
  });
  await p.waitForFunction(() => !/불러오는 중/.test(document.querySelector("main")?.innerText || document.body.innerText.slice(0, 400)),
    null, { timeout: 20000 }).catch(() => {});
  await p.waitForTimeout(ms);
}
async function go(p, url, ms) { await p.goto((url.startsWith("http") ? "" : p.base) + url, { waitUntil: "domcontentloaded" }); await settle(p, ms); }
async function shot(p, name, { full = false, keepScroll = false, url } = {}) {
  const file = path.join(OUT, `${name}.png`);
  let h = 900;
  if (full) {
    h = await p.evaluate(() => document.documentElement.scrollHeight);
    await p.setViewportSize({ width: 1440, height: h });
    await p.waitForTimeout(700);
    await p.screenshot({ path: file });
    await p.setViewportSize({ width: 1440, height: 900 });
    await p.waitForTimeout(200);
  } else {
    if (!keepScroll) await p.evaluate(() => window.scrollTo(0, 0));
    await p.screenshot({ path: file });
  }
  fs.copyFileSync(file, path.join(PUB, `t_${name}.png`));
  const u = new URL(p.url());
  META.shots[name] = { h, url: url ?? decodeURIComponent(u.pathname + (u.search || "")), scrollY: keepScroll ? await p.evaluate(() => Math.round(scrollY)) : 0 };
  save();
  console.log("shot", name, h);
}
/** 요소 위치(문서 좌표, CSS px) */
async function rect(p, key, loc) {
  const l = typeof loc === "string" ? p.locator(loc).first() : loc.first();
  if (!(await l.count())) { console.log("  (no rect)", key); return; }
  META.rects[key] = await l.evaluate((el) => {
    const b = el.getBoundingClientRect();
    return { x: Math.round(b.left + scrollX), y: Math.round(b.top + scrollY), w: Math.round(b.width), h: Math.round(b.height) };
  });
  save();
}
async function step(name, fn) {
  try { await fn(); } catch (e) { console.log(`!! ${name} 실패: ${e.message.split("\n")[0]}`); }
}
const portOpen = (port) => new Promise((r) => {
  const s = net.connect(port, "127.0.0.1"); s.on("connect", () => { s.end(); r(true); }); s.on("error", () => r(false));
});
async function waitPort(port, sec = 60) {
  for (let i = 0; i < sec * 2; i++) { if (await portOpen(port)) return; await new Promise((r) => setTimeout(r, 500)); }
  throw new Error(`port ${port} 이 열리지 않음`);
}

/* ───────────────────── 1. 우리동네 직업계고 (운영 공개 화면) ───────────────────── */
// udj:school 처럼 일부 장면만 다시 찍을 수 있다
const PART = (process.argv[2] || "").split(":")[1];
const want = (k) => !PART || PART.split(",").includes(k);
async function captureUdj() {
  const p = await newPage("https://udjschool.ggm.kr", async (ctx) => {
    // 방문·조회수 집계는 보내지 않는다
    await ctx.route(/\/api\/visit$/, (r) => r.request().method() === "POST"
      ? r.fulfill({ status: 503, contentType: "application/json", body: "{}" }) : r.continue());
    await ctx.route(/\/api\/schools\/\d+\/view$/, (r) => r.request().method() === "POST"
      ? r.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' }) : r.continue());
  });
  if (want("home")) await step("udj home", async () => {
    await go(p, "/", 1500);
    await shot(p, "udj_home");
  });
  if (want("search")) await step("udj search", async () => {
    await go(p, "/search", 800);
    await rect(p, "udj.form", "form.searchbar");
    await rect(p, "udj.region", "#f-region");
    await rect(p, "udj.dept", "#f-dept");
    await rect(p, "udj.submit", ".filter-actions button[type=submit]");
    await p.selectOption("#f-region", "경기");
    await p.waitForTimeout(400);
    await p.selectOption("#f-dept", { label: "IT·소프트웨어" });
    await p.waitForTimeout(300);
    await shot(p, "udj_search_select");
    await p.click(".filter-actions button[type=submit]");
    await settle(p, 1000);
    await p.evaluate(() => window.scrollTo(0, 0));
    await shot(p, "udj_search_result", { full: true });
    await rect(p, "udj.result_label", p.locator("text=/검색 결과 [0-9,]+개/"));
    await rect(p, "udj.first_card", ".card-wrap");
    META.rects["udj.result_text"] = await p.locator("text=/검색 결과 [0-9,]+개/").first().innerText();
    save();
  });
  if (want("school")) await step("udj school", async () => {
    // 검색 결과 첫 학교(근명고)는 취업/진학 정보가 임의 입력값이라, 앞선 소개영상과 같은 학교(25번)를 쓴다.
    await go(p, "/schools/25", 1500);
    await shot(p, "udj_school", { full: true });
    for (const [k, txt] of [["depts", "개설 학과"], ["inquiry", "학교에 문의하기"], ["contact", "위치 및 연락처"]]) {
      const loc = p.locator(`text="${txt}"`).first();
      if (await loc.count()) {
        META.rects[`udj.${k}`] = await loc.evaluate((el) => {
          let n = el;
          for (let i = 0; i < 6 && n.parentElement; i++) {
            n = n.parentElement;
            const b = n.getBoundingClientRect();
            if (b.width > 300 && b.height > 80) break;
          }
          const b = n.getBoundingClientRect();
          return { x: Math.round(b.left + scrollX), y: Math.round(b.top + scrollY), w: Math.round(b.width), h: Math.round(b.height) };
        });
      }
    }
    save();
  });
  if (want("quiz")) await step("udj quiz", async () => {
    await go(p, "/quiz", 800);
    await p.click("button:has-text('테스트 시작하기')");
    await p.waitForTimeout(800);
    const IT = /컴퓨터|프로그램|코딩|앱|소프트웨어|데이터|디지털|게임|인터넷|기기|전자|로봇|웹|AI|인공지능/;
    const NEG = /지루|끌리지 않|싫|않는다|어렵|부담/;
    const labels = ["전혀 그렇지 않다", "그렇지 않은 편이다", "보통이다", "그런 편이다", "매우 그렇다"];
    for (let qi = 0; qi < 80; qi++) {
      const label = await p.locator("span.label", { hasText: /\d+ \/ \d+/ }).first().innerText().catch(() => "");
      const m = label.match(/(\d+) \/ (\d+)/);
      if (!m) break;
      const [cur, total] = [Number(m[1]), Number(m[2])];
      const q = await p.locator("h2").first().innerText();
      const v = IT.test(q) ? (NEG.test(q) ? 1 : 5) : (NEG.test(q) ? 3 : [2, 3, 2, 4, 3][cur % 5]);
      if (cur === 5) { await settle(p, 300); await shot(p, "udj_quiz_question"); }
      await p.locator("main button", { hasText: labels[v - 1] }).first().click();
      await p.waitForTimeout(cur === total ? 2500 : 350);
      if (cur === total) break;
    }
    await p.waitForFunction(() => /추천/.test(document.querySelector("main")?.innerText || ""), null, { timeout: 30000 }).catch(() => {});
    await settle(p, 2500);
    await shot(p, "udj_quiz_result", { full: true });
  });
  await p.context().close();
}

/* ───────────────────── 2. 준비해 (개발 서버 · 가상 데이터) ───────────────────── */
async function captureReadyhae() {
  const RDY = path.join(HS, "readyhae-backend/dev/data/dev_accounts.json");
  const acc = JSON.parse(fs.readFileSync(RDY, "utf8"));
  if (!(await portOpen(8400))) throw new Error("준비해 개발 서버(8400)가 꺼져 있습니다 — readyhae-udj·readyhae-api 를 먼저 띄우세요");
  const PORT = 5187;
  const vite = spawn("npx", ["vite", "--port", String(PORT), "--strictPort", "--host", "127.0.0.1"],
    { cwd: path.join(HS, "frontend-readyhae"), shell: true, stdio: "ignore" });
  try {
    await waitPort(PORT);
    const B = `http://127.0.0.1:${PORT}`;
    const p = await newPage(B);
    await step("rdy login", async () => {
      await go(p, "/login", 900);
      await shot(p, "rdy_login", { url: "readyhae.ggm.kr/login" });
    });
    const st = await p.evaluate(async (a) => {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(a) });
      const b = await r.json();
      localStorage.setItem("readyhae_token", b.access_token);
      return r.status;
    }, acc.student);
    if (st !== 200) throw new Error("준비해 로그인 실패 " + st);
    await step("rdy home", async () => {
      await go(p, "/home", 1000);
      await shot(p, "rdy_home", { full: true });
      await rect(p, "rdy.banner", p.getByText("합격을 축하해요").first().locator("xpath=ancestor::*[self::section or self::div][1]/.."));
      await rect(p, "rdy.progress", p.getByText("진행 상황").first().locator("xpath=ancestor::section[1]"));
      await rect(p, "rdy.study_box", p.getByText("미리 공부하기").first().locator("xpath=ancestor::section[1]"));
      await rect(p, "rdy.goal", p.getByText("내 3년 목표").first().locator("xpath=.."));
      await rect(p, "rdy.side_diary", p.getByText("기록해 바로가기").first().locator("xpath=ancestor::*[contains(@class,'') ][2]"));
    });
    await step("rdy lessons", async () => {
      await go(p, "/lessons", 1500);
      // 개발 서버의 차시 영상은 시험용 아무 영상이다 — 학교가 올린 강의 영상 자리로 바꿔 찍는다.
      await p.evaluate(() => {
        for (const f of document.querySelectorAll("iframe")) {
          const box = document.createElement("div");
          const b = f.getBoundingClientRect();
          box.style.cssText = `width:${b.width}px;height:${b.height}px;border-radius:12px;background:linear-gradient(135deg,#1C2B4F,#2c3f6e);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;color:#fff;font-weight:700;font-size:22px`;
          box.innerHTML = `<div style="width:84px;height:84px;border-radius:50%;background:#F4B400;display:grid;place-items:center"><div style="width:0;height:0;border-left:28px solid #1C2B4F;border-top:17px solid transparent;border-bottom:17px solid transparent;margin-left:8px"></div></div><div>1차시 강의 영상</div>`;
          f.replaceWith(box);
        }
      });
      await settle(p, 300);
      await shot(p, "rdy_lessons");
    });
    await step("rdy study", async () => {
      await go(p, "/study", 1000);
      await shot(p, "rdy_study");
      await rect(p, "rdy.study_tabs", p.getByText("전공용어").first().locator("xpath=.."));
      const tab = p.getByText(/^전공용어/).first();
      if (await tab.count()) { await tab.click(); await settle(p, 600); await shot(p, "rdy_study_terms"); }
      const cert = p.getByText(/^자격증/).first();
      if (await cert.count()) { await cert.click(); await settle(p, 600); await shot(p, "rdy_study_cert", { full: true }); }
    });
    await step("rdy plan", async () => {
      await go(p, "/plan", 1000);
      await shot(p, "rdy_plan", { full: true });
      await rect(p, "rdy.plan_goal", p.getByText("3년 목표").first().locator("xpath=ancestor::section[1]"));
      await rect(p, "rdy.plan_years", p.getByText("학년별 목표").first().locator("xpath=ancestor::section[1]"));
    });
    await step("rdy qna", async () => {
      await go(p, "/qna", 800);
      await rect(p, "rdy.qna_title", p.getByPlaceholder("예: 통학버스가 있나요?"));
      await rect(p, "rdy.qna_body", p.locator("textarea").first());
      await rect(p, "rdy.qna_submit", p.getByRole("button", { name: "질문 올리기" }));
      await p.getByPlaceholder("예: 통학버스가 있나요?").fill("입학 전에 노트북을 준비해야 하나요?");
      await p.locator("textarea").first().fill("컴퓨터소프트웨어과 수업에서 개인 노트북을 쓰는지 궁금해요.");
      await settle(p, 300);
      await shot(p, "rdy_qna_typed");   // 올리지는 않는다
    });
    await p.context().close();
  } finally {
    try { execFileSync("taskkill", ["/pid", String(vite.pid), "/T", "/F"], { stdio: "ignore" }); } catch {}
  }
}

/* ───────────────────── 3. 기록해 (영상용 시연 환경 · 가상 데이터) ───────────────────── */
async function captureRecordhae() {
  const DEMO = path.resolve(here, "../../recordhae/demo");
  const env = { ...process.env, PYTHONIOENCODING: "utf-8" };
  for (const port of [8801, 8101, 5191]) if (await portOpen(port)) throw new Error(`포트 ${port} 를 이미 쓰고 있습니다 — rh-demo 서버를 끄고 다시 실행하세요`);
  execFileSync(PY, [path.join(DEMO, "seed_udj.py")], { stdio: "inherit", env });
  execFileSync(PY, [path.join(DEMO, "seed_diary.py")], { stdio: "inherit", env });
  // 준비해에서 본 학생과 같은 사람으로 보이게 맞춘다(시연 DB 만 바꾼다)
  execFileSync(PY, ["-c", `
import re, sqlite3
pairs = [("가상공업고등학교", "가상정보산업고등학교"), ("가상공업고", "가상정보산업고"), ("김가상", "김준비")]
dept = re.compile(r"(?<!컴퓨터)소프트웨어과")
for db in (r"${path.join(DEMO, "data/udj.db")}", r"${path.join(DEMO, "data/diary.db")}"):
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
print("renamed")
`], { stdio: "inherit", env });

  const kids = [
    spawn(PY, [path.join(DEMO, "run_udj.py")], { cwd: DEMO, stdio: "ignore", env }),
    spawn(PY, [path.join(DEMO, "run_diary.py")], { cwd: DEMO, stdio: "ignore", env }),
    spawn("npx", ["vite", "--config", "../video/recordhae/demo/vite.demo.config.mjs"],
      { cwd: path.join(HS, "frontend-journal"), shell: true, stdio: "ignore" }),
  ];
  try {
    await waitPort(8801); await waitPort(8101); await waitPort(5191);
    await new Promise((r) => setTimeout(r, 1500));
    const ACC = JSON.parse(fs.readFileSync(path.join(DEMO, "data/accounts.json"), "utf8"));
    const s = await newPage("http://127.0.0.1:5191", async (ctx) => {
      await ctx.route("https://udjschool.ggm.kr/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: "{}" }));
    });
    await go(s, "/login", 200);
    const r = await s.evaluate(async ({ email, password }) => {
      const res = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
      const b = await res.json();
      localStorage.clear();
      localStorage.setItem("udj_journal_token", b.access_token);
      localStorage.setItem("udj_cl_tour_seen", "1");
      return res.status;
    }, { email: ACC.accounts.student.email, password: ACC.password });
    if (r !== 200) throw new Error("기록해 로그인 실패 " + r);
    const D = "diary.ggm.kr";

    await step("rh home", async () => {
      await go(s, "/", 1000);
      await shot(s, "rh_home", { full: true, url: `${D}/` });
    });
    await step("rh journals", async () => {
      await go(s, "/journals", 900);
      await shot(s, "rh_journals", { full: true, url: `${D}/journals` });
      await rect(s, "rh.journal_first", s.locator("main a[href^='/journals/']").first());
    });
    await step("rh journal detail", async () => {
      await go(s, "/journals", 600);
      await s.getByText("인간관계의 중요성").first().click();
      await settle(s, 900);
      await shot(s, "rh_journal_detail", { full: true, url: `${D}${new URL(s.url()).pathname}` });
      const fb = s.getByText("갈등 상황에서 먼저 정리하자고").first();
      if (await fb.count()) await rect(s, "rh.feedback", fb.locator("xpath=ancestor::*[contains(@class,'panel') or contains(@class,'feedback')][1]"));
    });
    await step("rh cover letter", async () => {
      await go(s, "/cover-letters/1", 1200);
      await shot(s, "rh_cl_edit", { full: true, url: `${D}/cover-letters/1` });
      const item = s.locator('[data-item="conflict"]');
      await item.getByRole("button", { name: "이 항목 재료 보기" }).click();
      await settle(s, 1200);
      await item.evaluate((el) => el.scrollIntoView({ block: "start" }));
      await s.evaluate(() => window.scrollBy(0, -110));
      await s.waitForTimeout(300);
      await shot(s, "rh_cl_materials", { keepScroll: true, url: `${D}/cover-letters/1` });
      META.rects["rh.cl_item"] = await item.evaluate((el) => { const b = el.getBoundingClientRect(); return { x: Math.round(b.left), y: Math.round(b.top), w: Math.round(b.width), h: Math.round(b.height) }; });
      META.rects["rh.cl_aside"] = await s.locator("aside").first().evaluate((el) => { const b = el.getBoundingClientRect(); return { x: Math.round(b.left), y: Math.round(b.top), w: Math.round(b.width), h: Math.round(Math.min(b.height, 900 - b.top)) }; });
      save();
      await s.locator("aside").getByRole("button", { name: "AI로 경험 분석" }).first().click();
      await s.waitForSelector("text=사용하기", { timeout: 20000 }).catch(() => {});
      await settle(s, 900);
      await shot(s, "rh_cl_analysis", { keepScroll: true, url: `${D}/cover-letters/1` });
      const pick = s.locator("aside").getByText("사용하기").first();
      if (await pick.count()) await pick.click();
      await settle(s, 500);
      await s.getByRole("button", { name: "고른 기록으로 자기소개서 작성하기" }).click();
      const done = s.getByText("AI가 쓴 초안입니다. 내 말로 고쳐서 쓰세요.").first();
      await done.waitFor({ timeout: 90000 });
      await settle(s, 600);
      const ebox = done.locator("xpath=..");
      await ebox.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await s.waitForTimeout(400);
      await shot(s, "rh_cl_essay", { keepScroll: true, url: `${D}/cover-letters/1` });
      META.rects["rh.cl_essay"] = await ebox.evaluate((el) => { const b = el.getBoundingClientRect(); return { x: Math.round(b.left), y: Math.round(b.top), w: Math.round(b.width), h: Math.round(b.height) }; });
      save();
      await ebox.getByRole("button", { name: "본문에 넣기" }).click();
      await s.waitForTimeout(4500);
    });
    await step("rh interview", async () => {
      await s.getByRole("button", { name: /면접 질문 30개/ }).first().click();
      await s.waitForURL(/\/interview/, { timeout: 15000 });
      await settle(s, 900);
      await shot(s, "rh_iq_empty", { url: `${D}/cover-letters/1/interview` });
      await rect(s, "rh.iq_make", s.getByRole("button", { name: "면접 질문 30개 만들기" }));
      await s.getByRole("button", { name: "면접 질문 30개 만들기" }).click();
      await s.getByText("면접 질문 30개를 만들었습니다").first().waitFor({ timeout: 90000 });
      await settle(s, 800);
      await shot(s, "rh_iq_done", { full: true, url: `${D}/cover-letters/1/interview` });
      await rect(s, "rh.iq_filter", ".iq-filter");
      await rect(s, "rh.iq_toolbar", ".iq-toolbar");
    });
    await s.context().close();
  } finally {
    for (const k of kids) { try { execFileSync("taskkill", ["/pid", String(k.pid), "/T", "/F"], { stdio: "ignore" }); } catch {} }
  }
}

try {
  if (ONLY === "all" || ONLY.startsWith("udj")) await captureUdj();
  if (ONLY === "all" || ONLY.startsWith("readyhae")) await captureReadyhae();
  if (ONLY === "all" || ONLY === "recordhae") await captureRecordhae();
} finally {
  await browser.close();
  save();
}
console.log("done");
