// 받은 메일 HTML 정리: 스크립트·폼·외부 실행 요소 제거, 외부 이미지는 기본 차단
const sanitizeHtml = require('sanitize-html');

const ALLOWED_TAGS = sanitizeHtml.defaults.allowedTags.concat([
  'img', 'font', 'center', 'span', 'div', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th',
  'colgroup', 'col', 'caption', 'u', 's', 'strike', 'sub', 'sup', 'hr', 'br', 'small', 'big', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
]);

function clean(html, { showImages = false } = {}) {
  let blocked = 0;
  const out = sanitizeHtml(html || '', {
    allowedTags: ALLOWED_TAGS,
    allowedAttributes: {
      '*': ['style', 'align', 'valign', 'width', 'height', 'bgcolor', 'color', 'border', 'cellpadding', 'cellspacing', 'dir', 'title', 'class', 'colspan', 'rowspan'],
      a: ['href', 'name', 'target', 'rel', 'title', 'style'],
      img: ['src', 'alt', 'width', 'height', 'style', 'title', 'data-blocked-src'],
      font: ['face', 'size', 'color', 'style'],
    },
    allowedSchemes: ['http', 'https', 'mailto', 'tel'],
    allowedSchemesByTag: { img: ['http', 'https', 'data'] },
    allowProtocolRelative: false,
    disallowedTagsMode: 'discard',
    nonTextTags: ['style', 'script', 'textarea', 'option', 'noscript', 'title', 'head'],
    transformTags: {
      a: (tagName, attribs) => ({ tagName, attribs: { ...attribs, target: '_blank', rel: 'noopener noreferrer' } }),
      img: (tagName, attribs) => {
        const src = attribs.src || '';
        if (/^data:image\//i.test(src) || showImages) return { tagName, attribs };
        if (/^https?:/i.test(src)) {
          blocked++;
          const { src: _s, ...rest } = attribs;
          return { tagName, attribs: { ...rest, 'data-blocked-src': src, alt: attribs.alt || '' } };
        }
        return { tagName, attribs };
      },
    },
    // style 속성 안의 url(...) 로 외부 요청이 나가지 않게
    allowedStyles: undefined,
  });
  let cssBlocked = 0;
  const noRemoteCss = showImages ? out : out.replace(/url\s*\(\s*(['"]|&quot;|&#39;)?\s*https?:[^)]*\)/gi, () => { cssBlocked++; return 'none'; });
  // 실제로 막힌 개수는 결과물 기준으로 센다
  blocked = (noRemoteCss.match(/data-blocked-src=/g) || []).length + cssBlocked;
  return { html: noRemoteCss, blocked };
}

function escapeHtml(s) {
  return String(s || '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function textToHtml(text) {
  const esc = escapeHtml(text);
  const linked = esc.replace(/\bhttps?:\/\/[^\s<]+/g, (u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`);
  return `<div style="white-space:pre-wrap;word-break:break-word;font-family:inherit">${linked}</div>`;
}

module.exports = { clean, escapeHtml, textToHtml };
