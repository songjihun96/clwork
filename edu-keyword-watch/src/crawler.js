// 게시판 검색 결과 페이지를 받아 키워드가 들어간 글의 제목·링크·날짜를 뽑는다.
const cheerio = require('cheerio');
const iconv = require('iconv-lite');

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
const DATE_RE = /(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})/;
const DATE_SHORT_RE = /(?:작성일|등록일|날짜)\s*:?\s*(\d{2})\.(\d{2})\.(\d{2})/; // 전북 "작성일 : 26.09.14"

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clean = (s) => (s || '').replace(/ /g, ' ').replace(/\s+/g, ' ').trim();
const squash = (s) => clean(s).replace(/\s/g, '').toLowerCase();

function encodeKeyword(kw, encoding) {
  if (!encoding || /utf-?8/i.test(encoding)) return encodeURIComponent(kw);
  return Array.from(iconv.encode(kw, encoding)).map((b) => '%' + b.toString(16).toUpperCase().padStart(2, '0')).join('');
}

function buildUrl(source, kw) {
  return source.url.replace(/\{kw\}/g, encodeKeyword(kw, source.encoding));
}

// 검색을 POST로만 받는 게시판(세종 등)은 source.post에 폼 본문을 적는다.
function buildPost(source, kw) {
  return source.post ? source.post.replace(/\{kw\}/g, encodeKeyword(kw, source.encoding)) : null;
}

