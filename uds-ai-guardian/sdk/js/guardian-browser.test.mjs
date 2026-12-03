// node --test sdk/js/guardian-browser.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { capture, flush, init, normalizePath, reportApiFailure, scrub, _test } from "./guardian-browser.js";

const vectors = JSON.parse(readFileSync(new URL("../privacy_vectors.json", import.meta.url), "utf8"));

test("가림 규칙이 서버·Python SDK 와 같다(공통 시험 자료)", () => {
  for (const c of vectors.cases) {
    const out = scrub(c.input);
    for (const x of c.must_not_contain || []) assert.ok(!out.includes(x), `${c.name}: ${out}`);
    for (const x of c.must_contain || []) assert.ok(out.includes(x), `${c.name}: ${out}`);
  }
  for (const c of vectors.paths) assert.equal(normalizePath(c.input), c.expect);
});

function fakeBrowser() {
  const listeners = {};
  const store = new Map();
  globalThis.window = { addEventListener: (n, f) => { (listeners[n] ||= []).push(f); } };
  globalThis.document = { readyState: "loading", getElementById: () => ({ childElementCount: 1 }) };
  globalThis.location = { pathname: "/student/home/42" };
  globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k) };
  Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true, writable: true });
  const sent = [];
  let mode = "up";
  globalThis.fetch = async (url, opt) => {
    if (mode === "down") throw new TypeError("Failed to fetch");
    sent.push(JSON.parse(opt.body));
    return { status: mode === "busy" ? 503 : 204 };
  };
  return { listeners, store, sent, setMode: (m) => { mode = m; } };
}

test("오류 잡기·합치기·상한·실패 시 임시 저장", async () => {
  const b = fakeBrowser();
  init({ release: "web-1", flushMs: 999999, maxPerMinute: 5 });
  // JS 오류 3번(같은 것) → 1건 count 3
  const err = new TypeError("x is undefined for kim@example.com");
  for (let i = 0; i < 3; i++) b.listeners.error[0]({ error: err, message: err.message, filename: "https://t/assets/index-AbC.js?v=1", lineno: 1 });
  b.listeners.unhandledrejection[0]({ reason: new Error("promise boom") });
  b.listeners.error[0]({ target: { tagName: "SCRIPT", src: "https://t/assets/index-x.js" } });
  reportApiFailure({ method: "get", path: "/api/lessons/12?token=x", status: 500, ms: 33.4 });
  await flush();
  const evs = b.sent[0].events;
  const js = evs.find((e) => e.kind === "js_error");
  assert.equal(js.count, 3);
  assert.ok(!JSON.stringify(evs).includes("kim@example.com"));
  assert.equal(js.page, "/student/home/{id}");
  assert.ok(evs.find((e) => e.kind === "unhandled_rejection"));
  assert.ok(evs.find((e) => e.kind === "page_load_failure"));
  const api = evs.find((e) => e.kind === "api_failure");
  assert.equal(api.request_path, "/api/lessons/{id}");
  assert.equal(api.http_status, 500);
  assert.equal(api.request_method, "GET");
  // 분당 상한(5): 새 오류 10개 중 1개만 더 들어감(이미 4건 씀)
  for (let i = 0; i < 10; i++) capture("js_error", { error_type: "E", message: `m${i}` });
  assert.equal(_test.state.queue.size, 1);
  // 연결 실패 → 화면 영향 없이 false. 503 → localStorage 에 두었다가 다음 flush 에 보냄
  b.setMode("down");
  assert.equal(await flush(), false);
  _test.state.inMinute = 0;
  capture("js_error", { error_type: "E", message: "later" });
  b.setMode("busy");
  assert.equal(await flush(), false);
  assert.ok(b.store.get("guardian_pending"));
  b.setMode("up");
  await flush();
  assert.ok(b.sent.at(-1).events.some((e) => e.message === "later"));
  assert.equal(b.store.get("guardian_pending"), undefined);
});

test("SDK 안의 오류는 밖으로 나가지 않는다", () => {
  assert.doesNotThrow(() => capture("js_error", { get message() { throw new Error("bad getter"); } }));
  assert.doesNotThrow(() => _test.savePending([{ toJSON() { throw new Error("x"); } }]));
});
