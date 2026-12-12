// 사용법 영상 캡처 — 시연 환경에서 학생 '김준비'로 실제로 눌러 가며 찍는다(모든 학교·사람·글은 가상).
//   node capture/capture_howto.mjs rdy    준비해 (개발 DB 복사본으로 8810·8410·5192)
//   node capture/capture_howto.mjs rh     기록해 (video/recordhae/demo 재시드, 8801·8101·5191)
// 결과: ../../howto/assets/shots/<rdy|rh>_*.png, public/shots/h_*.png, remotion/howto/meta.json
// 비밀번호는 시연 환경의 계정 파일에서만 읽는다(화면엔 ●●●로만 보인다).
import path from "node:path";
import { fileURLToPath } from "node:url";
import { makeCamera, sqlite, startReadyhae, startRecordhae } from "./howto_env.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const which = process.argv[2];
const cam = makeCamera({
  outDir: path.resolve(here, "../../howto/assets/shots"), pubDir: path.resolve(here, "../public/shots"),
  prefix: "h_", metaFile: path.resolve(here, "../remotion/howto/meta.json"),
});
const { shot, step } = cam;
const go = (p, u, ms) => cam.go(p, u, ms);
const settle = (p, ms) => cam.settle(p, ms);
const up = (l, n = 1) => l.locator(`xpath=${Array(n).fill("..").join("/")}`);

