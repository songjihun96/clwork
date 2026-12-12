// 교육지원청 홈페이지에서 공지사항·보도자료·고시공고 게시판을 찾아 검색 주소를 만들고 실제로 검색되는지 확인한다.
// 실행: npx electron tools/discover.js [--only=이름,이름]
const { app, BrowserWindow, net, session } = require('electron');
const fs = require('fs');
const path = require('path');
const cheerio = require('cheerio');
const { parseList } = require('../src/crawler');

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
const offices = JSON.parse(fs.readFileSync(path.join(__dirname, 'offices-list.json'), 'utf8'));
const CATS = [
  { board: '보도자료', re: /^(보도자료|보도\/?해명|보도·해명|언론보도|교육소식|보도\s?자료)$/ },
  { board: '공지사항', re: /^(공지사항|공지|알림사항)$/ },
  { board: '고시공고', re: /^(고시[\s·/ㆍ]*공고|공고[\s·/ㆍ]*고시|고시|공고|고시공고|입법예고|행정예고)$/ },
];

// 게시판 목록 주소 → 제목 검색 주소({kw})
function toSearch(listUrl) {
  const u = new URL(listUrl);
  const p = u.pathname;
  const drop = ['searchType', 'searchValue', 'searchStr', 'q_searchKeyTy', 'q_searchVal', 'sc', 'sw', 'keyword', 'currPage', 'page', 'pageIndex'];
  drop.forEach((k) => u.searchParams.delete(k));
  let add = null;
  if (/selectNttList\.do$/.test(p)) add = 'searchType=sj&searchValue={kw}';
  else if (/\/boardCnts\/list(Renew)?\.do$/.test(p)) add = 'searchType=S&searchStr={kw}';
  else if (/BD_selectBbsList\.do$/.test(p)) add = 'q_searchKeyTy=ttl___1002&q_searchVal={kw}';
  else if (/\/board\/list\.do$/.test(p) && u.searchParams.get('baNo')) add = 'selKey=boSubject&keyword={kw}'; // 충남 지원청
  else if (/\/board\/list\.\w+$/.test(p)) add = 'searchType=DATA_TITLE&keyword={kw}';
  else if (/\/bbs\/list\.do$/.test(p)) add = 'sc=BBS_SJ&sw={kw}';
  else if (/\/sub\.php$/.test(p) && u.searchParams.get('menukey')) add = 'search=Y&search=1&kwd={kw}'; // 충북 지원청
  else if (u.hostname === 'office.jbedu.kr' && /^\/\w+\/\w+\/(index|list)\.do$/.test(p)) { // 전북 지원청
    u.pathname = p.replace(/index\.do$/, 'list.do');
    add = 's_field=title&s_word={kw}';
  }
  if (!add) return null;
  const base = u.href;
  return base + (base.includes('?') ? '&' : '?') + add;
}

const isBoardUrl = (h) => /selectNttList\.do|\/boardCnts\/list|BD_selectBbsList\.do|\/board\/list\.\w+|\/bbs\/list\.do|office\.jbedu\.kr\/\w+\/M\w+\/index\.do|\/sub\.php\?menukey=/.test(h);

async function fetchHtml(url, postBody) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 20000);
  try {
    const res = await net.fetch(url, {
      method: postBody ? 'POST' : 'GET', body: postBody || undefined, signal: ctrl.signal,
      headers: { 'User-Agent': UA, ...(postBody ? { 'Content-Type': 'application/x-www-form-urlencoded' } : {}) },
    });
    return { html: await res.text(), url: res.url || url, status: res.status };
  } finally { clearTimeout(t); }
}

// 자바스크립트 리다이렉트가 끝나 1.5초 동안 로딩이 없을 때까지 기다린다(최대 15초)
async function settle(win) {
  const until = Date.now() + 15000;
  let quietSince = Date.now();
  while (Date.now() < until) {
    await new Promise((r) => setTimeout(r, 300));
    if (win.isDestroyed()) return;
    if (win.webContents.isLoading()) quietSince = Date.now();
    else if (Date.now() - quietSince > 1500) return;
  }
}

