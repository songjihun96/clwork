// 서버 API 호출. 로그인은 httpOnly 쿠키, 변경 요청에는 CSRF 헤더(쿠키와 같은 값)를 붙인다.

export class ApiError extends Error {
  status: number
  code?: string
  data?: any
  constructor(status: number, message: string, code?: string, data?: any) {
    super(message)
    this.status = status
    this.code = code
    this.data = data
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)ac_csrf=([^;]+)/)
  return m ? decodeURIComponent(m[1]) : ''
}

export async function ensureCsrf(): Promise<void> {
  if (!csrfToken()) await fetch('/api/auth/csrf', { credentials: 'same-origin' })
}

async function parseError(res: Response): Promise<ApiError> {
  let body: any = null
  try {
    body = await res.json()
  } catch {
    /* 본문 없음 */
  }
  const d = body?.detail
  if (d && typeof d === 'object') return new ApiError(res.status, d.message || '요청을 처리하지 못했습니다.', d.code, d)
  const msg = typeof d === 'string' ? d : res.status === 0 ? '서버에 연결할 수 없습니다.' : `요청을 처리하지 못했습니다. (${res.status})`
  return new ApiError(res.status, msg)
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any; form?: FormData; signal?: AbortSignal } = {}): Promise<T> {
  const method = opts.method || (opts.body || opts.form ? 'POST' : 'GET')
  const headers: Record<string, string> = {}
  if (method !== 'GET') {
    await ensureCsrf()
    headers['X-CSRF-Token'] = csrfToken()
  }
  let body: BodyInit | undefined
  if (opts.form) body = opts.form
  else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.body)
  }
  let res: Response
  try {
    res = await fetch(path, { method, headers, body, credentials: 'same-origin', signal: opts.signal })
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e
    throw new ApiError(0, '서버에 연결할 수 없습니다. 네트워크를 확인하세요.', 'network')
  }
  if (res.status === 401 && !path.startsWith('/api/auth/')) {
    window.dispatchEvent(new CustomEvent('auth:expired'))
  }
  if (!res.ok) throw await parseError(res)
  if (res.status === 204) return undefined as T
  return res.json()
}

export const get = <T = any>(p: string) => api<T>(p)
export const post = <T = any>(p: string, body: any = {}) => api<T>(p, { method: 'POST', body })
export const patch = <T = any>(p: string, body: any) => api<T>(p, { method: 'PATCH', body })
export const put = <T = any>(p: string, body: any) => api<T>(p, { method: 'PUT', body })
export const del = <T = any>(p: string) => api<T>(p, { method: 'DELETE' })

/** Server-Sent Events 를 POST 로 받는다(AI 답변 스트리밍). */
export async function streamPost(
  path: string,
  body: any,
  onEvent: (event: string, data: any) => void,
  signal?: AbortSignal,
): Promise<void> {
  await ensureCsrf()
  let res: Response
  try {
    res = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken(), Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      credentials: 'same-origin',
      signal,
    })
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e
    throw new ApiError(0, '서버에 연결할 수 없습니다.', 'network')
  }
  if (!res.ok) throw await parseError(res)
  const reader = res.body!.getReader()
  const dec = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const block = buf.slice(0, i)
      buf = buf.slice(i + 2)
      let ev = 'message'
      let data = ''
      for (const line of block.split('\n')) {
        if (line.startsWith('event: ')) ev = line.slice(7)
        else if (line.startsWith('data: ')) data += line.slice(6)
      }
      if (data) onEvent(ev, JSON.parse(data))
    }
  }
}
