const { app, BrowserWindow, ipcMain, net, shell, session, safeStorage, dialog } = require('electron');
const path = require('path');
const fs = require('fs');
const { Crawler } = require('./crawler');
const { DeepScanner } = require('./deep');
const { ArticleMaker } = require('./article');
const { DEFAULT_GUIDE, testConnection } = require('./writer');

const DEFAULT_KEYWORDS = ['특성화고', '마이스터고', '직업계고'];
const userDir = () => app.getPath('userData');
const settingsPath = () => path.join(userDir(), 'settings.json');
const dataPath = () => path.join(userDir(), 'items.json');
const sourcesPath = () => path.join(userDir(), 'sources.json');
const scannedPath = () => path.join(userDir(), 'scanned.json');
const keysPath = () => path.join(userDir(), 'keys.json');

// API 키는 Windows 계정 암호화(safeStorage)로 저장하고 화면 쪽에는 있는지 여부만 알려 준다
function loadKeys() {
  const raw = readJson(keysPath(), {});
  const out = {};
  for (const k of ['gemini', 'claude']) {
    try {
      if (raw[k]?.enc) out[k] = safeStorage.decryptString(Buffer.from(raw[k].enc, 'base64'));
      else if (raw[k]?.plain) out[k] = raw[k].plain;
    } catch { /* 다른 PC에서 복사해 온 키 파일 등 */ }
  }
  out.gemini ||= process.env.GEMINI_API_KEY || process.env.GOOGLE_API_KEY || '';
  out.claude ||= process.env.ANTHROPIC_API_KEY || '';
  return out;
}
function saveKey(which, value) {
  const raw = readJson(keysPath(), {});
  const v = String(value || '').trim();
  if (!v) delete raw[which];
  else raw[which] = safeStorage.isEncryptionAvailable() ? { enc: safeStorage.encryptString(v).toString('base64') } : { plain: v };
  writeJson(keysPath(), raw);
}

function readJson(file, fallback) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return fallback; }
}
function writeJson(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = file + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(value, null, 2), 'utf8');
  fs.renameSync(tmp, file);
}

const SOURCES_EXAMPLE = [{
  id: 'my-example', group: '교육지원청', agency: '예시교육지원청', board: '공지사항', enabled: false,
  url: '여기에 게시판 검색 결과 주소를 붙여넣고 검색어 자리를 {kw}로 바꾸세요',
}];

