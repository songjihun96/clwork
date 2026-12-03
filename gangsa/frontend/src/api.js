// API 부르기. 실패하면 서버가 준 한국어 메시지를 Error 로 던진다.
export class ApiError extends Error {
  constructor(msg, status, code) { super(msg); this.status = status; this.code = code }
}

async function req(method, url, body, isForm) {
  const opt = { method, credentials: 'same-origin', headers: {} }
  if (body !== undefined) {
    if (isForm) opt.body = body
    else { opt.body = JSON.stringify(body); opt.headers['Content-Type'] = 'application/json' }
  }
  let r
  try { r = await fetch(url, opt) } catch (e) { throw new ApiError('인터넷 연결을 확인해주세요', 0) }
  const ct = r.headers.get('content-type') || ''
  const data = ct.includes('application/json') ? await r.json().catch(() => ({})) : null
  if (!r.ok) {
    let msg = (data && data.detail) || `요청을 처리하지 못했어요 (${r.status})`
    if (typeof msg !== 'string') msg = '입력값을 확인해주세요'
    const [m, code] = msg.split('|')
    if (r.status === 401 && !url.startsWith('/api/auth/')) window.dispatchEvent(new Event('gs:logout'))
    throw new ApiError(m, r.status, code)
  }
  return data
}

export const api = {
  get: (u) => req('GET', u),
  post: (u, b = {}) => req('POST', u, b),
  put: (u, b = {}) => req('PUT', u, b),
  del: (u) => req('DELETE', u),
  form: (u, fd) => req('POST', u, fd, true),
}

export function qs(o) {
  const p = new URLSearchParams()
  Object.entries(o).forEach(([k, v]) => { if (v !== '' && v != null && v !== false) p.set(k, v) })
  const s = p.toString()
  return s ? '?' + s : ''
}

// 권한 확인된 짧은 링크를 받아서 연다(파일 주소를 화면에 오래 두지 않는다)
export async function openFile(linkUrl) {
  const w = window.open('', '_blank')
  try {
    const { url } = await api.get(linkUrl)
    if (w) w.location = url; else window.location = url
  } catch (e) { if (w) w.close(); throw e }
}
