// 첨부파일(HWP·HWPX·PDF·DOCX·XLSX)에서 글자만 뽑는다. 형식은 확장자가 아니라 파일 앞부분으로 판단한다.
const path = require('path');
const zlib = require('zlib');
const CFB = require('cfb');
const { unzipSync, strFromU8 } = require('fflate');

const xmlText = (xml) => xml
  .replace(/<\/(hp:p|w:p|a:p|si|row)>/g, '\n')
  .replace(/<[^>]+>/g, ' ')
  .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").replace(/&amp;/g, '&');

// HWP 5.0: OLE 파일 안 BodyText/SectionN 스트림의 문단 글자 레코드(태그 67)를 읽는다
function hwpText(buf) {
  const cfb = CFB.read(buf, { type: 'buffer' });
  const header = CFB.find(cfb, 'FileHeader');
  if (!header) return '';
  const flags = Buffer.from(header.content).readUInt32LE(36);
  const compressed = (flags & 1) !== 0;
  if (flags & 2) return ''; // 암호 걸린 문서
  // 배포용 문서는 본문이 암호화되어 있어 읽지 못한다(ViewText). 미리보기 글자로 대신한다.
  const sections = cfb.FullPaths
    .map((p, i) => ({ p, e: cfb.FileIndex[i] }))
    .filter(({ p }) => /\/BodyText\/Section\d+$/.test(p))
    .sort((a, b) => Number(a.p.match(/(\d+)$/)[1]) - Number(b.p.match(/(\d+)$/)[1]));
  let out = '';
  for (const { e } of sections) {
    let data = Buffer.from(e.content);
    if (compressed) {
      try { data = zlib.inflateRawSync(data); } catch { continue; }
    }
    let off = 0;
    while (off + 4 <= data.length) {
      const h = data.readUInt32LE(off);
      off += 4;
      const tag = h & 0x3ff;
      let size = (h >>> 20) & 0xfff;
      if (size === 0xfff) { size = data.readUInt32LE(off); off += 4; }
      if (tag === 67) out += paraText(data.subarray(off, off + size)) + '\n';
      off += size;
    }
  }
  if (!out.trim()) {
    const prv = CFB.find(cfb, 'PrvText');
    if (prv) out = Buffer.from(prv.content).toString('utf16le');
  }
  return out;
}

// 문단 글자: UTF-16LE, 제어문자 중 일부는 뒤 7글자(14바이트)를 더 차지한다
function paraText(b) {
  let s = '';
  for (let i = 0; i + 1 < b.length; i += 2) {
    const c = b.readUInt16LE(i);
    if (c >= 32) { s += String.fromCharCode(c); continue; }
    if (c === 0 || c === 10 || c === 13 || c >= 24) { if (c === 10 || c === 13) s += '\n'; continue; } // 1글자짜리 제어문자
    if (c === 9) s += '\t';
    i += 14; // 인라인·확장 제어문자는 8글자 분량
  }
  return s;
}

function zipText(buf) {
  const files = unzipSync(new Uint8Array(buf), {
    filter: (f) => /^(Contents\/section\d+\.xml|word\/document\.xml|xl\/sharedStrings\.xml|Preview\/PrvText\.txt)$/i.test(f.name),
  });
  const names = Object.keys(files).sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  const body = names.filter((n) => !/PrvText/i.test(n)).map((n) => xmlText(strFromU8(files[n]))).join('\n');
  if (body.trim()) return body;
  const prv = names.find((n) => /PrvText/i.test(n));
  return prv ? strFromU8(files[prv]) : '';
}

let pdfjs = null;
async function pdfText(buf, maxPages = 40) {
  if (!pdfjs) pdfjs = require('pdfjs-dist/legacy/build/pdf.js');
  // isEvalSupported:false — 악성 PDF 글꼴로 코드가 실행되는 취약점(CVE-2024-4367) 차단
  // 한글 PDF는 CID 글꼴 변환표(cmaps)가 있어야 글자가 제대로 나온다
  const pkg = path.dirname(require.resolve('pdfjs-dist/package.json'));
  const doc = await pdfjs.getDocument({
    data: new Uint8Array(buf), isEvalSupported: false, disableFontFace: true, useSystemFonts: false, verbosity: 0,
    cMapUrl: path.join(pkg, 'cmaps') + path.sep, cMapPacked: true, standardFontDataUrl: path.join(pkg, 'standard_fonts') + path.sep,
  }).promise;
  let out = '';
  try {
    for (let p = 1; p <= Math.min(doc.numPages, maxPages); p += 1) {
      const page = await doc.getPage(p);
      const tc = await page.getTextContent();
      out += tc.items.map((it) => it.str).join(' ') + '\n';
    }
  } finally {
    doc.destroy();
  }
  return out;
}

function kindOf(buf) {
  if (buf.length < 8) return null;
  if (buf.readUInt32BE(0) === 0xd0cf11e0) return 'hwp';
  if (buf[0] === 0x50 && buf[1] === 0x4b) return 'zip';
  if (buf.slice(0, 5).toString('latin1') === '%PDF-') return 'pdf';
  return null;
}

async function extractText(buf) {
  const kind = kindOf(buf);
  try {
    if (kind === 'hwp') return { kind, text: hwpText(buf) };
    if (kind === 'zip') return { kind, text: zipText(buf) };
    if (kind === 'pdf') return { kind, text: await pdfText(buf) };
  } catch (e) {
    return { kind, text: '', error: e.message };
  }
  return { kind: null, text: '' };
}

module.exports = { extractText, kindOf };
