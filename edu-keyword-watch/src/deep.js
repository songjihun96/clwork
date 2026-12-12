// 본문·첨부파일 검사: 게시판 최근 글을 하나씩 열어 본문과 첨부파일(HWP·PDF 등) 속 글자에서 키워드를 찾는다.
// 한 번 본 글은 scanned 캐시에 남겨 다음 수집 때 다시 받지 않는다.
const cheerio = require('cheerio');
const { parseList, buildUrl, buildPost, groupByHost, squash, UA } = require('./crawler');
const { extractText } = require('./extract');

const MAX_FILE = 20 * 1024 * 1024;
const MAX_FILES_PER_POST = 4;
const MAX_POSTS_PER_BOARD = 25;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const BLOCK_END = /<(br|\/p|\/div|\/li|\/tr|\/td|\/th|\/h\d|\/dd|\/dt|\/span)[^>]*>/gi;
function pageLines(html) {
  const $ = cheerio.load(html.replace(BLOCK_END, '\n'));
  $('script, style, noscript').remove();
  return $('body').text().split('\n').map((l) => l.replace(/\s+/g, ' ').trim()).filter((l) => l.length > 1);
}

// 상세 페이지 글자 중 목록 페이지에도 있는 줄(메뉴·머리말·꼬리말)을 빼면 그 글만의 내용이 남는다
function postBody(detailHtml, listLines) {
  const common = new Set(listLines);
  const out = [];
  let skip = 0;
  for (const l of pageLines(detailHtml)) {
    // "이전글/다음글" 표시 뒤 두 줄은 다른 글의 제목·날짜다
    if (/^(이전\s*글|다음\s*글|이전|다음|윗글|아랫글|prev|next)\s*[:：]?/i.test(l) && l.length < 60) { skip = /^(이전\s*글|다음\s*글|이전|다음|윗글|아랫글|prev|next)\s*[:：]?$/i.test(l) ? 2 : 0; continue; }
    if (skip > 0) { skip -= 1; continue; }
    if (!common.has(l)) out.push(l);
  }
  return out.join('\n');
}

const FILE_RE = /download|filedown|nttFileDownload|ND_fileDownload|downFile|goFileDown|fileDownload|atchFile|getFile|file_down/i;
const EXT_RE = /\.(hwpx?|pdf|docx|xlsx)\b/i;