// 기본 목록은 앱에 들어 있는 것을 쓰고, 사용자가 sources.json에 적은 게시판을 덧붙인다(같은 id면 덮어씀).
function loadSources() {
  const defaults = [
    ...readJson(path.join(__dirname, 'sources.default.json'), []),
    ...readJson(path.join(__dirname, 'sources.offices.json'), []),
  ];
  if (!fs.existsSync(sourcesPath())) writeJson(sourcesPath(), SOURCES_EXAMPLE);
  const mine = readJson(sourcesPath(), []);
  const byId = new Map(defaults.map((s) => [s.id, { ...s, custom: false }]));
  if (Array.isArray(mine)) {
    for (const s of mine) {
      if (!s || !s.id || !/^https?:\/\//.test(s.url || '') || s.enabled === false) continue;
      byId.set(s.id, { group: '추가', ...byId.get(s.id), ...s, custom: true });
    }
  }
  return Array.from(byId.values());
}

function loadSettings() {
  const s = readJson(settingsPath(), {});
  return {
    keywords: Array.isArray(s.keywords) && s.keywords.length ? s.keywords : DEFAULT_KEYWORDS,
    disabled: Array.isArray(s.disabled) ? s.disabled : [],
    delayMs: Number.isFinite(s.delayMs) ? s.delayMs : 400,
    // 본문·첨부파일 검사: 기본은 꺼 둠(글마다 상세 페이지·첨부를 내려받아 느리고 트래픽이 많다)
    deep: {
      enabled: !!s.deep?.enabled,
      scope: s.deep?.scope === 'all' ? 'all' : 'main',
      days: [3, 7, 14, 30].includes(s.deep?.days) ? s.deep.days : 7,
    },
    // 가공글 작성: 기본은 Gemini 무료 등급
    writer: {
      provider: s.writer?.provider === 'claude' ? 'claude' : 'gemini',
      geminiModel: s.writer?.geminiModel || 'gemini-flash-latest',
      claudeModel: s.writer?.claudeModel || 'claude-haiku-5-5',
      webSearch: s.writer?.webSearch !== false,
      outDir: s.writer?.outDir || path.join(app.getPath('documents'), '직업계고 소식 가공'),
      guide: s.writer?.guide || DEFAULT_GUIDE,
    },
  };
}

function loadData() {
  const d = readJson(dataPath(), {});
  return { items: d.items || {}, lastRun: d.lastRun || null, lastErrors: d.lastErrors || [] };
}

// 화면 없이 크롬으로 페이지를 띄워 자바스크립트 리다이렉트·대기열을 통과한 HTML을 얻는다.
async function renderHtml(url) {
  const win = new BrowserWindow({ show: false, width: 1280, height: 900, webPreferences: { offscreen: false, javascript: true, images: false } });
  win.webContents.setAudioMuted(true);
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  try {
    const loaded = new Promise((resolve) => {
      win.webContents.once('did-finish-load', resolve);
      setTimeout(resolve, 20000);
    });
    win.loadURL(url).catch(() => {});
    await loaded;
    // 첫 페이지가 SSO·대기열을 거쳐 메인으로 튕겨 나갔으면 원래 주소를 한 번 더 연다.
    await new Promise((r) => setTimeout(r, 2500));
    let cur = win.webContents.getURL();
    if (new URL(cur).pathname !== new URL(url).pathname) {
      const again = new Promise((resolve) => { win.webContents.once('did-finish-load', resolve); setTimeout(resolve, 20000); });
      win.loadURL(url).catch(() => {});
      await again;
      await new Promise((r) => setTimeout(r, 2000));
      cur = win.webContents.getURL();
    }
    const html = await win.webContents.executeJavaScript('document.documentElement.outerHTML');
    return { html, url: cur };
  } finally {
    if (!win.isDestroyed()) win.destroy();
  }
}

let crawler = null;
let deep = null;

// 본문·첨부 검사에서 이미 열어 본 글 목록(90일 지나면 잊는다)
function loadScanned() {
  const c = readJson(scannedPath(), {});
  const cut = new Date(Date.now() - 90 * 86400000).toISOString().slice(0, 10);
  for (const [k, v] of Object.entries(c)) if (!v || v.at < cut) delete c[k];
  return c;
}

async function runCrawl(onProgress) {
  const settings = loadSettings();
  const sources = loadSources().filter((s) => !settings.disabled.includes(s.id));
  crawler = new Crawler({ net, renderHtml, delayMs: settings.delayMs });
  const runId = new Date().toISOString();
  const first = await crawler.run(sources, settings.keywords, (p) => onProgress({ ...p, phase: 'title' }));
  const results = first.results;
  const errors = first.errors;
  let { cancelled } = first;
  let deepStats = null;

  if (settings.deep.enabled && !cancelled) {
    const deepSources = sources.filter((s) => settings.deep.scope === 'all' || s.group !== '교육지원청');
    const fetchText = async (url, post) => {
      const src = { url, post };
      const p = await crawler.fetchPage(src, null);
      return crawler.renderIfNeeded(src, p, false);
    };
    const cache = loadScanned();
    deep = new DeepScanner({ net, fetchText, delayMs: settings.delayMs, cache, days: settings.deep.days });
    const r = await deep.run(deepSources, settings.keywords, (p) => onProgress({ ...p, phase: 'deep' }));
    results.push(...r.results);
    errors.push(...r.errors);
    cancelled = deep.cancelled;
    deepStats = deep.stats;
    writeJson(scannedPath(), cache);
    deep = null;
  }
  crawler = null;

  const data = loadData();
  let added = 0;
  for (const r of results) {
    const id = r.link;
    const prev = data.items[id];
    const where = [].concat(r.where || '제목');
    if (prev) {
      prev.keywords = Array.from(new Set([...(prev.keywords || []), r.keyword]));
      prev.where = Array.from(new Set([...(prev.where || ['제목']), ...where]));
      if (r.date) prev.date = r.date;
      prev.title = r.title || prev.title;
      prev.lastSeen = runId;
    } else {
      data.items[id] = {
        id, title: r.title, link: r.link, date: r.date, agency: r.agency, board: r.board, group: r.group, sido: r.sido,
        sourceId: r.sourceId, listUrl: r.listUrl, keywords: [r.keyword], where, firstSeen: runId, lastSeen: runId, read: false,
      };
      added += 1;
    }
  }
  const failedSources = new Set(errors.map((e) => e.sourceId));
  data.lastRun = { at: runId, found: results.length, added, sources: sources.length, failed: failedSources.size, cancelled, deep: deepStats };
  data.lastErrors = errors;
  writeJson(dataPath(), data);
  return data;
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1600, height: 960, minWidth: 1000, minHeight: 640,
    title: '직업계고 소식 모음',
    backgroundColor: '#f4f5f7',
    autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, webviewTag: true },
  });
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  return win;
}

// 미리보기 창 안에서 새 창으로 열리는 링크는 그 칸 안에서 연다.
app.on('web-contents-created', (_e, contents) => {
  if (contents.getType() !== 'webview') return;
  contents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) contents.loadURL(url);
    return { action: 'deny' };
  });
});

