// 선택한 글 하나를 폴더로 만든다: 원문·첨부파일·첨부 글자 → 관련 자료와 함께 AI로 가공글 초안 → DOCX·MD
const fs = require('fs');
const path = require('path');
const { Document, Packer, Paragraph, TextRun, HeadingLevel } = require('docx');
const { postBody, pageLines, attachments } = require('./deep');
const { extractText, kindOf } = require('./extract');
const { squash, UA } = require('./crawler');
const { writeArticle, DEFAULT_GUIDE, FORMAT } = require('./writer');

const MAX_FILE = 50 * 1024 * 1024;
const MAX_FILES = 15;
const MAX_TEXT_PER_FILE = 150000; // 글자. 이보다 긴 첨부는 앞부분만 AI에 넘기고 작업메모에 적는다
const EXT_BY_KIND = { hwp: 'hwp', pdf: 'pdf', zip: 'zip' };

const safeName = (s, max = 60) => String(s || '').replace(/[\\/:*?"<>|\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, max).replace(/[. ]+$/, '') || '제목없음';

function uniquePath(dir, name) {
  const ext = path.extname(name);
  const base = name.slice(0, name.length - ext.length);
  let p = path.join(dir, name);
  for (let i = 2; fs.existsSync(p); i += 1) p = path.join(dir, `${base} (${i})${ext}`);
  return p;
}

// Content-Disposition 파일명: filename*=UTF-8''… 우선, 아니면 filename="…"(UTF-8 바이트가 latin1로 온 경우 복원)
function headerFileName(cd) {
  if (!cd) return null;
  const star = /filename\*\s*=\s*([^']*)''([^;]+)/i.exec(cd);
  if (star) { try { return decodeURIComponent(star[2].trim()); } catch { /* 아래 */ } }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(cd);
  if (!plain) return null;
  let n = plain[1].trim();
  // URL 인코딩된 이름(교육부 등)은 띄어쓰기가 +로 온다
  try { if (/%[0-9a-f]{2}/i.test(n)) n = decodeURIComponent(n.replace(/\+/g, ' ')); } catch { /* 그대로 */ }
  if (/[\u0080-ÿ]/.test(n)) n = Buffer.from(n, 'latin1').toString('utf8');
  return n;
}

// 제목 두 글자 묶음이 얼마나 겹치는지로 관련 글을 고른다(다른 기관 글 우선)
function bigrams(s) {
  const t = squash(s).replace(/[^가-힣a-z0-9]/g, '');
  const out = new Set();
  for (let i = 0; i < t.length - 1; i += 1) out.add(t.slice(i, i + 2));
  return out;
}
function relatedItems(item, allItems, limit = 12) {
  const a = bigrams(item.title);
  return allItems
    .filter((o) => o.id !== item.id)
    .map((o) => {
      const b = bigrams(o.title);
      let inter = 0;
      for (const g of a) if (b.has(g)) inter += 1;
      const kw = (o.keywords || []).some((k) => (item.keywords || []).includes(k)) ? 0.05 : 0;
      return { o, score: inter / Math.max(1, a.size + b.size - inter) + kw + (o.agency !== item.agency ? 0.02 : 0) };
    })
    .filter((x) => x.score > 0.12)
    .sort((x, y) => y.score - x.score)
    .slice(0, limit)
    .map((x) => x.o);
}

// 마크다운 초안 → DOCX (제목·소제목·목록·굵게 정도만)
function markdownToDocx(md) {
  const runs = (line) => line.split(/(\*\*[^*]+\*\*)/).filter(Boolean)
    .map((part) => (part.startsWith('**') ? new TextRun({ text: part.slice(2, -2), bold: true }) : new TextRun(part)));
  const children = [];
  for (const raw of md.split(/\r?\n/)) {
    const line = raw.trimEnd();
    if (!line.trim() || /^-{3,}$/.test(line.trim())) { children.push(new Paragraph('')); continue; }
    let m;
    if ((m = /^#\s+(.*)/.exec(line))) children.push(new Paragraph({ heading: HeadingLevel.TITLE, children: runs(m[1]) }));
    else if ((m = /^###\s+(.*)/.exec(line))) children.push(new Paragraph({ heading: HeadingLevel.HEADING_3, children: runs(m[1]) }));
    else if ((m = /^##\s+(.*)/.exec(line))) children.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: runs(m[1]) }));
    else if ((m = /^\s*[-*]\s+(.*)/.exec(line))) children.push(new Paragraph({ bullet: { level: 0 }, children: runs(m[1]) }));
    else children.push(new Paragraph({ children: runs(line) }));
  }
  const doc = new Document({
    styles: { default: { document: { run: { font: '맑은 고딕', size: 22 } } } },
    sections: [{ children }],
  });
  return Packer.toBuffer(doc);
}

class ArticleMaker {
  constructor({ net, fetchText, settings, keys, items, outDir, onStep, writer }) {
    this.write = writer || writeArticle; // 시험할 때 AI 대신 끼울 수 있게
    this.net = net;
    this.fetchText = fetchText; // (url, post?) => { html, base, url }
    this.settings = settings; // writer 설정
    this.keys = keys; // { gemini, claude }
    this.items = items; // 모아 둔 전체 글(관련 자료 찾기용)
    this.outDir = outDir;
    this.onStep = onStep || (() => {});
    this.abort = new AbortController();
  }

  cancel() { this.abort.abort(); }

  async download(urls, referer) {
    for (const url of urls) {
      try {
        const res = await this.net.fetch(url, { headers: { 'User-Agent': UA, Referer: referer }, signal: this.abort.signal });
        if (!res.ok || Number(res.headers.get('content-length') || 0) > MAX_FILE) continue;
        const buf = Buffer.from(await res.arrayBuffer());
        if (buf.length > MAX_FILE || /^\s*<(!doctype|html)/i.test(buf.slice(0, 200).toString('latin1'))) continue; // 오류 페이지
        return { buf, headerName: headerFileName(res.headers.get('content-disposition')) };
      } catch { /* 다음 주소 */ }
    }
    return null;
  }

  async make(item) {
    const step = (s, extra = {}) => this.onStep({ id: item.id, step: s, ...extra });
    const folder = path.join(this.outDir, safeName(`${item.date || '날짜없음'}_${item.agency}_${item.title}`, 90));
    fs.mkdirSync(folder, { recursive: true });
    const memo = [];

    // 1) 원문
    step('원문 받는 중');
    const detail = await this.fetchText(item.link, null);
    let listLines = [];
    try { listLines = pageLines((await this.fetchText(item.listUrl || item.link, null)).html); } catch { /* 목록 없이 진행 */ }
    const body = postBody(detail.html, listLines).trim();
    fs.writeFileSync(path.join(folder, '원문페이지.html'), detail.html, 'utf8');
    const header = [`제목: ${item.title}`, `기관: ${item.agency} / ${item.board}`, `날짜: ${item.date || ''}`, `주소: ${item.link}`, `모은 날: ${new Date().toISOString().slice(0, 10)}`].join('\n');
    fs.writeFileSync(path.join(folder, '원문.txt'), `${header}\n\n${body}\n`, 'utf8');
    if (body.length < 50) memo.push('- 원문 본문을 거의 읽지 못했습니다(이미지 본문이거나 화면을 스크립트로 그리는 게시판). 원문페이지.html과 첨부를 확인하세요.');

    // 2) 첨부파일
    const files = attachments(detail.html, detail.base, { all: true, max: MAX_FILES });
    const attDir = path.join(folder, '첨부파일');
    const txtDir = path.join(folder, '첨부파일_텍스트');
    const docs = [];
    for (let i = 0; i < files.length; i += 1) {
      if (this.abort.signal.aborted) throw new Error('중지됨');
      const f = files[i];
      step(`첨부 받는 중 ${i + 1}/${files.length}`);
      const got = await this.download(f.urls, detail.base);
      if (!got) { memo.push(`- 첨부 "${f.name}"을(를) 내려받지 못했습니다.`); continue; }
      const kind = kindOf(got.buf);
      // 서버가 알려 주는 원래 파일명 → 링크 글자 → 첨부N 순
      const hasExt = (n) => /\.[a-z0-9]{2,5}$/i.test(n || '');
      let name = hasExt(got.headerName) ? got.headerName
        : hasExt(f.name) ? f.name : `${f.name || `첨부${i + 1}`}.${EXT_BY_KIND[kind] || 'bin'}`;
      name = safeName(name, 120);
      fs.mkdirSync(attDir, { recursive: true });
      const saved = uniquePath(attDir, name);
      fs.writeFileSync(saved, got.buf);
      const { text, error } = await extractText(got.buf);
      if (text && text.trim()) {
        fs.mkdirSync(txtDir, { recursive: true });
        fs.writeFileSync(uniquePath(txtDir, `${path.basename(saved)}.txt`), text, 'utf8');
        let t = text.replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
        if (t.length > MAX_TEXT_PER_FILE) {
          memo.push(`- 첨부 "${path.basename(saved)}"이(가) 길어서(${t.length.toLocaleString()}자) 앞 ${MAX_TEXT_PER_FILE.toLocaleString()}자만 AI에 넘겼습니다.`);
          t = t.slice(0, MAX_TEXT_PER_FILE);
        }
        docs.push({ name: path.basename(saved), text: t });
      } else if (kind) {
        memo.push(`- 첨부 "${path.basename(saved)}"에서 글자를 읽지 못했습니다${error ? `(${error})` : ''}. 스캔 이미지나 배포용 문서일 수 있습니다.`);
      }
    }

    // 3) 관련 자료(이 앱이 모은 다른 글)
    const related = relatedItems(item, this.items);

    // 4) AI 초안
    const w = this.settings;
    const provider = w.provider === 'claude' ? 'claude' : 'gemini';
    step(`${provider === 'claude' ? 'Claude' : 'Gemini'}로 글 쓰는 중`);
    const system = `${(w.guide || DEFAULT_GUIDE).trim()}\n\n${FORMAT}`;
    const user = [
      '## 원문 정보', header, '', '## 원문 본문', body || '(본문을 읽지 못함 — 첨부 자료를 중심으로 쓸 것)', '',
      ...docs.flatMap((d) => [`## 첨부파일: ${d.name}`, d.text, '']),
      '## 관련 자료 (이 앱이 모은 다른 글. 제목·날짜·기관만 있음)',
      related.length ? related.map((r) => `- ${r.date || ''} ${r.agency} ${r.board}: ${r.title} (${r.link})`).join('\n') : '- 없음',
      '', w.webSearch ? '필요하면 웹 검색으로 정책 배경이나 다른 지역 사례를 찾아 보태되, 출처를 참고한 자료에 적어라.' : '웹 검색은 쓰지 않는다. 받은 자료만으로 쓴다.',
      '위 자료로 가공 기사 초안을 써라.',
    ].join('\n');
    const result = await this.write({
      provider,
      apiKey: provider === 'claude' ? this.keys.claude : this.keys.gemini,
      model: provider === 'claude' ? w.claudeModel : w.geminiModel,
      webSearch: !!w.webSearch,
      system,
      user,
      signal: this.abort.signal,
      // 숫자는 지금까지 쓴 글자 수, 문자열은 한도 대기 등 상태 안내
      onText: (n) => step(typeof n === 'string' ? n : `${provider === 'claude' ? 'Claude' : 'Gemini'}로 글 쓰는 중 (${n.toLocaleString()}자)`),
    });

    // 5) 저장
    step('저장 중');
    let draft = result.text.trim();
    if (result.sources.length) draft += `\n\n### 웹 검색 출처\n${result.sources.map((s) => `- ${s.title}: ${s.url}`).join('\n')}`;
    fs.writeFileSync(path.join(folder, '가공글_초안.md'), `${draft}\n`, 'utf8');
    fs.writeFileSync(path.join(folder, '가공글_초안.docx'), await markdownToDocx(draft));
    if (result.note) memo.push(`- ${result.note}`);
    const usage = result.usage ? JSON.stringify(result.usage) : '';
    fs.writeFileSync(path.join(folder, '작업메모.md'), [
      `# 작업메모 — ${item.title}`, '',
      `- 만든 날: ${new Date().toLocaleString('ko-KR')}`,
      `- AI: ${provider === 'claude' ? 'Claude' : 'Gemini'} (${result.model || ''}), 웹 검색 ${result.webSearch ? '사용' : '안 씀'}`,
      usage ? `- 사용량: ${usage}` : '',
      `- 원문: ${item.link}`,
      `- 첨부 ${files.length}개 중 글자를 읽은 것 ${docs.length}개`,
      '', '## 주의', memo.length ? memo.join('\n') : '- 없음',
      '', '## AI에 함께 준 관련 자료', related.length ? related.map((r) => `- ${r.date || ''} ${r.agency} ${r.board}: ${r.title}\n  ${r.link}`).join('\n') : '- 없음',
      '', '## 웹 검색 출처', result.sources.length ? result.sources.map((s) => `- ${s.title}\n  ${s.url}`).join('\n') : '- 없음',
      '', '---', '초안의 [확인 필요] 표시와 "확인이 필요한 부분" 목록을 먼저 확인하세요. AI가 쓴 글이라 사실과 다른 내용이 있을 수 있습니다.',
    ].filter((l) => l !== '').join('\n').replace(/\n(## |---)/g, '\n\n$1') + '\n', 'utf8');
    fs.writeFileSync(path.join(folder, '자료.json'), JSON.stringify({ item, related: related.map((r) => r.id), files: files.map((f) => f.name), provider, model: result.model, usage: result.usage }, null, 2), 'utf8');
    step('완료', { folder });
    return folder;
  }
}

module.exports = { ArticleMaker, relatedItems, markdownToDocx, headerFileName };