/* ───────────────────────────── 준비해 ───────────────────────────── */
async function readyhae() {
  const env = await startReadyhae();
  const R = "readyhae.ggm.kr";
  try {
    const p = await cam.open(env.base);
    await step("login", async () => {
      await go(p, "/login", 900);
      const r = { card: "form.auth-card", email: "#lEmail", pw: "#lPw", submit: "form.auth-card button[type=submit]",
        join: p.getByRole("link", { name: /가입하기/ }), apply: ".auth-apply" };
      await shot(p, "rdy_login", { rects: r, url: `${R}/login` });
      await p.fill("#lEmail", env.acc.student.email);
      await p.fill("#lPw", "password-demo");
      await shot(p, "rdy_login_filled", { rects: r, url: `${R}/login` });
    });
    await step("join", async () => {
      await go(p, "/join", 900);
      // 2026-11-24 부터 학교 코드 하나(예전 학과별 코드는 사용 중지) — 서버가 켤 때 만든 학교 코드를 쓴다
      const sc = JSON.parse(sqlite(env.db, `select code from join_codes where is_school=1 and active=1
        and school_id=(select school_id from join_codes where code=?) limit 1`, [env.acc.join_code || ""]))[0]?.[0];
      console.log("  school code:", sc);
      await p.fill("#jCode", sc || env.acc.join_code || "");
      await p.locator("#jCode").blur();
      await settle(p, 900);
      const opts = await p.locator("#jMajor option").count().catch(() => 0);
      if (opts > 1) await p.selectOption("#jMajor", { index: 1 }).catch(() => {});
      await p.selectOption("#jGrade", "0").catch(() => {});
      await p.fill("#jName", "이새봄");
      await p.fill("#jBirth", "2011-04-15");
      await p.fill("#jEmail", "new.student@example.com");
      await p.fill("#jPw", "password-demo");
      await p.fill("#jPw2", "password-demo");
      await p.fill("#jPhone", "010-1234-5678");
      for (const id of ["#jTerms", "#jPrivacy"]) await p.check(id).catch(() => {});
      await settle(p, 300);
      await shot(p, "rdy_join", { url: `${R}/join`, rects: { form: "form.auth-card", code: up(p.locator("#jCode")), pick: up(p.locator("#jMajor"), 2), major: up(p.locator("#jMajor")), grade: up(p.locator("#jGrade")), name: up(p.locator("#jName")),
        phone: up(p.locator("#jPhone"), 2), submit: p.getByRole("button", { name: "가입하기" }), checks: up(p.locator("#jTerms"), 1) } });
    });
    // 로그인
    const st = await p.evaluate(async (a) => {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(a) });
      localStorage.setItem("readyhae_token", (await r.json()).access_token);
      return r.status;
    }, env.acc.student);
    if (st !== 200) throw new Error("준비해 로그인 실패");
    await step("home", async () => {
      await go(p, "/home", 1000);
      await shot(p, "rdy_home", { url: `${R}/home`, rects: {
        banner: p.locator("main h1").first().locator("xpath=ancestor::section[1]"), head: "header", side: "aside nav, nav.side, .side-nav",
        progress: p.getByText("진행 상황").first().locator("xpath=ancestor::section[1]"),
        study: p.getByText("미리 공부하기").first().locator("xpath=ancestor::section[1]"),
        menuLessons: p.getByRole("link", { name: /영상 시청/ }).first(), menuStudy: p.getByRole("link", { name: "입학전 공부하기" }).first(),
        menuPlan: p.getByRole("link", { name: "3년 플랜" }).first(), menuQna: p.getByRole("link", { name: "학교에 질문하기" }).first(),
        menuNotice: p.getByRole("link", { name: /공지사항/ }).first(), menuBoard: p.getByRole("link", { name: "게시판", exact: true }).first(),
        menuVideos: p.getByRole("link", { name: "학교/학과영상" }).first(), account: p.getByRole("link", { name: "내 정보" }).first(),
        preentry: ".preentry", preentryBtn: ".preentry a.btn" } });
    });
    await step("notice/board", async () => {
      await go(p, "/notice", 900);
      await shot(p, "rdy_notice", { url: `${R}/notice`, rects: { item: p.locator("main .notice").first(),
        file: p.getByRole("button", { name: "내려받기" }).first() } });
      await go(p, "/board", 900);
      await shot(p, "rdy_board", { url: `${R}/board`, rects: { tabs: "main [role=tablist]", item: p.locator("main .notice").first() } });
    });
    const swapVideo = () => p.evaluate(() => {
      for (const f of document.querySelectorAll("iframe")) {
        const box = document.createElement("div");
        const b = f.getBoundingClientRect();
        box.className = "demo-video";
        box.style.cssText = `width:${b.width}px;height:${b.height}px;border-radius:12px;background:linear-gradient(135deg,#1C2B4F,#2c3f6e);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;color:#fff;font-weight:700;font-size:22px`;
        box.innerHTML = `<div style="width:84px;height:84px;border-radius:50%;background:#F4B400;display:grid;place-items:center"><div style="width:0;height:0;border-left:28px solid #1C2B4F;border-top:17px solid transparent;border-bottom:17px solid transparent;margin-left:8px"></div></div><div>1차시 강의 영상</div>`;
        f.replaceWith(box);
      }
    });
    // 로그인한 학생의 회원 번호(이메일은 암호화돼 있어 DB 에서 바로 찾을 수 없다)
    const mid = await p.evaluate(async () => (await (await fetch("/api/auth/me", { headers: { Authorization: "Bearer " + localStorage.getItem("readyhae_token") } })).json()).id);
    const watch = (rate, seg) => sqlite(env.db, `insert into watch_records(member_id, lesson_n, duration, segments, rate, summary, reflection, submitted_at, updated_at)
      values (?, 1, 600, ?, ?, '', '', null, datetime('now'))
      on conflict(member_id, lesson_n) do update set rate=excluded.rate, segments=excluded.segments, duration=600, summary='', reflection='', submitted_at=null`, [mid, seg, rate]);
    await step("lessons", async () => {
      watch(35, "[[0,210]]");   // 보는 중
      await go(p, "/lessons", 1500);
      await swapVideo(); await settle(p, 300);
      const lr = () => ({ list: p.locator(".lesson-tab").first().locator("xpath=.."), video: ".demo-video", rate: p.getByText(/실제로 재생한 구간만/).first(),
        task: p.getByText(/내용 요약과 느낀 점/).first().locator("xpath=ancestor::section[1]") });
      await shot(p, "rdy_lessons", { url: `${R}/lessons`, rects: lr() });
      // 1차시를 끝까지 본 상태(시연 DB)
      watch(100, "[[0,600]]");
      await go(p, "/lessons", 1500);
      await swapVideo();
      await p.fill("#taskText", "직업계고를 졸업하면 바로 취업하거나, 특별전형으로 대학에 가거나, 취업한 뒤 재직자특별전형으로 공부를 이어 갈 수 있다.");
      const refl = p.locator("form.form textarea").nth(1);
      await refl.fill("대학에 가는 길이 여러 가지라는 걸 알았다. 입학하면 출결부터 잘 관리하겠다.");
      await settle(p, 300);
      await shot(p, "rdy_lessons_filled", { url: `${R}/lessons`, rects: { ...lr(), form: "form.form", submit: p.getByRole("button", { name: /제출하기/ }) } });
      await p.getByRole("button", { name: /제출하기/ }).click();
      await settle(p, 1200);
      await swapVideo(); await settle(p, 300);
      await shot(p, "rdy_lessons_done", { url: `${R}/lessons`, rects: { ...lr(), list1: p.locator(".lesson-tab").first() } });
    });
    await step("videos", async () => {
      await go(p, "/videos", 900);
      await shot(p, "rdy_videos", { url: `${R}/videos`, rects: { school: p.getByText("학교 추천 영상").first().locator("xpath=ancestor::section[1]"),
        major: p.getByText("학과 추천 영상").first().locator("xpath=ancestor::section[1]") } });
    });
    await step("study", async () => {
      await go(p, "/study", 1000);
      const sr = () => ({ majors: p.locator("button.major").first().locator("xpath=.."), tabs: p.getByText(/^기초수학/).first().locator("xpath=.."),
        hide: "label[for=hideMean]", table: "main table" });
      await shot(p, "rdy_study", { url: `${R}/study`, rects: sr() });
      await p.check("#hideMean").catch(() => {});
      await settle(p, 400);
      await shot(p, "rdy_study_hide", { url: `${R}/study`, rects: sr() });
      await p.getByText(/^기초수학/).first().click();
      await settle(p, 800);
      const qf = p.locator("form").filter({ has: p.getByRole("button", { name: "채점" }) }).first();
      // 문제를 읽어 정답을 넣는다(진법·용량 바꾸기 문제)
      const qtext = await qf.locator("xpath=..").innerText();
      const solve = (t) => {
        let m;
        if ((m = t.match(/10진수\s*(\d+).*?2진수/))) return Number(m[1]).toString(2);
        if ((m = t.match(/2진수\s*([01]+).*?10진수/))) return String(parseInt(m[1], 2));
        if ((m = t.match(/16진수\s*([0-9A-F]+).*?10진수/i))) return String(parseInt(m[1], 16));
        if ((m = t.match(/10진수\s*(\d+).*?16진수/))) return Number(m[1]).toString(16).toUpperCase();
        if ((m = t.match(/(\d+)\s*bit는 몇 byte/))) return String(Number(m[1]) / 8);
        if ((m = t.match(/(\d+)\s*byte는 몇 bit/))) return String(Number(m[1]) * 8);
        return "12";
      };
      console.log("  math:", qtext.split(String.fromCharCode(10))[0], "→", solve(qtext));
      await qf.locator("input").first().fill(solve(qtext));
      await qf.getByRole("button", { name: "채점" }).click();
      await settle(p, 600);
      await shot(p, "rdy_study_math", { url: `${R}/study`, rects: { ...sr(), q: qf.locator("xpath=.."), grade: qf.getByRole("button", { name: "채점" }) } });
      await p.getByText(/^자격증/).first().click();
      await settle(p, 600);
      await shot(p, "rdy_study_cert", { url: `${R}/study`, rects: { ...sr(), ladder: p.getByText(/1단계/).first().locator("xpath=ancestor::*[contains(@class,'panel') or self::section][1]") } });
    });
    await step("plan", async () => {
      await go(p, "/plan", 1000);
      const pr = () => ({ goal: p.getByText("3년 목표", { exact: true }).first().locator("xpath=ancestor::section[1]"),
        goalSave: p.getByRole("button", { name: "3년 목표 저장" }), years: p.getByRole("heading", { name: "학년별 목표" }).locator("xpath=ancestor::section[1]"),
        yearsSave: p.getByRole("button", { name: "학년별 목표 저장" }), month: p.getByRole("heading", { name: /월별 목표와 일정/ }).locator("xpath=ancestor::section[1]"),
        cal: p.locator(".cal-cell").first().locator("xpath=.."), addForm: p.getByRole("button", { name: "일정 추가" }).locator("xpath=ancestor::form[1]"),
        word: p.getByRole("button", { name: /Word로 내려받기/ }).first() });
      await shot(p, "rdy_plan", { url: `${R}/plan`, rects: pr() });
      const cells = p.locator(".cal-cell");
      await cells.nth(Math.min(9, (await cells.count()) - 1)).click();
      await settle(p, 300);
      await p.getByPlaceholder("할 일 (예: 자격증 필기 공부)").fill("정보처리기능사 필기 공부");
      await p.getByRole("button", { name: "일정 추가" }).click();
      await settle(p, 900);
      await shot(p, "rdy_plan_event", { url: `${R}/plan`, rects: pr() });
    });
    await step("qna", async () => {
      await go(p, "/qna", 900);
      const qr = () => ({ tabs: p.getByRole("tab").first().locator("xpath=.."), form: p.locator("#qBody").locator("xpath=ancestor::form[1]"),
        submit: p.getByRole("button", { name: "질문 올리기" }), mine: p.getByRole("heading", { name: "내 질문" }).locator("xpath=ancestor::section[1]") });
      await p.fill("#qTitle", "입학 전에 노트북을 준비해야 하나요?").catch(async () => {
        await p.getByPlaceholder("예: 통학버스가 있나요?").fill("입학 전에 노트북을 준비해야 하나요?");
      });
      await p.fill("#qBody", "컴퓨터소프트웨어과 수업에서 개인 노트북을 쓰는지 궁금해요.");
      await settle(p, 300);
      await shot(p, "rdy_qna", { url: `${R}/qna`, rects: qr() });
      await p.getByRole("button", { name: "질문 올리기" }).click();
      await settle(p, 1200);
      // 선생님(총괄) 답변 — 시연 API
      const ans = await p.evaluate(async ({ chief }) => {
        const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(chief) });
        const t = (await r.json()).access_token;
        const qs = await (await fetch("/api/school/questions", { headers: { Authorization: `Bearer ${t}` } })).json();
        const list = Array.isArray(qs) ? qs : (qs.items || qs.questions || []);
        const q = list.find((x) => (x.title || "").includes("노트북"));
        if (!q) return "no question";
        const a = await fetch(`/api/school/questions/${q.id}/answer`, { method: "POST", headers: { Authorization: `Bearer ${t}`, "Content-Type": "application/json" },
          body: JSON.stringify({ answer: "학교 실습실 컴퓨터를 쓰니 따로 준비하지 않아도 돼요. 집에서 연습하고 싶다면 입학 후 상담해 주세요." }) });
        return a.status;
      }, { chief: env.acc.chief });
      console.log("  answer:", ans);
      await go(p, "/qna", 1000);
      await shot(p, "rdy_qna_answered", { url: `${R}/qna`, rects: { ...qr(), q1: p.getByText("입학 전에 노트북을 준비해야 하나요?").first().locator("xpath=ancestor::*[contains(@class,'q') or self::article or self::li][1]") } });
    });
    await step("community", async () => {
      await go(p, "/community", 1500);
      // 2026-11-25 부터 '게시판' 메뉴 안의 탭(학교정보·학과별·우리 기수)
      await shot(p, "rdy_comm", { url: `${R}/community`, rects: { tabs: "main [role=tablist]", cohortTab: p.getByRole("tab", { name: "우리 기수 게시판" }),
        top: ".cm-top", quick: "nav.cm-quick", main: ".cm-home-main",
        cohort: p.locator(".cm-group").first(), major: p.locator(".cm-group").nth(1), side: ".cm-home-side",
        bell: p.getByRole("button", { name: /^알림/ }) } });
      await go(p, "/community/b/cohort-free", 1200);
      await p.locator(".cm-write-open").click();
      await settle(p, 400);
      await p.locator(".cm-form-tags").getByRole("tab", { name: "질문" }).click().catch(() => {});
      await p.fill(".cm-form-title", "입학 전에 같이 기초수학 공부할 사람?");
      await p.fill(".cm-form-body", "준비해 기초수학 세트 1부터 풀고 있어요. 하루 10문제씩 같이 풀 친구 구해요!");
      await settle(p, 300);
      await shot(p, "rdy_comm_write", { url: `${R}/community/b/cohort-free`, rects: { form: ".cm-form", anon: ".cm-anon-tag",
        submit: p.getByRole("button", { name: "올리기" }), list: ".cm-list" } });
      await p.getByRole("button", { name: "올리기" }).click();
      await settle(p, 1200);
      // 같은 기수 친구(시연 계정 student2)가 댓글을 단다 — 시연 API
      const pid = await p.evaluate(async ({ s2 }) => {
        const tk = localStorage.getItem("readyhae_token");
        const list = await (await fetch("/api/community/posts?board=cohort-free", { headers: { Authorization: "Bearer " + tk } })).json();
        const mine = (list.items || []).find((x) => x.title.includes("기초수학"));
        if (!mine) return null;
        try {
          const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(s2) });
          const t2 = (await r.json()).access_token;
          for (const body of ["나도 할래! 세트 1 거의 다 풀었어", "좋아요 저도 같이 해요 🙌"])
            console.log("comment", (await fetch(`/api/community/posts/${mine.id}/comments`, { method: "POST",
              headers: { Authorization: "Bearer " + t2, "Content-Type": "application/json" }, body: JSON.stringify({ body }) })).status);
        } catch (e) { console.log("comment fail", String(e)); }
        return mine.id;
      }, { s2: env.acc.student2 });
      console.log("  post:", pid);
      if (pid) {
        await go(p, `/community/${pid}`, 1200);
        await shot(p, "rdy_comm_post", { url: `${R}/community/${pid}`, rects: { article: ".cm-article", actions: ".cm-art-actions",
          cmts: ".cm-cmts", input: ".cm-cmt-input", note: ".cm-anon" } });
      }
    });
    await step("account", async () => {
      await go(p, "/account", 900);
      await shot(p, "rdy_account", { url: `${R}/account`, rects: { basic: p.getByRole("heading", { name: "기본 정보" }).locator("xpath=ancestor::section[1]"),
        pw: p.getByRole("heading", { name: "비밀번호 바꾸기" }).locator("xpath=ancestor::section[1]") } });
    });
  } finally { env.stop(); await cam.close(); }
}

