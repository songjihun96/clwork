// 기록해 '개인 계정으로 쓰기' 영상 캡처 — 학교 없이 혼자 쓰는 학생(오가상)으로 실제로 조작하며 찍는다.
// 학교·교사용 영상(capture_recordhae.mjs)과 같은 테스트 환경·같은 meta.json 을 쓴다(solo_ 화면만 더한다).
//
//   1) rh-demo-udj(8801) · rh-demo-diary(8101) · rh-demo-frontend(5191) 를 띄운다 (.claude/launch.json)
//   2) node capture/capture_rh_solo.mjs
//
// - 시작할 때 테스트 DB 두 개를 새로 만든다(seed_udj.py, seed_diary.py). 모든 학교·사람·글은 가상이다.
// - 비밀번호는 data/accounts.json 에서만 읽는다. 화면에는 나오지 않는다.
// - 운영 사이트(diary.ggm.kr)는 로그인 전 공개 화면만 연다.
import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const DEMO = path.resolve(here, "../../recordhae/demo");
const OUT = path.resolve(here, "../../recordhae/assets/shots");
const PUB = path.resolve(here, "../public/shots");
const META_FILE = path.resolve(here, "../remotion/recordhae/meta.json");
const B = "http://127.0.0.1:5191";
const PY = path.resolve(here, "../../school-demo/.venv/Scripts/python.exe");
const ONLY = process.argv[2] || "all";
fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(path.dirname(META_FILE), { recursive: true });

const META = fs.existsSync(META_FILE) ? JSON.parse(fs.readFileSync(META_FILE, "utf8")) : { shots: {}, rects: {} };
const save = () => fs.writeFileSync(META_FILE, JSON.stringify(META, null, 1));

const browser = await chromium.launch({ channel: "msedge" });
const CLEAN = `*,*::before,*::after{transition:none!important;animation-duration:0s!important;animation-delay:0s!important;caret-color:transparent!important}`;

async function newPage() {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "ko-KR",
    timezoneId: "Asia/Seoul" });
  // 회원가입 화면은 휴대폰 인증 설정을 운영 우리동네 직업계고에서 읽어 온다. 운영 서버로는 아무 요청도
  // 나가지 않게 막고 테스트용 답을 준다(인증번호 문자는 보내지 않는다).
  await ctx.route("https://udjschool.ggm.kr/**", (r) => r.fulfill({ status: 200, contentType: "application/json",
    body: JSON.stringify({ channel: "sms", enabled: true }) }));
  const p = await ctx.newPage();
  p.on("pageerror", (e) => console.log("pageerror:", e.message));
  p.on("dialog", (d) => d.accept());   // confirm() 은 모두 '확인'
  return p;
}
async function settle(p, ms = 600) {
  await p.waitForLoadState("networkidle").catch(() => {});
  await p.addStyleTag({ content: CLEAN }).catch(() => {});
  await p.evaluate(async () => { await document.fonts.ready; });
  await p.waitForFunction(() => !/불러오는 중/.test(document.querySelector("main")?.innerText || ""), null, { timeout: 15000 }).catch(() => {});
  await p.waitForTimeout(ms);
}
async function go(p, url, ms) { await p.goto((url.startsWith("http") ? "" : B) + url, { waitUntil: "domcontentloaded" }); await settle(p, ms); }
async function shot(p, name, { full = false, keepScroll = false, prefix = "rh_" } = {}) {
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
  fs.copyFileSync(file, path.join(PUB, `${prefix}${name}.png`));
  const u = new URL(p.url());
  META.shots[name] = { h, url: u.pathname + (u.search || ""), scrollY: keepScroll ? await p.evaluate(() => Math.round(scrollY)) : 0 };
  save();
  console.log("shot", name, h);
}
/** 요소 위치(문서 좌표, CSS px). 화면 일부만 찍은 shot(keepScroll)에서는 scrollY 를 빼서 쓴다. */
async function rect(p, key, loc) {
  const l = typeof loc === "string" ? p.locator(loc).first() : loc.first();
  if (!(await l.count())) { console.log("  (no rect)", key); return; }
  META.rects[key] = await l.evaluate((el) => {
    const b = el.getBoundingClientRect();
    return { x: Math.round(b.left + scrollX), y: Math.round(b.top + scrollY), w: Math.round(b.width), h: Math.round(b.height) };
  });
  save();
}
/** 금액처럼 영상에서 가릴 글자들의 위치. key.0, key.1 … 로 남긴다. */
async function rectsOf(p, key, re) {
  const found = await p.evaluate((src) => {
    const re = new RegExp(src);
    const out = [];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      const n = walk.currentNode;
      const m = re.exec(n.textContent);
      if (!m) continue;
      const r = document.createRange();
      r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
      const b = r.getBoundingClientRect();
      if (b.width > 0) out.push({ x: Math.round(b.left + scrollX), y: Math.round(b.top + scrollY), w: Math.round(b.width), h: Math.round(b.height) });
    }
    // 숫자와 '원'이 따로 그려지는 경우({amount}원) — 글자 전체가 금액인 가장 안쪽 요소를 찾는다.
    for (const el of document.querySelectorAll("body *")) {
      const t = (el.textContent || "").replace(/\s+/g, " ").trim();
      if (!/^(합계[^0-9]*)?[0-9][0-9,]*\s*원(부터)?$/.test(t)) continue;
      if ([...el.children].some((c) => /[0-9]/.test(c.textContent || "") && /원/.test(c.textContent || ""))) continue;
      const b = el.getBoundingClientRect();
      if (b.width > 0 && !out.some((o) => Math.abs(o.x - (b.left + scrollX)) < 3 && Math.abs(o.y - (b.top + scrollY)) < 3))
        out.push({ x: Math.round(b.left + scrollX), y: Math.round(b.top + scrollY), w: Math.round(b.width), h: Math.round(b.height) });
    }
    return out;
  }, re.source);
  for (const k of Object.keys(META.rects)) if (k.startsWith(key + ".")) delete META.rects[k];
  found.forEach((r, i) => { META.rects[`${key}.${i}`] = r; });
  save();
  console.log("  mask", key, found.length);
}
const PRICE = /[0-9][0-9,]*원(부터)?|1명당 [0-9,]+원/;
const btn = (p, name) => p.getByRole("button", { name, exact: true }).first();
const ACC = () => JSON.parse(fs.readFileSync(path.join(DEMO, "data/accounts.json"), "utf8"));