function decodeBody(buf, contentType, forced) {
  let enc = forced;
  if (!enc) {
    const m = /charset=([\w-]+)/i.exec(contentType || '');
    enc = m ? m[1] : null;
  }
  if (!enc) {
    const head = buf.slice(0, 4096).toString('latin1');
    const m = /<meta[^>]+charset=["']?([\w-]+)/i.exec(head);
    enc = m ? m[1] : 'utf-8';
  }
  return iconv.encodingExists(enc) ? iconv.decode(buf, enc) : buf.toString('utf8');
}

// 브라우저 없이 받은 HTML이 리다이렉트·대기열 페이지뿐인지
function looksLikeStub(html) {
  return html.length < 6000 || /NetFunnel_Action|<meta[^>]+http-equiv=["']?refresh/i.test(html.slice(0, 8000));
}

function normDate(text) {
  const m = DATE_RE.exec(text || '') || DATE_SHORT_RE.exec(text || '');
  if (!m) return '';
  const y = m[1].length === 2 ? '20' + m[1] : m[1];
  return `${y}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`;
}

// goView('294', '106475', '0', null, 'W') → ['294', '106475', '0', 'null', 'W']
function jsArgs(onclick) {
  const m = /\(([^)]*)\)/.exec(onclick || '');
  if (!m) return [];
  return m[1].split(',').map((s) => s.trim().replace(/^['"]|['"]$/g, ''));
}

// 링크가 javascript 호출로만 되어 있는 게시판 유형별로 상세 주소를 만든다.
function resolveLink($a, pageUrl) {
  const href = ($a.attr('href') || '').trim();
  const page = new URL(pageUrl);
  if (href && !/^(#|javascript:)/i.test(href)) {
    try { return new URL(href, pageUrl).href; } catch { /* 아래로 */ }
  }
  const onclick = $a.attr('onclick') || '';
  const dataId = $a.attr('data-id') || ($a.attr('data-nm') === 'nttSn' ? $a.attr('data-param') : null);

  // 나이스 계열 CMS: /xx/na/ntt/selectNttList.do?mi=..&bbsId=..
  if (dataId && /selectNttList\.do/.test(page.pathname)) {
    const u = new URL(page.pathname.replace('selectNttList.do', 'selectNttInfo.do'), page.origin);
    u.searchParams.set('mi', page.searchParams.get('mi') || '');
    u.searchParams.set('bbsId', page.searchParams.get('bbsId') || '');
    u.searchParams.set('nttSn', dataId);
    return u.href;
  }
  const args = jsArgs(onclick);
  // 교육부·대전·충남: /boardCnts/list.do + goView(boardID, boardSeq, lev, ...)
  if (/goView/.test(onclick) && /\/boardCnts\//.test(page.pathname) && args.length >= 3) {
    const viewPath = page.pathname.replace(/list(Renew)?\.do$/, (m0, r) => `view${r || ''}.do`);
    const u = new URL(viewPath, page.origin);
    u.searchParams.set('boardID', args[0]);
    u.searchParams.set('boardSeq', args[1]);
    u.searchParams.set('lev', args[2] || '0');
    u.searchParams.set('statusYN', args[4] || 'W');
    for (const k of ['m', 's']) if (page.searchParams.get(k)) u.searchParams.set(k, page.searchParams.get(k));
    u.searchParams.set('opType', 'N');
    return u.href;
  }
  // 강원: /xx/bbs/list.do?key=.. + goView(bbsSn, 'N')
  if (/goView/.test(onclick) && /\/bbs\/list\.do$/.test(page.pathname) && args.length >= 1) {
    const u = new URL(page.pathname.replace(/list\.do$/, 'view.do'), page.origin);
    u.searchParams.set('key', page.searchParams.get('key') || '');
    u.searchParams.set('bbsSn', args[0]);
    return u.href;
  }
  // 서울·울산·경남: opView('문서번호') 형태
  if (/opView/.test(onclick) && /BD_selectBbsList\.do/.test(page.pathname) && args.length >= 1) {
    const u = new URL(page.pathname.replace('BD_selectBbsList.do', 'BD_selectBbs.do'), page.origin);
    u.searchParams.set('q_bbsSn', page.searchParams.get('q_bbsSn') || '');
    u.searchParams.set('q_bbsDocNo', args[0]);
    return u.href;
  }
  return null; // 상세 주소를 알 수 없으면 검색 결과 페이지로 대신한다
}

// 사이트가 두 번 인코딩해 "&lsquo" 같은 글자가 그대로 보이는 제목 정리
const ENTITIES = { lsquo: '‘', rsquo: '’', ldquo: '“', rdquo: '”', middot: '·', quot: '"', amp: '&', lt: '<', gt: '>', nbsp: ' ', hellip: '…' };
function tidyTitle(s) {
  return clean(String(s || '').replace(/&(lsquo|rsquo|ldquo|rdquo|middot|quot|amp|lt|gt|nbsp|hellip);?/g, (_, e) => ENTITIES[e]))
    .replace(/^(20\d{2})\.\s*\d{1,2}\.\s*\d{1,2}\.?\s*([월화수목금토일]\.?\s*)?/, '') // 앞에 붙은 날짜 "2026. 07. 09. 목."
    .replace(/\s+\d{4}\.\d{1,2}\.\d{1,2}\.?(\s+[\d,]+)?\s*$/, '') // 뒤에 붙은 날짜·조회수 "제목 2026.07.07 861"
    .replace(/^(새글|new|공지)\s+/i, '')
    .replace(/\s+(새로운\s*글|새\s*글|new)$/i, ''); // 제목 뒤 "새 글" 표시
}

function pickTitle($, $a, kw) {
  const has = (s) => squash(s).includes(kw);
  const attr = tidyTitle(($a.attr('title') || '').replace(/\s*\(?(새\s*창|새창열림|새창으로 열림|바로가기)[^)]*\)?\s*$/, ''));
  // 제목과 요약이 한 링크 안에 같이 있는 게시판: 제목 요소만 고른다
  const $child = $a.find('strong, dt, h3, h4, h5, [class*="tit"], [class*="subject"]').first();
  const child = $child.length ? tidyTitle($child.text()) : '';
  if (child && has(child) && !(child.endsWith('...') && attr.length > child.length - 3)) return child;
  if (attr && has(attr) && !/새\s*창/.test(attr)) return attr;
  return tidyTitle($a.text()) || attr;
}

function parseList(html, pageUrl, keyword) {
  const $ = cheerio.load(html);
  // header·nav 태그는 본문 목록을 감싸는 사이트도 있어(전남 교육통) 메뉴 영역만 id·class로 뺀다
  $('footer, #gnb, .gnb, #header, #footer, .lnb, #lnb, .snb, script, style').remove();
  const kw = squash(keyword);
  const out = [];
  const seen = new Set();
  $('a').each((_, el) => {
    const $a = $(el);
    const href = $a.attr('href') || '';
    if (/download|fileDown|atchFile|\.hwp|\.pdf/i.test(href)) return;
    const title = pickTitle($, $a, kw);
    if (!title || title.length < 6 || !squash(title).includes(kw)) return;
    const $row = $a.closest('tr').length ? $a.closest('tr') : ($a.closest('li').length ? $a.closest('li') : $a);
    // 요약문 속 날짜("11월 19일 완공")를 작성일로 잡지 않도록 요약 요소를 빼고 먼저 찾는다
    const $bare = $row.clone();
    $bare.find('dd.txt, .txt, [class*="summary"], [class*="cont"], p').remove();
    const date = normDate(clean($bare.text())) || normDate(clean($row.text()) + ' ' + clean($a.text()));
    // 메뉴 링크 걸러내기: 날짜가 없고 표 안도 아니면 게시글이 아니다
    if (!date && !$a.closest('tbody').length) return;
    const link = resolveLink($a, pageUrl);
    const key = link || title;
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ title: title.slice(0, 200), link, date });
  });
  return out;
}

class Crawler {
  constructor({ net, renderHtml, delayMs = 400, concurrency = 8, log = () => {} }) {
    this.net = net;
    this.renderHtml = renderHtml;
    this.delayMs = delayMs;
    this.concurrency = concurrency;
    this.log = log;
    this.cancelled = false;
  }

  // 연결이 잠깐 끊기는 사이트가 있어 네트워크 오류면 2초 뒤 한 번 더 시도한다
  async fetchHtml(url, encoding, postBody) {
    try {
      return await this.fetchOnce(url, encoding, postBody);
    } catch (e) {
      if (this.cancelled) throw e;
      await sleep(2000);
      return this.fetchOnce(url, encoding, postBody);
    }
  }

  async fetchOnce(url, encoding, postBody) {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 25000);
    const headers = { 'User-Agent': UA, 'Accept-Language': 'ko-KR,ko;q=0.9' };
    if (postBody) headers['Content-Type'] = 'application/x-www-form-urlencoded';
    try {
      const res = await this.net.fetch(url, { method: postBody ? 'POST' : 'GET', body: postBody || undefined, headers, signal: ctrl.signal, redirect: 'follow' });
      const buf = Buffer.from(await res.arrayBuffer());
      return { html: decodeBody(buf, res.headers.get('content-type'), encoding), url: res.url || url, status: res.status };
    } finally {
      clearTimeout(t);
    }
  }

  // 검색어 하나로 게시판을 받아 온다. kw가 null이면 검색 없이 최근 목록.
  async fetchPage(source, kw) {
    const url = kw == null ? source.url : buildUrl(source, kw);
    const body = kw == null ? (source.post || null) : buildPost(source, kw);
    // POST 검색은 응답 주소에 mi·bbsId가 없으니 본문을 붙여 상세 링크를 만든다
    const base = body ? `${url}${url.includes('?') ? '&' : '?'}${body}` : null;
    try {
      const page = await this.fetchHtml(url, source.encoding, body);
      return { html: page.html, base: base || page.url, url };
    } catch (e) {
      return { html: '', base: base || url, url, error: e.message };
    }
  }

  async renderIfNeeded(source, page, hasRows) {
    if (source.post || hasRows || !(source.render || !page.html || looksLikeStub(page.html))) return page;
    const r = await this.renderHtml(page.url);
    return { html: r.html, base: r.url || page.url, url: page.url };
  }

  // 게시판 사이트 검색으로 찾기(기본)
  async searchOne(source, kw) {
    let page = await this.fetchPage(source, kw);
    const parse = (p) => (source.trust ? parseList(p.html, p.base, '') : parseList(p.html, p.base, kw));
    let items = parse(page);
    page = await this.renderIfNeeded(source, page, items.length);
    if (!items.length) items = parse(page);
    if (page.error && !items.length) throw new Error(page.error);
    // trust: 사이트가 본문까지 검색해 준 결과라 제목에 키워드가 없어도 받는다(전남 교육통)
    return items.map((it) => ({ ...it, link: it.link || page.url, where: source.trust && !squash(it.title).includes(squash(kw)) ? '본문' : '제목', listUrl: page.url }));
  }

  // 검색이 안 되는 게시판: 최근 목록을 한 번 받아 키워드마다 제목으로 거른다
  async listOnce(source, keywords) {
    if (source.json) return this.jsonOnce(source, keywords);
    let page = await this.fetchPage(source, null);
    page = await this.renderIfNeeded(source, page, parseList(page.html, page.base, '').length);
    if (page.error) throw new Error(page.error);
    return keywords.flatMap((kw) => parseList(page.html, page.base, kw)
      .map((it) => ({ ...it, link: it.link || page.url, keyword: kw, where: '제목', listUrl: page.url })));
  }

  // 목록을 JSON으로 주는 게시판(대전 지원청 등): { list, title, date, link: '...{필드}...' }
  async jsonOnce(source, keywords) {
    const page = await this.fetchPage(source, null);
    if (page.error) throw new Error(page.error);
    const j = source.json;
    const rows = (JSON.parse(page.html)[j.list] || []).map((r) => ({
      title: clean(r[j.title]),
      date: normDate(String(r[j.date] || '')),
      link: j.link.replace(/\{(\w+)\}/g, (_, k) => encodeURIComponent(r[k] ?? '')),
    }));
    return keywords.flatMap((kw) => rows.filter((r) => squash(r.title).includes(squash(kw)))
      .map((r) => ({ ...r, keyword: kw, where: '제목', listUrl: j.page || source.url })));
  }

  async runSource(src, keywords) {
    const meta = { sourceId: src.id, agency: src.agency, board: src.board, group: src.group, sido: src.sido };
    const listMode = !/\{kw\}/.test(src.url + (src.post || ''));
    if (listMode) return (await this.listOnce(src, keywords)).map((it) => ({ ...it, ...meta }));
    const out = [];
    for (const kw of keywords) {
      if (this.cancelled) break;
      out.push(...(await this.searchOne(src, kw)).map((it) => ({ ...it, ...meta, keyword: kw })));
      await sleep(this.delayMs);
    }
    return out;
  }

  // 같은 서버에는 한 번에 한 요청만 가도록 호스트별로 묶어 돌린다
  async run(sources, keywords, onProgress) {
    this.cancelled = false;
    const results = [];
    const errors = [];
    const queue = groupByHost(sources);
    let done = 0;
    const worker = async () => {
      while (queue.length && !this.cancelled) {
        const group = queue.shift();
        for (const src of group) {
          if (this.cancelled) break;
          let count = 0;
          try {
            const items = await this.runSource(src, keywords);
            count = items.length;
            results.push(...items);
          } catch (e) {
            errors.push({ sourceId: src.id, agency: src.agency, board: src.board, keyword: '', error: e.message });
          }
          done += 1;
          onProgress?.({ done, total: sources.length, source: src, count });
          await sleep(this.delayMs);
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(this.concurrency, queue.length) }, worker));
    return { results, errors, cancelled: this.cancelled };
  }

  cancel() { this.cancelled = true; }
}

// 같은 서버에는 한 번에 한 요청만 가도록 호스트별로 묶는다(게시판 많은 호스트부터)
function groupByHost(sources) {
  const groups = new Map();
  for (const s of sources) {
    let host = '';
    try { host = new URL(s.url).hostname; } catch { /* 잘못된 주소는 한 묶음 */ }
    if (!groups.has(host)) groups.set(host, []);
    groups.get(host).push(s);
  }
  return Array.from(groups.values()).sort((a, b) => b.length - a.length);
}

module.exports = { Crawler, parseList, buildUrl, buildPost, groupByHost, looksLikeStub, clean, squash, normDate, decodeBody, UA };