// all: 이미지·압축파일까지 전부(가공용 내려받기), 기본은 글자를 읽을 수 있는 문서만
function attachments(detailHtml, detailUrl, { all = false, max = MAX_FILES_PER_POST } = {}) {
  const $ = cheerio.load(detailHtml);
  const page = new URL(detailUrl);
  const out = [];
  const seen = new Set();
  $('a').each((_, el) => {
    const $a = $(el);
    const href = ($a.attr('href') || '').trim();
    const onclick = $a.attr('onclick') || '';
    const label = ($a.attr('title') || '').trim() || $a.text().replace(/\s+/g, ' ').trim();
    if (/바로\s*보기|미리\s*보기|preview|viewer/i.test(label + href + onclick)) return;
    const js = href.startsWith('javascript') ? href : onclick;
    let urls = [];
    if (href && !/^(#|javascript)/i.test(href) && FILE_RE.test(href)) {
      try { urls = [new URL(href, detailUrl).href]; } catch { return; }
    } else {
      const m = /goFileDown\(\s*['"]([^'"]+)['"]/.exec(js);
      if (!m) return;
      // 나이스 계열 CMS: 사이트마다 경로 앞부분이 달라 두 곳을 시도한다
      const prefix = page.pathname.includes('/na/ntt/') ? page.pathname.slice(0, page.pathname.indexOf('/na/ntt/') + 8) : '/';
      urls = [`${page.origin}${prefix}comm/nttFileDownload.do?fileKey=${m[1]}`, `${page.origin}/comm/nttFileDownload.do?fileKey=${m[1]}`];
    }
    // 링크 글자가 "다운로드"뿐인 게시판(교육부 등)은 같은 줄의 파일 이름을 쓴다
    let name = label;
    if (!EXT_RE.test(name)) {
      const ctx = $a.closest('li, tr, dd, p').text().replace(/\s+/g, ' ');
      const m = /([^\s/\\|]+(?:\s[^\s/\\|]+){0,8}?\.(?:hwpx?|pdf|docx|xlsx))\b/i.exec(ctx);
      if (m) name = m[1];
    }
    if (!all && !EXT_RE.test(name) && !EXT_RE.test(urls[0])) return; // 이미지·압축파일 등은 건너뜀
    if (seen.has(urls[0])) return;
    seen.add(urls[0]);
    out.push({ name: name.replace(/\s*\(\s*[\d.,]+\s*[kmg]?b?\s*\)\s*$/i, '').slice(0, 120), urls });
  });
  return out.slice(0, max);
}

class DeepScanner {
  constructor({ net, fetchText, delayMs = 400, cache, days = 7, log = () => {} }) {
    this.net = net;
    this.fetchText = fetchText; // (url, post?) => { html, base, url }
    this.delayMs = delayMs;
    this.cache = cache; // { [link]: { at } }
    this.days = days;
    this.log = log;
    this.cancelled = false;
    this.stats = { posts: 0, files: 0, bytes: 0 };
  }

  async download(urls, referer) {
    for (const url of urls) {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 40000);
      try {
        const res = await this.net.fetch(url, { headers: { 'User-Agent': UA, Referer: referer }, signal: ctrl.signal });
        const len = Number(res.headers.get('content-length') || 0);
        if (!res.ok || len > MAX_FILE) continue;
        const buf = Buffer.from(await res.arrayBuffer());
        if (buf.length > MAX_FILE || /^\s*</.test(buf.slice(0, 64).toString('latin1'))) continue; // 오류 페이지
        this.stats.files += 1;
        this.stats.bytes += buf.length;
        return buf;
      } catch { /* 다음 주소 */ } finally { clearTimeout(t); }
    }
    return null;
  }

  // 게시판 하나: 최근 글 목록 → 처음 보는 글만 열어 본문·첨부 확인
  async scanSource(src, keywords) {
    const listMode = !/\{kw\}/.test(src.url + (src.post || ''));
    if (src.json) return [];
    const url = listMode ? src.url : buildUrl(src, '');
    const post = listMode ? (src.post || null) : buildPost(src, '');
    const list = await this.fetchText(url, post);
    const since = new Date(Date.now() - this.days * 86400000).toISOString().slice(0, 10);
    const rows = parseList(list.html, list.base, '')
      .filter((r) => r.link && r.link !== url && !this.cache[r.link] && (!r.date || r.date >= since))
      .slice(0, MAX_POSTS_PER_BOARD);
    if (!rows.length) return [];
    const listLines = pageLines(list.html);
    const kws = keywords.map((k) => ({ k, s: squash(k) }));
    const found = [];
    for (const row of rows) {
      if (this.cancelled) break;
      try {
        const detail = await this.fetchText(row.link, null);
        this.stats.posts += 1;
        const hits = new Map(); // keyword → where[]
        const add = (k, w) => { if (!hits.has(k)) hits.set(k, new Set()); hits.get(k).add(w); };
        const body = squash(postBody(detail.html, listLines));
        for (const { k, s } of kws) if (body.includes(s)) add(k, '본문');
        for (const f of attachments(detail.html, detail.base)) {
          if (this.cancelled) break;
          for (const { k, s } of kws) if (squash(f.name).includes(s)) add(k, `첨부:${f.name}`);
          await sleep(this.delayMs);
          const buf = await this.download(f.urls, detail.base);
          if (!buf) continue;
          const { text } = await extractText(buf);
          const t = squash(text);
          for (const { k, s } of kws) if (t.includes(s)) add(k, `첨부:${f.name}`);
        }
        this.cache[row.link] = { at: new Date().toISOString().slice(0, 10) };
        for (const [k, where] of hits) found.push({ ...row, keyword: k, where: Array.from(where), listUrl: url });
      } catch (e) {
        this.log(`본문 확인 실패 ${row.link}: ${e.message}`);
      }
      await sleep(this.delayMs);
    }
    return found;
  }

  async run(sources, keywords, onProgress, concurrency = 8) {
    const queue = groupByHost(sources);
    const results = [];
    const errors = [];
    let done = 0;
    const worker = async () => {
      while (queue.length && !this.cancelled) {
        for (const src of queue.shift()) {
          if (this.cancelled) break;
          let found = [];
          try {
            found = await this.scanSource(src, keywords);
            const meta = { sourceId: src.id, agency: src.agency, board: src.board, group: src.group, sido: src.sido };
            results.push(...found.map((f) => ({ ...f, ...meta })));
          } catch (e) {
            errors.push({ sourceId: src.id, agency: src.agency, board: src.board, keyword: '본문·첨부', error: e.message });
          }
          done += 1;
          onProgress?.({ done, total: sources.length, source: src, count: found.length });
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(concurrency, queue.length) }, worker));
    return { results, errors };
  }

  cancel() { this.cancelled = true; }
}

module.exports = { DeepScanner, postBody, pageLines, attachments };