ipcMain.handle('state:get', () => ({ settings: loadSettings(), sources: loadSources(), data: loadData(), dataDir: userDir() }));

ipcMain.handle('settings:save', (_e, patch) => {
  const cur = loadSettings();
  const next = { ...cur, ...patch, deep: { ...cur.deep, ...(patch.deep || {}) }, writer: { ...cur.writer, ...(patch.writer || {}) } };
  next.keywords = (next.keywords || []).map((k) => String(k).trim()).filter(Boolean);
  writeJson(settingsPath(), next);
  return loadSettings(); // 빈 값은 기본값으로 채워 돌려준다
});

ipcMain.handle('crawl:start', async (e) => {
  if (crawler) return { busy: true };
  const sender = e.sender;
  const data = await runCrawl((p) => {
    if (!sender.isDestroyed()) sender.send('crawl:progress', { phase: p.phase, done: p.done, total: p.total, agency: p.source.agency, board: p.source.board, count: p.count });
  });
  return { data };
});

ipcMain.handle('crawl:cancel', () => { crawler?.cancel(); deep?.cancel(); return true; });

ipcMain.handle('items:update', (_e, ids, patch) => {
  const data = loadData();
  for (const id of ids) if (data.items[id]) Object.assign(data.items[id], patch);
  writeJson(dataPath(), data);
  return data;
});

ipcMain.handle('items:clear', () => {
  const data = { items: {}, lastRun: null, lastErrors: [] };
  writeJson(dataPath(), data);
  return data;
});

ipcMain.handle('open:external', (_e, url) => { if (/^https?:/i.test(url)) shell.openExternal(url); });
ipcMain.handle('open:sourcesFile', () => { loadSources(); shell.openPath(sourcesPath()); });
ipcMain.handle('sources:reload', () => loadSources());

