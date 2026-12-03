// 학생 사이트 미리보기 Worker (Cloudflare R2 + Workers).
// 주소 <site_id>.<미리보기 도메인> 의 첫 칸으로 R2 의 site_id/ 폴더를 찾아 파일을 내준다.
// 규칙은 backend/app/preview_server.py 와 같다: _meta.json 의 현재 판·만료 시각, SPA 대체(index.html), 404.html.
// 학생 사이트는 운영 서비스와 다른 도메인에서, 사이트마다 다른 서브도메인(=다른 origin)으로 열린다.

const SITE_RE = /^[a-z0-9]{10,32}$/
const BASE_HEADERS = { 'X-Robots-Tag': 'noindex, nofollow', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff' }

function page(status, title, body) {
  const html = `<!doctype html><html lang=ko><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>${title}</title><body style="font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:90vh;color:#333"><div style="text-align:center"><h1 style="font-size:22px">${title}</h1><p>${body}</p></div></body></html>`
  return new Response(html, { status, headers: { ...BASE_HEADERS, 'Content-Type': 'text/html; charset=utf-8' } })
}

function normalize(pathname) {
  const out = []
  for (const part of decodeURIComponent(pathname).split('/')) {
    if (!part || part === '.') continue
    if (part === '..') out.pop()
    else out.push(part)
  }
  return out.join('/')
}

export default {
  async fetch(request, env) {
    if (request.method !== 'GET' && request.method !== 'HEAD') return new Response('Method Not Allowed', { status: 405 })
    const url = new URL(request.url)
    const site = url.hostname.split('.')[0].toLowerCase()
    if (!SITE_RE.test(site)) return page(404, '사이트를 찾을 수 없어요', '주소를 다시 확인해 주세요.')
    const metaObj = await env.BUCKET.get(`${site}/_meta.json`)
    if (!metaObj) return page(404, '사이트를 찾을 수 없어요', '삭제되었거나 아직 배포되지 않은 사이트예요.')
    const meta = await metaObj.json()
    if (new Date(meta.expires_at).getTime() <= Date.now()) return page(410, '보관 기간이 끝난 사이트예요', '임시 배포 기간이 지나 더 이상 볼 수 없어요. 선생님께 문의하세요.')
    const prefix = `${site}/v${parseInt(meta.version, 10)}/`
    const path = normalize(url.pathname)
    const candidates = path ? [path, `${path}/index.html`] : ['index.html']
    if (!/\.[A-Za-z0-9]+$/.test(path)) candidates.push('index.html')
    for (const c of candidates) {
      const obj = await env.BUCKET.get(prefix + c)
      if (obj) {
        const headers = new Headers(BASE_HEADERS)
        obj.writeHttpMetadata(headers)
        headers.set('ETag', obj.httpEtag)
        return new Response(request.method === 'HEAD' ? null : obj.body, { headers })
      }
    }
    const nf = await env.BUCKET.get(prefix + '404.html')
    if (nf) return new Response(nf.body, { status: 404, headers: { ...BASE_HEADERS, 'Content-Type': 'text/html; charset=utf-8' } })
    return page(404, '페이지를 찾을 수 없어요', '이 사이트에 해당 주소의 파일이 없어요.')
  },
}