async function render(url) {
  const win = new BrowserWindow({ show: false, webPreferences: { images: false } });
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  try {
    const done = new Promise((r) => { win.webContents.once('did-finish-load', r); setTimeout(r, 20000); });
    win.loadURL(url).catch(() => {});
    await done;
    await settle(win);
    return { html: await win.webContents.executeJavaScript('document.documentElement.outerHTML'), url: win.webContents.getURL() };
  } catch { return { html: '', url }; } finally { if (!win.isDestroyed()) win.destroy(); }
}

async function getPage(url) {
  try {
    const r = await fetchHtml(url);
    if (r.html.length > 6000 && !/NetFunnel_Action/.test(r.html.slice(0, 8000))) return r;
  } catch { /* 아래 */ }
  return render(url);
}

function candidates(html, baseUrl) {
  const $ = cheerio.load(html);
  const found = [];
  $('a').each((_, a) => {
    const t = $(a).text().replace(/\s+/g, ' ').trim();
    let h = $(a).attr('href') || '';
    // 상위 메뉴(href="#")면 같은 메뉴 안 첫 하위 링크를 쓴다 (서울 지원청 등)
    if (/^(#|javascript)/i.test(h)) h = $(a).closest('li').find('ul a[href]').filter((_, x) => !/^(#|javascript)/i.test($(x).attr('href'))).first().attr('href') || '';
    if (!h || t.length > 14) return;
    const cat = CATS.find((c) => c.re.test(t));
    if (!cat) return;
    let abs;
    try { abs = new URL(h, baseUrl).href; } catch { return; }
    found.push({ board: cat.board, text: t, url: abs });
  });
  // 같은 주소 중복 제거, 같은 사이트 안의 링크 → 게시판 주소처럼 생긴 것 순으로
  const seen = new Set();
  const host = new URL(baseUrl).hostname;
  const score = (c) => (new URL(c.url).hostname === host ? 2 : 0) + (isBoardUrl(c.url) ? 1 : 0);
  return found.filter((c) => !seen.has(c.url) && seen.add(c.url)).sort((a, b) => score(b) - score(a));
}

// 메뉴 주소가 게시판 본문을 감싼 페이지면(전북 index.jbe?menuCd= 등) 안쪽 게시판 주소를 찾는다
async function resolveBoard(url) {
  if (isBoardUrl(url)) return url;
  // 서울 지원청: 메인에 걸린 게 글 주소(…/1360070_4146.html)면 같은 폴더의 목록(index.html)
  if (/\/CMS\/.+\/\d+_\d+\.html$/.test(url)) return url.replace(/\d+_\d+\.html$/, 'index.html');
  const r = await getPage(url);
  if (isBoardUrl(r.url)) return r.url;
  const $ = cheerio.load(r.html);
  let inner = null;
  $('a, form, iframe').each((_, el) => {
    if (inner) return;
    const h = $(el).attr('href') || $(el).attr('action') || $(el).attr('src') || '';
    if (isBoardUrl(h) && !/view|Info|download/i.test(h)) { try { inner = new URL(h, r.url).href; } catch { /* 무시 */ } }
  });
  return inner || r.url; // 안쪽 게시판이 없으면 그 페이지 자체를 목록으로 본다
}

const enc = (s) => encodeURIComponent(s);
async function validate(searchUrl) {
  const a = await fetchHtml(searchUrl.replace('{kw}', enc('학교')));
  let items = parseList(a.html, a.url, '학교');
  let mode = 'get';
  let post = null;
  if (!items.length) {
    // POST로만 검색되는 게시판(세종식)
    const u = new URL(searchUrl.replace('{kw}', enc('학교')));
    post = u.search.slice(1);
    const b = await fetchHtml(u.origin + u.pathname, post).catch(() => ({ html: '' }));
    items = parseList(b.html, `${u.origin}${u.pathname}?${post}`, '학교');
    mode = 'post';
  }
  if (!items.length) return null;
  // 엉뚱한 검색어로 목록이 거의 비어야 검색이 실제로 먹는 것
  const junk = mode === 'get'
    ? await fetchHtml(searchUrl.replace('{kw}', enc('쀍뷁쐟')))
    : await fetchHtml(new URL(searchUrl).origin + new URL(searchUrl).pathname, post.replace(enc('학교'), enc('쀍뷁쐟')));
  const junkRows = parseList(junk.html, junk.url, '').length;
  // 상단 고정 공지는 검색과 상관없이 늘 나오므로 일반 목록보다 확실히 적으면 검색이 되는 것으로 본다
  const plain = await fetchHtml(searchUrl.replace(/[?&][^?&]*\{kw\}.*$/, '')).catch(() => ({ html: '', url: searchUrl }));
  const plainRows = parseList(plain.html, plain.url, '').length;
  if (junkRows > 2 && junkRows >= plainRows * 0.6) return { ok: false, reason: `검색 무시됨(${junkRows}/${plainRows}행)` };
  if (mode === 'get') return { ok: true, url: searchUrl, sample: items[0].title };
  const u = new URL(searchUrl);
  return { ok: true, url: u.origin + u.pathname, post: u.search.slice(1), sample: items[0].title };
}

async function discover(office) {
  let home = await getPage(office.home);
  let cands = candidates(home.html, home.url);
  if (!cands.length) { // 메뉴를 자바스크립트로 그리는 홈페이지
    home = await render(office.home);
    cands = candidates(home.html, home.url);
  }
  const result = { ...office, boards: [], notes: [] };
  for (const cat of CATS) {
    const list = cands.filter((c) => c.board === cat.board).slice(0, 4);
    for (const c of list) {
      try {
        const boardUrl = await resolveBoard(c.url);
        if (!boardUrl) { result.notes.push(`${c.text}: 게시판 주소 못 찾음 ${c.url}`); continue; }
        const s = toSearch(boardUrl);
        const v = s ? await validate(s) : null;
        if (v?.ok) { result.boards.push({ board: cat.board, ...v }); break; }
        // 검색이 안 되면 최근 글 목록을 받아 제목으로 거르는 방식(목록 모드)이라도 쓴다
        const plain = await getPage(boardUrl);
        const rows = parseList(plain.html, plain.url, '').length;
        if (rows >= 5) { result.boards.push({ board: cat.board, ok: true, url: boardUrl, mode: 'list', rows }); break; }
        result.notes.push(`${c.text}: ${s ? (v ? v.reason : '검색 결과 없음') : '모르는 형식'}, 목록 ${rows}행 ${boardUrl}`);
      } catch (e) { result.notes.push(`${c.text}: ${e.message}`); }
    }
  }
  if (!cands.length) result.notes.push(`게시판 링크 없음 (홈 ${home.html.length}자, ${home.url})`);
  return result;
}

app.whenReady().then(async () => {
  session.defaultSession.setUserAgent(UA);
  const only = process.argv.find((a) => a.startsWith('--only='))?.slice(7).split(',');
  const todo = offices.filter((o) => !only || only.includes(o.name) || only.includes(o.agency) || only.includes(o.sido));
  const out = [];
  let i = 0;
  const worker = async () => {
    while (i < todo.length) {
      const o = todo[i++];
      const r = await discover(o).catch((e) => ({ ...o, boards: [], notes: [e.message] }));
      out.push(r);
      console.log(`${out.length}/${todo.length} ${r.agency}: ${r.boards.map((b) => b.board).join(',') || '없음'}${r.notes.length && r.boards.length < 2 ? '  | ' + r.notes.slice(0, 2).join(' / ') : ''}`);
    }
  };
  await Promise.all(Array.from({ length: 6 }, worker));
  const file = path.join(__dirname, only ? 'discovered-partial.json' : 'discovered.json');
  fs.writeFileSync(file, JSON.stringify(out, null, 1), 'utf8');
  app.quit();
});
app.on('window-all-closed', () => {});