// ---------- 가공 ----------
ipcMain.handle('keys:status', () => { const k = loadKeys(); return { gemini: !!k.gemini, claude: !!k.claude }; });
ipcMain.handle('keys:set', (_e, which, value) => {
  if (!['gemini', 'claude'].includes(which)) return false;
  saveKey(which, value);
  return true;
});
ipcMain.handle('writer:test', () => {
  const w = loadSettings().writer;
  const keys = loadKeys();
  return testConnection({ provider: w.provider, apiKey: keys[w.provider], model: w.provider === 'claude' ? w.claudeModel : w.geminiModel });
});
ipcMain.handle('dialog:chooseFolder', async (e) => {
  const r = await dialog.showOpenDialog(BrowserWindow.fromWebContents(e.sender), { properties: ['openDirectory', 'createDirectory'], title: '가공 자료를 저장할 폴더' });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('open:path', (_e, p) => {
  if (typeof p === 'string' && fs.existsSync(p) && fs.statSync(p).isDirectory()) return shell.openPath(p);
  return '폴더가 없습니다';
});

let maker = null;
function makeFetchText(crawler) {
  return async (url, post) => {
    const p = await crawler.fetchPage({ url, post }, null);
    const r = await crawler.renderIfNeeded({ url, post }, p, false);
    if (!r.html) throw new Error(r.error || '페이지를 받지 못했습니다');
    return r;
  };
}

ipcMain.handle('article:make', async (e, ids) => {
  if (maker) return { busy: true };
  const sender = e.sender;
  const send = (p) => { if (!sender.isDestroyed()) sender.send('article:progress', p); };
  const settings = loadSettings();
  const data = loadData();
  const crawler = new Crawler({ net, renderHtml, delayMs: settings.delayMs });
  maker = new ArticleMaker({
    net, fetchText: makeFetchText(crawler), settings: settings.writer, keys: loadKeys(),
    items: Object.values(data.items), outDir: settings.writer.outDir, onStep: send,
  });
  const results = [];
  try {
    for (const id of ids) {
      const item = data.items[id];
      if (!item) continue;
      if (maker.abort.signal.aborted) { send({ id, step: '중지됨' }); continue; }
      try {
        const folder = await maker.make(item);
        results.push({ id, folder });
        const fresh = loadData(); // 그사이 다른 저장이 있었을 수 있어 다시 읽어 붙인다
        if (fresh.items[id]) { fresh.items[id].processed = folder; writeJson(dataPath(), fresh); }
      } catch (err) {
        results.push({ id, error: err.message });
        send({ id, step: '실패', error: maker.abort.signal.aborted ? '중지됨' : err.message });
      }
    }
  } finally {
    maker = null;
  }
  return { results, data: loadData() };
});
ipcMain.handle('article:cancel', () => { maker?.cancel(); return true; });

// 개발용: 화면 없이 한 번 수집하고 결과 요약을 출력한다 (npm run crawl-test)
async function crawlTest() {
  const only = process.argv.find((a) => a.startsWith('--only='))?.slice(7).split(',');
  const settings = loadSettings();
  let sources = loadSources().filter((s) => !settings.disabled.includes(s.id));
  if (only) sources = sources.filter((s) => only.includes(s.id));
  const c = new Crawler({ net, renderHtml, delayMs: 300 });
  const t0 = Date.now();
  const { results, errors } = await c.run(sources, settings.keywords, (p) => {
    console.log(`[${p.done}/${p.total}] ${p.source.agency} ${p.source.board}: ${p.count}건`);
  });
  // --deep: 본문·첨부 검사도 해 본다(캐시는 쓰지 않음)
  if (process.argv.includes('--deep')) {
    const fetchText = async (url, post) => c.renderIfNeeded({ url, post }, await c.fetchPage({ url, post }, null), false);
    const ds = new DeepScanner({ net, fetchText, delayMs: 300, cache: {}, days: Number(process.argv.find((a) => a.startsWith('--days='))?.slice(7)) || 7, log: console.log });
    const r = await ds.run(sources, settings.keywords, (p) => console.log(`[본문 ${p.done}/${p.total}] ${p.source.agency} ${p.source.board}: ${p.count}건`));
    results.push(...r.results);
    errors.push(...r.errors);
    console.log('deep stats', ds.stats);
  }
  const out = { seconds: Math.round((Date.now() - t0) / 1000), total: results.length, errors, results };
  fs.writeFileSync(path.join(process.cwd(), 'crawl-test.json'), JSON.stringify(out, null, 2), 'utf8');
  console.log(`done: ${results.length}건, 오류 ${errors.length}, ${out.seconds}초`);
}

// 개발용: --article-test=글주소일부,… [--out=폴더] → AI 대신 받은 자료를 그대로 초안에 넣어 폴더를 만든다.
// 실제 AI로 쓰려면 --live (설정의 키 사용)
async function articleTest() {
  const wants = process.argv.find((a) => a.startsWith('--article-test='))?.slice(15).split(',') || [];
  const out = process.argv.find((a) => a.startsWith('--out='))?.slice(6) || path.join(process.cwd(), 'article-test');
  const settings = loadSettings();
  const data = loadData();
  const items = Object.values(data.items);
  const picks = wants.map((w) => items.find((i) => i.link.includes(w) || i.title.includes(w))).filter(Boolean);
  const live = process.argv.includes('--live');
  const fake = async ({ system, user, onText }) => {
    onText?.(user.length);
    return { text: `# (시험) AI 대신 넣은 입력 내용\n\n## 시스템 지침\n${system}\n\n## 사용자 입력\n${user}`, sources: [], usage: null, model: 'test', webSearch: false };
  };
  const crawler = new Crawler({ net, renderHtml, delayMs: 300 });
  const m = new ArticleMaker({
    net, fetchText: makeFetchText(crawler), settings: settings.writer, keys: loadKeys(), items, outDir: out,
    onStep: (p) => console.log(`  ${p.step}${p.folder ? ` → ${p.folder}` : ''}`), writer: live ? undefined : fake,
  });
  for (const it of picks) {
    console.log(`== ${it.agency} ${it.title}`);
    try { await m.make(it); } catch (e) { console.log('  실패:', e.message); }
  }
}

app.whenReady().then(async () => {
  session.defaultSession.setUserAgent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36');
  if (process.argv.some((a) => a.startsWith('--article-test='))) {
    try { await articleTest(); } catch (e) { console.error(e); }
    app.quit();
    return;
  }
  if (process.argv.includes('--crawl-test')) {
    try { await crawlTest(); } catch (e) { console.error(e); }
    app.quit();
    return;
  }
  const win = createWindow();
  // 개발용: --shot=파일.png [--shot-js=스크립트] → 화면을 찍고 종료
  const shot = process.argv.find((a) => a.startsWith('--shot='))?.slice(7);
  if (shot) {
    const js = process.argv.find((a) => a.startsWith('--shot-js='))?.slice(10);
    win.webContents.once('did-finish-load', async () => {
      await new Promise((r) => setTimeout(r, 1500));
      if (js) console.log("shot-js:", JSON.stringify(await win.webContents.executeJavaScript(fs.readFileSync(js, "utf8")).catch((e) => String(e))));
      await new Promise((r) => setTimeout(r, Number(process.env.SHOT_WAIT || 9000)));
      win.show();
      win.focus();
      await new Promise((r) => setTimeout(r, 500));
      fs.writeFileSync(shot, (await win.webContents.capturePage()).toPNG());
      app.quit();
    });
  }
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('window-all-closed', () => {
  if (!process.argv.includes("--crawl-test") && !process.argv.some((a) => a.startsWith("--article-test="))) app.quit();
});
