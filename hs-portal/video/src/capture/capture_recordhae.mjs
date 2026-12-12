// 기록해 학교·교사용 영상 캡처 — 로컬 테스트 환경(video/recordhae/demo)에서 실제로 조작하며 찍는다.
//
//   1) rh-demo-udj(8801) · rh-demo-diary(8101) · rh-demo-frontend(5191) 를 띄운다 (.claude/launch.json)
//   2) node capture/capture_recordhae.mjs            (전부)
//      node capture/capture_recordhae.mjs prod       (운영 사이트 공개 화면만)
//      node capture/capture_recordhae.mjs personal   (개인 이용권 구매 화면만)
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

// ── 운영 사이트 공개 화면(로그인 전 랜딩) ───────────────────
if (ONLY === "all" || ONLY === "prod") {
  const p = await newPage();
  await step("prod landing", async () => {
    await p.goto("https://diary.ggm.kr/", { waitUntil: "domcontentloaded" });
    await settle(p, 1500);
    await shot(p, "prod_landing", { full: true, prefix: "rhp_" });
    await shot(p, "prod_landing_top", { prefix: "rhp_" });
  });
  await p.context().close();
}

// 개인 이용권 구매 화면(이용권 화면) — `node capture/capture_recordhae.mjs personal` 로 이것만 다시 찍을 수 있다.
async function personalPurchase() {
  // ── 개인 이용권 구매(학교와 상관없이 혼자 쓰는 학생: 오가상) — 결제는 실행하지 않는다 ──
  const k = await newPage();
  await step("personal purchase", async () => {
    await loginAs(k, "s_oh");
    await go(k, "/subscribe", 900);
    await shot(k, "sub_top", { full: true });
    await rectsOf(k, "mask.sub_top", PRICE);
    const form = k.locator("form.panel").filter({ hasText: "개인으로 구매할게요" });
    await rect(k, "sub.form", form);
    await rect(k, "sub.plans", ".sub-plans");
    await rect(k, "sub.status", k.locator(".panel").first());
    await form.locator("label.sub-plan").filter({ hasText: "6개월" }).first().click();
    const bank = form.getByText("계좌 입금 (입금 확인 후 열림)");
    if (await bank.count()) await bank.click();
    await form.getByPlaceholder("통장에 찍힐 이름 (부모님 이름 등)").fill("강보호").catch(() => {});
    await form.getByPlaceholder("010-0000-0000 또는 이메일").fill("guardian.demo@example.com");
    await form.locator(".sub-consent input").check();
    await settle(k, 300);
    await shot(k, "sub_filled", { full: true });
    await rectsOf(k, "mask.sub_filled", PRICE);
    await rect(k, "sub.method", form.getByText("결제 방법").first().locator("xpath=.."));
    await rect(k, "sub.guardian", form.locator(".sub-consent"));
    await rect(k, "sub.button", form.locator("button.btn-primary"));
    await form.locator("button.btn-primary").click();
    await settle(k, 1200);
    await shot(k, "sub_bank", { full: true });
    await rectsOf(k, "mask.sub_bank", PRICE);
    await rect(k, "sub.form_after", k.locator("form.panel").filter({ hasText: "개인으로 구매할게요" }));
    await rect(k, "sub.orders", k.getByText("개인 구매 내역").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
  });
  await k.context().close();
}

if (ONLY === "personal") {
  execFileSync(PY, [path.join(DEMO, "seed_udj.py")], { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
  execFileSync(PY, [path.join(DEMO, "seed_diary.py")], { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
  await new Promise((r) => setTimeout(r, 1500));
  await personalPurchase();
}

if (ONLY === "all") {
  // 0. 테스트 DB 초기화
  execFileSync(PY, [path.join(DEMO, "seed_udj.py")], { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
  execFileSync(PY, [path.join(DEMO, "seed_diary.py")], { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
  await new Promise((r) => setTimeout(r, 1500));

  // ── 학생 (김가상) ─────────────────────────────────────────
  const s = await newPage();
  await step("login screen", async () => {
    await go(s, "/login", 400);
    await shot(s, "login");
    await rect(s, "login.email", "input[type=email]");
    await rect(s, "login.pw", "input[type=password]");
  });
  await loginAs(s, "student");
  await step("student home", async () => {
    await go(s, "/", 900);
    await shot(s, "home", { full: true });
    await rect(s, "home.hero", "main .wrap >> nth=0");
    await rect(s, "home.write", s.getByText("수업일지 쓰기").first());
    await rect(s, "home.feedback", s.getByText(/선생님 한마디/).first());
    await rect(s, "home.materials", s.getByText("문항을 고르면, 쓸 재료가 먼저 와 있습니다").first());
  });
  await step("journals list", async () => {
    await go(s, "/journals", 700);
    await shot(s, "journals", { full: true });
    await rect(s, "journals.kinds", s.locator("main button", { hasText: "전체보기" }).first());
    await rect(s, "journals.feedback", s.getByText("선생님 한마디 도착").first());
    await rect(s, "journals.sent", s.getByText("선생님께 제출함").first());
  });
  await step("lesson new", async () => {
    await go(s, "/journals/new?kind=lesson", 700);
    await shot(s, "lesson_empty", { full: true });
    const sel = s.locator("main select").first();
    const opts = await sel.locator("option").allTextContents();
    const want = opts.find((o) => o.includes("프로그래밍") && !o.includes("웹"));
    if (want) await sel.selectOption({ label: want });
    await s.getByLabel("선생님 성함").fill("김담임").catch(() => {});
    await s.getByLabel("제목").fill("리스트 정렬 방법 비교하기");
    const tas = s.locator("main textarea");
    const vals = [
      "선택 정렬과 파이썬 sort()로 같은 점수 목록을 정렬해 보고 걸린 시간을 비교했다.",
      "직접 짠 정렬이 느린 이유를 알고 나니 내장 함수를 쓰는 이유가 이해됐다.",
      "", "", "",
      "내림차순으로 바꾸려니 결과가 뒤죽박죽이 됐다.",
      "비교 부호를 반대로 바꾸고, 작은 목록으로 한 단계씩 따라가며 확인했다.",
      "작은 예제로 먼저 확인하면 실수를 빨리 찾을 수 있다.",
    ];
    const n = await tas.count();
    for (let i = 0; i < Math.min(n, vals.length); i++) if (vals[i]) await tas.nth(i).fill(vals[i]);
    await settle(s, 300);
    await rect(s, "lesson.subject", sel);
    await rect(s, "lesson.title", s.getByLabel("제목"));
    await rect(s, "lesson.f1", tas.nth(0));
    await rect(s, "lesson.f2", tas.nth(1));
    await rect(s, "lesson.solved", tas.nth(5));
    const cats = s.locator("label.resume-cat");
    for (const name of ["문제 해결", "새로운 지식", "직무"]) {
      const c = cats.filter({ hasText: name }).first();
      if (await c.count()) await c.click();
    }
    await settle(s, 300);
    await rect(s, "lesson.resume", s.locator("label.resume-cat").first().locator("xpath=.."));
    await rect(s, "lesson.save", btn(s, "저장"));
    await shot(s, "lesson_filled", { full: true });
    await btn(s, "저장").click();
    await settle(s, 900);
    await shot(s, "lesson_saved");
  });
  await step("diary new", async () => {
    await go(s, "/journals/new", 700);
    await s.getByLabel("제목").fill("체육대회 반 대표 계주 준비");
    const tas = s.locator("main textarea");
    const vals = [
      "체육대회 계주 순서를 정하는 반 회의를 내가 진행했다.",
      "처음엔 서로 마지막 주자를 하겠다고 해서 정해지지 않았다.",
      "기록을 재서 순서를 정하자고 제안하니 모두 결과를 받아들였다.",
      "다음 반 활동에서도 기준을 먼저 정하고 이야기를 시작하겠다.",
    ];
    const n = await tas.count();
    for (let i = 0; i < Math.min(n, vals.length); i++) await tas.nth(i).fill(vals[i]);
    for (const name of ["팀 활동", "갈등"]) {
      const c = s.locator("label.resume-cat").filter({ hasText: name }).first();
      if (await c.count()) await c.click();
    }
    await settle(s, 300);
    await rect(s, "diary.title", s.getByLabel("제목"));
    await rect(s, "diary.f1", tas.nth(0));
    await rect(s, "diary.resume", s.locator("label.resume-cat").first().locator("xpath=.."));
    await shot(s, "diary_filled", { full: true });
    await btn(s, "저장").click();
    await settle(s, 900);
  });
  await step("journal submit", async () => {
    await go(s, "/journals", 600);
    await s.getByText("함수로 계산기 나누기").first().click();
    await settle(s, 800);
    await shot(s, "journal_detail", { full: true });
    await rect(s, "detail.submit", btn(s, "선생님께 제출"));
    await rect(s, "detail.share", btn(s, "링크로 공유"));
    await rect(s, "detail.spell", btn(s, "맞춤법 살펴보기"));
    await btn(s, "선생님께 제출").click();
    await settle(s, 900);
    await shot(s, "journal_submitted", { full: true });
    await rect(s, "detail.sent", s.getByText("제출함").first());
  });
  await step("journal feedback view", async () => {
    await go(s, "/journals", 600);
    await s.getByText("인간관계의 중요성").first().click();
    await settle(s, 800);
    await shot(s, "journal_feedback", { full: true });
    await rect(s, "fb.box", s.getByText("선생님 한마디").first().locator("xpath=ancestor::div[contains(@class,'panel') or contains(@class,'notice')][1]"));
  });
  await step("account", async () => {
    await go(s, "/account", 700);
    await shot(s, "account", { full: true });
    await rect(s, "account.verified", s.getByText("인증 완료").first());
  });

  // 자기소개서
  await step("cover list", async () => {
    await go(s, "/cover-letters", 700);
    await shot(s, "cl_list", { full: true });
  });
  await step("cover edit", async () => {
    await go(s, "/cover-letters/1", 1200);
    await shot(s, "cl_edit", { full: true });
    await rect(s, "cl.items", s.locator(".cl-item").first());
    await rect(s, "cl.panel", s.locator("aside").first());
    // 4번(갈등) 항목 재료 보기
    const item = s.locator('[data-item="conflict"]');
    await item.getByRole("button", { name: "이 항목 재료 보기" }).click();
    await settle(s, 1200);
    await item.scrollIntoViewIfNeeded();
    await s.evaluate(() => window.scrollBy(0, -120));
    await s.waitForTimeout(300);
    await shot(s, "cl_materials", { keepScroll: true });
    await rect(s, "cl.conflict", item);
    await rect(s, "cl.mat", s.locator("aside .panel, aside > div").first());
    await rect(s, "cl.mat_insert", s.locator("aside").getByRole("button", { name: "본문에 넣기" }).first());
    await rect(s, "cl.mat_view", s.locator("aside").getByRole("button", { name: "기록 보기" }).first());
    await rect(s, "cl.mat_ai", s.locator("aside").getByRole("button", { name: "AI로 경험 분석" }).first());
    // 기록 보기
    await s.locator("aside").getByRole("button", { name: "기록 보기" }).first().click();
    await settle(s, 600);
    await shot(s, "cl_viewer", { keepScroll: true });
    await s.keyboard.press("Escape");
    await settle(s, 300);
    // 본문에 넣기 → 팝업 알림
    await s.locator("aside").getByRole("button", { name: "본문에 넣기" }).first().click();
    await s.waitForTimeout(250);
    await shot(s, "cl_inserted", { keepScroll: true });
    await rect(s, "cl.toast", ".cl-toast");
    await rect(s, "cl.conflict_text", item.locator("textarea"));
  });
  await step("cover ai", async () => {
    await s.waitForTimeout(4200);   // 팝업이 사라질 때까지
    await s.locator("aside").getByRole("button", { name: "AI로 경험 분석" }).first().click();
    await s.waitForSelector("text=사용하기", { timeout: 20000 }).catch(() => {});
    await settle(s, 900);
    await shot(s, "cl_analysis", { keepScroll: true });
    await rect(s, "cl.analysis", s.locator("aside").getByText(/경험|상황/).first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    const pick = s.locator("aside").getByText("사용하기").first();
    if (await pick.count()) await pick.click();
    await settle(s, 500);
    const gen = s.getByRole("button", { name: "고른 기록으로 자기소개서 작성하기" });
    await rect(s, "cl.gen", gen);
    await shot(s, "cl_picked", { keepScroll: true });
    await gen.click();
    const done = s.getByText("AI가 쓴 초안입니다. 내 말로 고쳐서 쓰세요.").first();
    await done.waitFor({ timeout: 90000 });
    await settle(s, 600);
    const ebox = done.locator("xpath=..");
    await ebox.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await s.waitForTimeout(400);
    await shot(s, "cl_essay", { keepScroll: true });
    await rect(s, "cl.essay", ebox);
    await ebox.getByRole("button", { name: "본문에 넣기" }).click();
    await s.waitForTimeout(250);
    await shot(s, "cl_essay_inserted", { keepScroll: true });
    await rect(s, "cl.toast2", ".cl-toast");
  });
  await step("cover polish/review", async () => {
    await go(s, "/cover-letters/1", 1000);
    const item = s.locator('[data-item="teamwork"]');
    await item.locator("textarea").fill("축제 때 학과 부스에서 게임 프로그램을 운영했다. 손님이 엄청 몰려서 내가 순서표를 만들어 나눠 주기로 했다. 덕분에 대기 시간이 진짜 줄었다.");
    await item.getByRole("button", { name: "말투 다듬기" }).click();
    await settle(s, 900);
    await item.evaluate((el) => el.scrollIntoView({ block: "start" }));
    await s.evaluate(() => window.scrollBy(0, -110));
    await s.waitForTimeout(300);
    await shot(s, "cl_polish", { keepScroll: true });
    await rect(s, "cl.polish_item", item);
    await btn(s, "전체 검토").click();
    await settle(s, 1200);
    await shot(s, "cl_review", { full: true });
    await rect(s, "cl.actions", ".cl-actions");
    await rect(s, "cl.review_box", s.locator(".cl-item").first());
    await s.getByRole("button", { name: /파일로 받기/ }).first().click();
    await settle(s, 400);
    await s.locator(".cl-actions").scrollIntoViewIfNeeded();
    await s.evaluate(() => window.scrollBy(0, 200));
    await s.waitForTimeout(300);
    await shot(s, "cl_download", { keepScroll: true });
    await rect(s, "cl.download", s.getByRole("button", { name: /파일로 받기/ }).first().locator("xpath=.."));
  });
  await s.context().close();

  // ── 이용권 없는 학생(한가상): 잠금 화면 → 학교 코드 입력 ──────
  const h = await newPage();
  await step("locked cover", async () => {
    await loginAs(h, "s_han");
    await go(h, "/cover-letters", 900);
    await shot(h, "cl_locked", { full: true });
    await rectsOf(h, "mask.locked", PRICE);
    const code = h.getByPlaceholder("예: A3KD-7F2M");
    await rect(h, "lock.code", code);
    await rect(h, "lock.box", code.locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await code.fill("GSA2-3BAN");
    const no = h.getByPlaceholder("예: 17");
    if (await no.count()) await no.fill("12");
    await settle(h, 200);
    await shot(h, "cl_code_filled", { full: true });
    await rectsOf(h, "mask.code_filled", PRICE);
    await h.getByRole("button", { name: /등록|확인/ }).first().click();
    await settle(h, 1500);
    await shot(h, "cl_code_done", { full: true });
  });
  await h.context().close();

  await personalPurchase();

  // ── 선생님(김담임) ────────────────────────────────────────
  const t = await newPage();
  await loginAs(t, "teacher");
  await step("teacher home", async () => {
    await go(t, "/teacher", 1200);
    await shot(t, "t_home", { full: true });
    await rect(t, "th.todos", t.getByText("살펴보실 것").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await rect(t, "th.cards", t.getByText("내 학급 학생").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]/.."));
    await rect(t, "th.recent", t.getByText("최근 제출된 일지").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await rect(t, "th.seat", t.getByText("자기소개서 이용권").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
  });
  await step("verify", async () => {
    await go(t, "/verify", 900);
    await shot(t, "verify", { full: true });
    await rect(t, "verify.pending", t.getByText(/인증 신청 대기/).first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await rect(t, "verify.search", t.getByPlaceholder("이름 / 이메일 / 휴대폰번호"));
    await t.getByPlaceholder("이름 / 이메일 / 휴대폰번호").fill("한가상");
    await btn(t, "찾기").click();
    await settle(t, 900);
    await shot(t, "verify_search", { full: true });
    await rect(t, "verify.result", t.getByRole("button", { name: "재학생 인증" }).first().locator("xpath=ancestor::div[contains(@class,'row')][1]"));
    await t.getByRole("button", { name: "재학생 인증" }).first().click();
    await settle(t, 1200);
    await shot(t, "verify_done", { full: true });
    await rect(t, "verify.msg", ".notice-ok");
    await rect(t, "verify.list", t.getByText(/인증된 학생/).first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await btn(t, "승인").click();
    await settle(t, 1200);
    await shot(t, "verify_approved", { full: true });
  });
  await step("students", async () => {
    await go(t, "/students", 900);
    await shot(t, "students", { full: true });
    await rect(t, "students.subjects", t.getByText("내 담당 과목").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await rect(t, "students.scope", t.getByRole("button", { name: "내 학급" }).first().locator("xpath=.."));
    await rect(t, "students.card", t.locator("main").getByText("김가상").first().locator("xpath=ancestor::*[self::a or self::button or contains(@class,'panel')][1]"));
    await rect(t, "students.summary", t.getByText(/학생 \d+명/).first());
    await btn(t, "우리 학교 전체").click();
    await settle(t, 800);
    await shot(t, "students_all", { full: true });
  });
  await step("student detail", async () => {
    await go(t, "/students/4", 900);
    await btn(t, "학교생활일지").click().catch(() => {});
    await settle(t, 700);
    await shot(t, "student_detail", { full: true });
    await t.getByText("정보처리기능사 실기 연습").first().click();
    await settle(t, 900);
    const box = t.locator("textarea").first();
    await rect(t, "detail.journal", t.getByText("정보처리기능사 실기 연습").first().locator("xpath=ancestor::div[contains(@class,'panel') or contains(@class,'entry')][1]"));
    await box.fill("꾸준히 함께 공부하는 모습이 좋아요. 시험 뒤에 무엇이 도움이 됐는지도 적어 보세요.");
    await rect(t, "detail.fb", box);
    await shot(t, "student_fb_typed", { full: true });
    await btn(t, "남기기").click();
    await settle(t, 900);
    await shot(t, "student_fb_done", { full: true });
    await rect(t, "detail.fb_done", t.getByText(/남김/).first());
  });
  await step("teacher seats", async () => {
    await go(t, "/school/seats", 900);
    await shot(t, "t_seats", { full: true });
    await t.getByPlaceholder("인원수").fill("28");
    const sels = t.locator("main select");
    const pick = async (i, re) => {
      const o = (await sels.nth(i).locator("option").allTextContents()).find((x) => re.test(x));
      if (o) await sels.nth(i).selectOption({ label: o });
    };
    await pick(0, /2학년/); await pick(1, /4반/); await pick(2, /소프트웨어/);
    await settle(t, 300);
    await rect(t, "code.form", t.getByPlaceholder("인원수").locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await shot(t, "t_code_filled", { full: true });
    await btn(t, "코드 만들기").click();
    await settle(t, 900);
    await shot(t, "t_code_made", { full: true });
    await rect(t, "code.list", t.getByText("만든 코드").first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
  });
  await t.context().close();

  // ── 학교 계정 ────────────────────────────────────────────
  const c = await newPage();
  await loginAs(c, "school");
  await step("school home", async () => {
    await go(c, "/school", 900);
    await shot(c, "school_home", { full: true });
    await rectsOf(c, "mask.school_home", PRICE);
  });
  await step("school seats", async () => {
    await go(c, "/school/seats", 900);
    await shot(c, "seats", { full: true });
    for (const name of ["등록 코드", "직접 배정", "신청 내역"]) {
      const tb = c.getByRole("button", { name, exact: true }).first();
      if (!(await tb.count())) { console.log("  (no tab)", name); continue; }
      await tb.click();
      await settle(c, 700);
      const nm = { "등록 코드": "codes", "직접 배정": "assign", "신청 내역": "orders" }[name];
      await shot(c, "seats_" + nm, { full: true });
      await rectsOf(c, "mask.seats_" + nm, PRICE);
    }
    // 신청 내역 탭에서 이용권 신청 → 입금 안내
    await c.getByPlaceholder("예: 200").fill("30");
    await c.getByPlaceholder("예: 2학년 전체").fill("1학년 추가");
    await c.getByPlaceholder("통장에 찍히는 이름").fill("가상공업고");
    await settle(c, 400);
    await shot(c, "seats_order_filled", { full: true });
    await rectsOf(c, "mask.seats_order_filled", PRICE);
    await rect(c, "order.form", c.getByPlaceholder("예: 200").locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
    await btn(c, "신청하기").click();
    await settle(c, 1000);
    await shot(c, "seats_order_done", { full: true });
    await rectsOf(c, "mask.seats_order_done", PRICE);
    await rect(c, "order.guide", c.getByText(/입금해주세요|계좌/).first().locator("xpath=ancestor::div[contains(@class,'panel')][1]"));
  });
  await step("school classes", async () => {
    await go(c, "/school/classes", 900);
    await shot(c, "classes", { full: true });
    for (const name of ["학생 명단", "담당 과목"]) {
      const tb = c.getByRole("button", { name, exact: true }).first();
      if (!(await tb.count())) continue;
      await tb.click();
      await settle(c, 700);
      await shot(c, "classes_" + (name === "학생 명단" ? "roster" : "subjects"), { full: true });
    }
  });
  await c.context().close();
}

await browser.close();
save();
console.log("done");