async function loginAs(p, key) {
  const a = ACC();
  await go(p, "/login", 200);
  const r = await p.evaluate(async ({ email, password }) => {
    const res = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }) });
    const b = await res.json();
    localStorage.clear();
    localStorage.setItem("udj_journal_token", b.access_token);
    localStorage.setItem("udj_cl_tour_seen", "1");
    return res.status;
  }, { email: a.accounts[key].email, password: a.password });
  if (r !== 200) throw new Error("login failed " + key);
}
async function step(name, fn) {
  try { await fn(); } catch (e) { console.log(`!! ${name} 실패: ${e.message.split("\n")[0]}`); }
}


// 0. 테스트 DB 초기화
execFileSync(PY, [path.join(DEMO, "seed_udj.py")], { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
execFileSync(PY, [path.join(DEMO, "seed_diary.py")], { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
await new Promise((r) => setTimeout(r, 1500));
const sqlite = (q) => execFileSync(PY, ["-c",
  `import sqlite3;c=sqlite3.connect(r"${path.join(DEMO, "data/diary.db")}");c.executescript("""${q}""");c.commit()`]);

// ── 로그인 전: 회원가입 ───────────────────────────────────
const g = await newPage();
await step("signup", async () => {
  await go(g, "/signup", 900);
  await shot(g, "solo_signup", { full: true });
  const em = g.locator("main input[type=email]").first();
  if (await em.count()) await em.fill("new.student@example.com");
  const nm = g.getByLabel("이름").first();
  if (await nm.count()) await nm.fill("오가상").catch(() => {});
  await settle(g, 300);
  await shot(g, "solo_signup_filled", { full: true });
  await rect(g, "solo.form", g.locator("main form").first());
  await rect(g, "solo.phone", g.getByText("휴대폰번호").first().locator("xpath=ancestor::*[contains(@class,'field')][1]"));
});
await g.context().close();

// ── 혼자 쓰는 학생(오가상) ────────────────────────────────
const s = await newPage();
await loginAs(s, "s_oh");
await step("solo home", async () => {
  await go(s, "/", 900);
  await shot(s, "solo_home", { full: true });
});
await step("solo grade", async () => {
  await go(s, "/account", 800);
  await shot(s, "solo_account", { full: true });
  await go(s, "/subscribe", 900);
  await rect(s, "solo.grade", s.getByText("내 학년").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
  await shot(s, "solo_grade", { full: true });
  await rectsOf(s, "mask.solo_grade", PRICE);
});
await step("solo journal submit/share", async () => {
  await go(s, "/journals", 700);
  await shot(s, "solo_journals", { full: true });
  await s.getByText("웹 화면 만들기").first().click();
  await settle(s, 800);
  await btn(s, "선생님께 제출").click();
  await settle(s, 800);
  await shot(s, "solo_submit_error", { full: true });
  await rect(s, "solo.submit_err", ".notice-error");
  await rect(s, "solo.buttons", btn(s, "선생님께 제출").locator("xpath=.."));
  await btn(s, "링크로 공유").click();
  await settle(s, 900);
  await shot(s, "solo_shared", { full: true });
  await rect(s, "solo.share_box", ".share-box");
});
await step("solo buy", async () => {
  await go(s, "/subscribe", 900);
  await shot(s, "solo_sub_top", { full: true });
  await rectsOf(s, "mask.solo_sub_top", PRICE);
  const form = s.locator("form.panel").filter({ hasText: "개인으로 구매할게요" });
  await rect(s, "solo.sub_form", form);
  await rect(s, "solo.sub_plans", ".sub-plans");
  await form.locator("label.sub-plan").filter({ hasText: "6개월" }).first().click();
  const bank = form.getByText("계좌 입금 (입금 확인 후 열림)");
  if (await bank.count()) await bank.click();
  await form.getByPlaceholder("통장에 찍힐 이름 (부모님 이름 등)").fill("오보호").catch(() => {});
  await form.getByPlaceholder("010-0000-0000 또는 이메일").fill("guardian.demo@example.com");
  await form.locator(".sub-consent input").check();
  await settle(s, 300);
  await shot(s, "solo_sub_filled", { full: true });
  await rectsOf(s, "mask.solo_sub_filled", PRICE);
  await rect(s, "solo.sub_method", form.getByText("결제 방법").first().locator("xpath=.."));
  await rect(s, "solo.sub_guardian", form.locator(".sub-consent"));
  await rect(s, "solo.sub_button", form.locator("button.btn-primary"));
  await form.locator("button.btn-primary").click();
  await settle(s, 1200);
  await shot(s, "solo_sub_bank", { full: true });
  await rectsOf(s, "mask.solo_sub_bank", PRICE);
  await rect(s, "solo.sub_orders", s.getByText("개인 구매 내역").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
  await rect(s, "solo.code_box", s.getByText("학교에서 받은 코드가 있어요").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
  // 화면 아래 문의(이메일·전화) 줄 — 글자 줄만 잡는다(바닥글 전체가 아니라).
  META.rects["solo.footer_contact"] = await s.evaluate(() => {
    const w = document.querySelector("footer.footer .wrap");
    const t = [...w.childNodes].find((n) => n.nodeType === 3 && n.textContent.includes("문의"));
    const r = document.createRange(); r.setStart(t, t.textContent.indexOf("문의")); r.setEndAfter([...w.querySelectorAll("a")].find((a) => a.textContent.includes("환불")));
    const b = r.getBoundingClientRect();
    return { x: Math.round(b.left + scrollX), y: Math.round(b.top + scrollY), w: Math.round(b.width), h: Math.round(b.height) };
  });
  save();
});
await step("solo pass active", async () => {
  // 운영진이 입금을 확인해 승인한 것과 같은 상태를 테스트 DB 에 만든다(관리자 화면의 승인과 같은 결과).
  const uid = ACC().accounts.s_oh.id;
  sqlite(`update subscription_orders set status='approved', paid_at=datetime('now'), handled_at=datetime('now')
          where user_id=(select id from users where udj_user_id=${uid}) and status='pending';
          insert into subscriptions(user_id, started_at, expires_at, updated_at)
          select id, datetime('now'), datetime('now','+180 days'), datetime('now') from users where udj_user_id=${uid};`);
  await go(s, "/subscribe", 900);
  await shot(s, "solo_sub_active", { full: true });
  await rectsOf(s, "mask.solo_sub_active", PRICE);
  await rect(s, "solo.sub_status", s.locator(".panel").first());
  await rect(s, "solo.sub_orders2", s.getByText("개인 구매 내역").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
});
await step("solo cover letter", async () => {
  await go(s, "/cover-letters/new", 1200);
  await shot(s, "solo_cl_new", { full: true });
  const item = s.locator('[data-item="teamwork"]');
  await item.getByRole("button", { name: "이 항목 재료 보기" }).click();
  await settle(s, 1200);
  await item.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await s.evaluate(() => window.scrollBy(0, -110));
  await s.waitForTimeout(300);
  await shot(s, "solo_cl_materials", { keepScroll: true });
  await rect(s, "solo.cl_item", item);
  await rect(s, "solo.cl_mat", s.locator("aside").first());
  await rect(s, "solo.cl_insert", s.locator("aside").getByRole("button", { name: "본문에 넣기" }).first());
  await s.locator("aside").getByRole("button", { name: "본문에 넣기" }).first().click();
  await s.waitForTimeout(250);
  await shot(s, "solo_cl_inserted", { keepScroll: true });
  await rect(s, "solo.cl_toast", ".cl-toast");
  await s.waitForTimeout(4200);
  await rect(s, "solo.cl_ai", s.locator("aside").getByRole("button", { name: "AI로 경험 분석" }).first());
  await s.locator("aside").getByRole("button", { name: "AI로 경험 분석" }).first().click();
  await s.waitForSelector("text=사용하기", { timeout: 20000 }).catch(() => {});
  await settle(s, 900);
  await shot(s, "solo_cl_analysis", { keepScroll: true });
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
  await shot(s, "solo_cl_essay", { keepScroll: true });
  await rect(s, "solo.cl_essay", ebox);
});
await s.context().close();

await browser.close();
save();
console.log("done");