/* ───────────────────────────── 기록해 ───────────────────────────── */
async function recordhae() {
  const env = await startRecordhae();
  // 소통게시판은 2026-11-25 운영에서 학생에게 공개됨 — 시연 DB 도 처음부터 켜서 모든 화면의 메뉴를 운영과 같게
  sqlite(env.db, "insert or replace into settings(key, value) values ('community_visible', 'on')");
  const D = "diary.ggm.kr";
  try {
    const p = await cam.open(env.base, async (ctx) => {
      await ctx.route("https://udjschool.ggm.kr/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ channel: "sms", enabled: true }) }));
    });
    const email = env.acc.accounts.student.email;
    await step("login", async () => {
      await go(p, "/login", 900);
      const r = { form: "main form", email: "main input[type=email]", pw: "main input[type=password]", submit: p.locator("main").getByRole("button", { name: "로그인" }).first(),
        start: "a.nav-start", signup: p.locator("main").getByRole("link", { name: /회원가입|가입/ }).first() };
      await shot(p, "rh_login", { url: `${D}/login`, rects: r });
      await p.locator("main input[type=email]").fill(email);
      await p.locator("main input[type=password]").fill("password-demo");
      await shot(p, "rh_login_filled", { url: `${D}/login`, rects: r });
    });
    await step("signup", async () => {
      await go(p, "/signup", 900);
      const f = p.locator("form.panel").first();
      const inputs = f.locator("input.input");
      await f.locator("input[type=email]").first().fill("new.student@example.com");
      await inputs.nth(1).fill("오가상");
      await f.locator("input[type=date]").first().fill("2009-05-10");
      await f.locator("input[type=password]").nth(0).fill("password-demo");
      await f.locator("input[type=password]").nth(1).fill("password-demo");
      await f.locator("input[autocomplete=tel], input[placeholder='010-1234-5678']").first().fill("010-1234-5678").catch(() => {});
      for (const c of await f.locator("input[type=checkbox]").all()) await c.check().catch(() => {});
      await settle(p, 300);
      await shot(p, "rh_signup", { url: `${D}/signup`, rects: { form: f, email: f.locator("input[type=email]").first(),
        name: inputs.nth(1), phone: f.locator("input[placeholder='010-1234-5678']").first().locator("xpath=../.."),
        submit: f.locator("button.btn-primary").last(), agree: f.locator("input[type=checkbox]").first().locator("xpath=../..") } });
    });
    const r0 = await p.evaluate(async ({ email, password }) => {
      const res = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
      localStorage.clear();
      localStorage.setItem("udj_journal_token", (await res.json()).access_token);
      localStorage.setItem("udj_cl_tour_seen", "1");
      return res.status;
    }, { email, password: env.acc.password });
    if (r0 !== 200) throw new Error("기록해 로그인 실패");
    await step("home", async () => {
      await go(p, "/", 1000);
      await shot(p, "rh_home", { url: `${D}/`, rects: { quick: p.getByRole("link", { name: "수업일지 쓰기" }).first().locator("xpath=.."),
        quick2: p.getByRole("button", { name: "수업일지 쓰기" }).first().locator("xpath=.."), nav: "header nav",
        mat: p.getByText(/쓸 재료가 먼저/).first().locator("xpath=ancestor::section[1]"),
        records: p.getByText("내가 쌓아 온 기록").first().locator("xpath=ancestor::section[1]") } });
    });
    await step("account", async () => {
      await go(p, "/account", 900);
      await shot(p, "rh_account", { url: `${D}/account`, rects: { code: p.getByText("학교에서 받은 코드 입력").first(),
        school: p.getByText("학교 소속").first().locator("xpath=ancestor::*[contains(@class,'panel')][1]"),
        dl: p.getByRole("link", { name: /내 기록 내려받기/ }).first() } });
    });
    await step("new journal", async () => {
      await go(p, "/journals", 800);
      await p.getByRole("button", { name: "새로 쓰기" }).first().click();
      await settle(p, 500);
      const dlg = p.locator("[role=dialog] .panel").first();   // 바깥 어두운 막(role=dialog)이 아니라 안쪽 창
      await shot(p, "rh_picker", { url: `${D}/journals`, rects: { newBtn: p.getByRole("button", { name: "새로 쓰기" }).first(), dlg,
        diary: p.getByRole("button", { name: /학교생활일지/ }).last(), lesson: p.getByRole("button", { name: /^수업일지/ }).last(),
        activity: p.getByRole("button", { name: /외부활동/ }).last() } });
      await p.getByRole("button", { name: /^수업일지/ }).last().click();
      await settle(p, 900);
      // 과목 고르기
      const sel = p.locator(".subject-pick select").first();
      if (await sel.count()) await sel.selectOption({ label: "웹 프로그래밍" }).catch(() => {});
      await p.locator("input.journal-title").fill("자기소개 페이지 만들기");
      const tas = p.locator("main textarea");
      await tas.nth(0).fill("HTML과 CSS로 나를 소개하는 웹 페이지를 만들었다.");
      await tas.nth(1).fill("내가 만든 화면이 브라우저에 뜨니 뿌듯했다.");
      const cat = p.getByText(/새로운 지식이나 기술을 배우기 위해/).first();
      if (await cat.count()) await cat.click();
      await settle(p, 400);
      const jr = () => ({ title: p.locator("input.journal-title"), fields: tas.nth(1),
        ta1: tas.nth(0), cats: p.getByText(/자기소개서 항목 카테고리/).first().locator("xpath=../.."),
        save: p.getByRole("button", { name: "저장" }).first(), submit: p.getByRole("button", { name: /선생님께 제출/ }).first(),
        buttons: p.getByRole("button", { name: "저장" }).first().locator("xpath=.."), help: p.getByText(/작성 안내/).first() });
      await shot(p, "rh_lesson_filled", { url: `${D}/journals/new?kind=lesson`, rects: jr() });
      await p.getByRole("button", { name: "저장" }).first().click();
      await settle(p, 1200);
      // 저장하면 홈으로 돌아가며 '저장이 완료되었습니다' 창이 뜬다
      const see = p.getByText("방금 쓴 일지 보기").first();
      await shot(p, "rh_lesson_saved", { url: `${D}/`, rects: { modal: p.getByText("저장이 완료되었습니다").first().locator("xpath=../.."), see,
        ok: p.getByRole("button", { name: "확인" }).first() } });
      await see.click();
      await settle(p, 1000);
      const sub = p.getByRole("button", { name: /선생님께 제출/ }).first();
      await shot(p, "rh_lesson_open", { rects: { submit: sub, buttons: sub.locator("xpath=..") } });
      await sub.click();
      await settle(p, 1200);
      await shot(p, "rh_lesson_sent", { rects: { notice: ".notice", submit: p.getByRole("button", { name: /다시 제출/ }).first() } });
    });
    await step("journals feedback", async () => {
      await go(p, "/journals", 900);
      const card = p.locator("main a[href^='/journals/']").filter({ hasText: "인간관계의 중요성" }).first();
      await shot(p, "rh_journals", { url: `${D}/journals`, rects: { fb: card, first: p.locator("main a[href^='/journals/']").first(),
        tabs: p.getByRole("button", { name: "전체보기" }).first().locator("xpath=..") } });
      await card.click();
      await settle(p, 900);
      await shot(p, "rh_journal_fb", { rects: { fb: p.getByText("선생님 한마디").first().locator("xpath=.."), ncs: p.getByText(/NCS 직업기초능력/).first().locator("xpath=..") } });
    });
    await step("my diary", async () => {
      await go(p, "/my-diary", 900);
      const mk = p.getByRole("button", { name: "이 날 일기 만들기" }).first();
      await shot(p, "rh_diary", { url: `${D}/my-diary`, rects: { make: mk, area: mk.locator("xpath=ancestor::section[1]"), guide: p.getByText(/하루 일기는 무엇인가요/).first().locator("xpath=..") } });
      await mk.click();
      await p.getByText("처음 만든 웹 화면").first().waitFor({ timeout: 30000 });
      await settle(p, 800);
      await shot(p, "rh_diary_made", { url: `${D}/my-diary`, rects: { diary: p.getByText("처음 만든 웹 화면").first().locator("xpath=ancestor::*[contains(@class,'panel') or self::article][1]") } });
    });
    await step("cover list/new", async () => {
      await go(p, "/cover-letters", 800);
      await shot(p, "rh_cl_list", { url: `${D}/cover-letters`, rects: { newBtn: p.getByRole("link", { name: "새로 쓰기" }).first(), item: "main a[href^='/cover-letters/']" } });
      await go(p, "/cover-letters/new", 1200);
      await shot(p, "rh_cl_new", { url: `${D}/cover-letters/new`, rects: { title: "main input[type=text]",
        job: p.getByText(/희망하는 직업군/).first().locator("xpath=ancestor::*[contains(@class,'panel')][1]"),
        batch: p.getByText("여러 문항 한번에 AI로 쓰기").first().locator("xpath=ancestor::*[contains(@class,'panel') or contains(@class,'batch')][1]"),
        item1: ".cl-item" } });
    });
    await step("cover materials/ai", async () => {
      await go(p, "/cover-letters/1", 1200);
      const item = p.locator('[data-item="conflict"]');
      await item.getByRole("button", { name: "이 항목 재료 보기" }).click();
      await settle(p, 1200);
      await item.evaluate((el) => el.scrollIntoView({ block: "start" }));
      await p.evaluate(() => window.scrollBy(0, -110));
      await p.waitForTimeout(300);
      const quick = p.locator("aside").getByRole("button", { name: "AI가 재료 골라 바로 쓰기" }).first();
      const vr = () => ({ item, aside: p.locator("aside").first(), quick, view: p.locator("aside").getByRole("button", { name: "기록 보기" }).first(),
        rec: p.locator("aside").getByRole("button", { name: "기록 보기" }).first().locator("xpath=ancestor::*[contains(@class,'mat') or contains(@class,'card') or self::li][1]") });
      await shot(p, "rh_cl_materials", { url: `${D}/cover-letters/1`, full: false, rects: vr() });
      await quick.click();
      const done = p.getByText("AI가 쓴 초안입니다. 내 말로 고쳐서 쓰세요.").first();
      await done.waitFor({ timeout: 90000 });
      await settle(p, 600);
      const ebox = done.locator("xpath=..");
      await ebox.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await p.waitForTimeout(400);
      await shot(p, "rh_cl_essay", { url: `${D}/cover-letters/1`, full: false, rects: { essay: ebox, insert: ebox.getByRole("button", { name: "본문에 넣기" }) } });
      await ebox.getByRole("button", { name: "본문에 넣기" }).click();
      await p.waitForTimeout(4500);
      const acts = p.getByRole("button", { name: "면접질문생성" }).first();
      await acts.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await p.waitForTimeout(400);
      await shot(p, "rh_cl_actions", { url: `${D}/cover-letters/1`, full: false, rects: { save: p.getByRole("button", { name: "저장" }).last(),
        iq: acts, file: p.getByRole("button", { name: /파일로 받기|내려받기/ }).first(), review: p.getByRole("button", { name: /전체 검토/ }).first(), bar: acts.locator("xpath=..") } });
      await acts.click();
      await p.waitForURL(/\/interview/, { timeout: 15000 });
      await settle(p, 900);
      await p.getByRole("button", { name: "면접 질문 30개 만들기" }).click();
      await p.getByText("면접 질문 30개를 만들었습니다").first().waitFor({ timeout: 90000 });
      await settle(p, 800);
      await shot(p, "rh_iq", { url: `${D}/cover-letters/1/interview`, rects: { filter: ".iq-filter", toolbar: ".iq-toolbar",
        q1: p.getByText(/성적 계산기의 평균이 0으로/).first().locator("xpath=ancestor::*[contains(@class,'iq') or self::li or self::article][1]") } });
    });
    // ── 소통게시판(전국·지역 익명, 2026-11-23 · 2026-11-25 학생에게 공개) ──
    await step("community", async () => {
      // 다른 학생들이 먼저 글·댓글을 남겨 둔다(시연 계정)
      const seed = await p.evaluate(async ({ others, password }) => {
        const login = async (email) => (await (await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, password }) })).json()).access_token;
        const H = (t) => ({ Authorization: "Bearer " + t, "Content-Type": "application/json" });
        const posts = [
          [0, { scope: "nation", category: "cert", tag: "question", title: "정보처리기능사 실기 독학 가능할까?", body: "필기는 붙었는데 실기는 처음이라 걱정돼요. 다들 어떻게 공부했어요?" }],
          [1, { scope: "nation", category: "career", tag: "review", title: "현장실습 첫 주 후기", body: "생각보다 배울 게 많았어요. 일지 꼬박꼬박 써 두니 자소서 쓸 때 편하더라고요." }],
          [2, { scope: "nation", category: "free", tag: "daily", title: "시험 끝난 사람 손!", body: "다들 기말 끝났나요? 이번 주말엔 푹 쉬려고요." }],
          [3, { scope: "region", category: "info", tag: "info", title: "이번 달 지역 취업박람회 일정", body: "시청 앞 광장에서 열린대요. 학생도 들어갈 수 있어요." }],
        ];
        const out = [];
        for (const [i, b] of posts) {
          const t = await login(others[i]);
          const r = await fetch("/api/community/posts", { method: "POST", headers: H(t), body: JSON.stringify(b) });
          out.push(r.status);
        }
        return out;
      }, { others: ["s_park", "s_choi", "s_jung", "s_yoon"].map((k) => env.acc.accounts[k].email), password: env.acc.password });
      console.log("  seed posts:", seed.join(","));
      await go(p, "/community", 1500);
      await shot(p, "rh_comm", { url: `${D}/community`, rects: { top: ".cm-top", quick: "nav.cm-quick", main: ".cm-home-main",
        nation: p.locator(".cm-group").first(), region: p.locator(".cm-group").nth(1), side: ".cm-home-side" } });
      await go(p, "/community/b/nation-cert", 1200);
      await p.locator(".cm-write-open").click();
      await settle(p, 400);
      await p.locator(".cm-form-tags").getByRole("tab", { name: "질문" }).click().catch(() => {});
      await p.fill(".cm-form-title", "컴활 2급 필기 며칠 공부하면 될까요?");
      await p.fill(".cm-form-body", "다음 달에 시험 보려고 해요. 기출 몇 회 정도 풀면 붙을 수 있을까요?");
      await settle(p, 300);
      await shot(p, "rh_comm_write", { url: `${D}/community/b/nation-cert`, rects: { form: ".cm-form", anon: ".cm-anon-tag",
        submit: p.getByRole("button", { name: "올리기" }), list: ".cm-list", note: ".cm-anon" } });
      await p.getByRole("button", { name: "올리기" }).click();
      await settle(p, 1200);
      const pid = await p.evaluate(async ({ others, password }) => {
        const tk = localStorage.getItem("udj_journal_token");
        const list = await (await fetch("/api/community/posts?board=nation-cert", { headers: { Authorization: "Bearer " + tk } })).json();
        const mine = (list.items || []).find((x) => x.title.includes("컴활"));
        if (!mine) return null;
        const bodies = ["기출 10회 정도 돌리니까 붙었어요! 틀린 문제만 다시 보세요", "저는 2주 걸렸어요. 화이팅!"];
        for (let i = 0; i < bodies.length; i++) {
          const t = (await (await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email: others[i], password }) })).json()).access_token;
          await fetch(`/api/community/posts/${mine.id}/comments`, { method: "POST", headers: { Authorization: "Bearer " + t, "Content-Type": "application/json" },
            body: JSON.stringify({ body: bodies[i] }) });
          if (i === 0) await fetch(`/api/community/posts/${mine.id}/like`, { method: "POST", headers: { Authorization: "Bearer " + t } });
        }
        return mine.id;
      }, { others: ["s_kang", "s_lee"].map((k) => env.acc.accounts[k].email), password: env.acc.password });
      console.log("  post:", pid);
      if (pid) {
        await go(p, `/community/${pid}`, 1200);
        await shot(p, "rh_comm_post", { url: `${D}/community/${pid}`, rects: { article: ".cm-article", actions: ".cm-art-actions",
          cmts: ".cm-cmts", input: ".cm-cmt-input", note: ".cm-anon" } });
      }
    });
    await step("my records", async () => {
      await go(p, "/my-records", 900);
      await shot(p, "rh_my_records", { url: `${D}/my-records`, rects: { journals: p.getByText(/일지 · 하루 일기/).first().locator("xpath=ancestor::*[contains(@class,'panel')][1]"),
        cl: p.getByText(/자기소개서 · 면접 질문/).first().locator("xpath=ancestor::*[contains(@class,'panel')][1]"),
        all: p.getByRole("heading", { name: "모두 한꺼번에 받기" }).locator("xpath=ancestor::*[contains(@class,'panel')][1]"),
        allBtn: p.getByRole("button", { name: /모두 한꺼번에 받기/ }) } });
    });
    // ── 개인으로 가입한 학생(오가상, 학교 없음): 첫 달 무료 → 유료 신청 → 입금 안내 ──
    await step("solo", async () => {
      // 막 가입한 것처럼 무료 체험을 오늘부터 한 달로 둔다(시연 DB)
      sqlite(env.db, `update users set free_trial_start_at=datetime('now'), free_trial_end_at=datetime('now','+1 month','start of day','-9 hours','+1 day')
        where udj_user_id=?`, [env.acc.accounts.s_oh.id]);
      const q = await cam.open(env.base, async (ctx) => {
        await ctx.route("https://udjschool.ggm.kr/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: "{}" }));
      });
      await q.goto(env.base + "/login");
      const st = await q.evaluate(async ({ email, password }) => {
        const res = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
        localStorage.clear();
        localStorage.setItem("udj_journal_token", (await res.json()).access_token);
        localStorage.setItem("udj_cl_tour_seen", "1");
        return res.status;
      }, { email: env.acc.accounts.s_oh.email, password: env.acc.password });
      if (st !== 200) throw new Error("개인 학생 로그인 실패");
      // 시연 서버 가격이 운영 공개 가격과 다르면 금액을 가린다
      const demoPlans = await q.evaluate(async () => (await (await fetch("/api/personal/plans")).json()).plans);
      const prod = [39000, 69000, 89000];
      const same = JSON.stringify((demoPlans || []).map((x) => x.amount)) === JSON.stringify(prod);
      console.log("  plans same as production:", same);
      const hidePrice = async () => { if (!same) await q.addStyleTag({ content: ".sub-plan span:last-child, main table td:nth-child(n+3){filter:blur(7px)}" }); };
      await go(q, "/", 1000);
      await shot(q, "rh_solo_home", { url: `${D}/`, rects: { dday: ".home-dday", quick: q.getByRole("link", { name: "수업일지 쓰기" }).first().locator("xpath=.."),
        nav: q.getByRole("link", { name: "유료 신청" }).first() } });
      await go(q, "/pricing", 900);
      await hidePrice();
      await shot(q, "rh_pricing", { url: `${D}/pricing`, rects: { table: "main table", trial: q.getByText(/개월 무료 체험/).first().locator("xpath=.."),
        kept: q.getByText("결제하지 않으면 기록은?").first().locator("xpath=.."), apply: q.getByRole("link", { name: "유료 신청하기" }).first(),
        how: q.getByText("신청 방법").first().locator("xpath=..") } });
      await go(q, "/subscribe", 1000);
      const form = q.locator("form.panel").filter({ has: q.locator(".sub-plans") }).first();
      const mine = form.locator("label.sub-plan").filter({ hasText: "내 학년" }).first();
      if (await mine.count()) await mine.click(); else await form.locator("label.sub-plan").first().click();
      const bank = form.getByText("계좌 입금 (입금 확인 후 열림)");
      if (await bank.count()) await bank.click();
      const ins = form.locator("input.input");
      await ins.nth(0).fill("오보호");
      await ins.nth(1).fill("010-2222-3333");
      await form.getByPlaceholder("입금자명").fill("오보호").catch(() => {});
      await form.locator("input[inputmode=tel]").last().fill("010-2222-3333").catch(() => {});
      await form.locator(".sub-consent input").check().catch(() => {});
      await settle(q, 300);
      await hidePrice();
      await shot(q, "rh_solo_sub", { url: `${D}/subscribe`, rects: { form, plans: ".sub-plans", consent: ".sub-consent",
        button: form.locator("button.btn-primary").last(), fields: ins.nth(0).locator("xpath=../..") } });
      await form.locator("button.btn-primary").last().click();
      await settle(q, 1200);
      // 시연 환경의 계좌는 실제가 아니므로 가린다
      await q.addStyleTag({ content: ".sub-bank dd{filter:blur(7px)}" });
      await hidePrice();
      await settle(q, 300);
      await shot(q, "rh_solo_bank", { url: `${D}/subscribe`, rects: { bank: ".sub-bank" } });
      await q.context().close();
    });
  } finally { env.stop(); await cam.close(); }
}

if (which === "rdy") await readyhae();
else if (which === "rh") await recordhae();
else console.log("usage: node capture/capture_howto.mjs rdy|rh");
console.log("done");
