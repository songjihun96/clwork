// 채팅으로 사이트 만들기: 왼쪽은 AI 채팅(children), 오른쪽은 지금 파일의 미리보기·코드와 배포 버튼.
// 미리보기는 sandbox iframe(srcdoc, allow-same-origin 없음)이라 학생 사이트 코드가 이 화면의 쿠키·데이터에 닿지 못한다.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, Code2, Copy, ExternalLink, Eye, RefreshCw, Rocket, Save, Trash2 } from 'lucide-react'
import { Alert, Badge, Tabs, useToast } from './ui'
import { ApiError, api, post } from '../lib/api'
import { statusKind } from './StudentProjects'

type Files = Record<string, string>

function dirname(p: string) {
  const i = p.lastIndexOf('/')
  return i < 0 ? '' : p.slice(0, i + 1)
}

// 페이지 기준 상대 경로 → 파일 경로(없으면 null). 외부 주소·절대 주소는 null.
export function resolvePath(page: string, href: string): string | null {
  if (!href || /^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith('//') || href.startsWith('#')) return null
  let h = href.split('#')[0].split('?')[0]
  if (!h) return null
  const parts = (h.startsWith('/') ? h.slice(1) : dirname(page) + h).split('/')
  const out: string[] = []
  for (const s of parts) {
    if (s === '' || s === '.') continue
    if (s === '..') out.pop()
    else out.push(s)
  }
  h = out.join('/')
  return h || 'index.html'
}

const NAV_SCRIPT = `<script>(function(){document.addEventListener('click',function(e){var a=e.target&&e.target.closest&&e.target.closest('a[href]');if(!a)return;var h=a.getAttribute('href')||'';if(/^[a-z][a-z0-9+.-]*:/i.test(h)||h.indexOf('//')===0||h.charAt(0)==='#')return;e.preventDefault();parent.postMessage({__siteNav:h},'*')},true)})();</script>`

// 여러 파일 사이트를 iframe srcdoc 한 장으로: CSS·JS 는 안에 넣고, SVG 는 data 주소로, 내부 링크는 부모에게 알려 페이지를 바꾼다.
export function buildDoc(files: Files, page: string): string {
  let html = files[page]
  if (html == null) return `<!doctype html><meta charset="utf-8"><body style="font-family:sans-serif;color:#667;padding:40px">${page} 파일이 아직 없어요.</body>`
  html = html.replace(/<link\b[^>]*?href=["']([^"']+)["'][^>]*>/gi, (m, href) => {
    const f = resolvePath(page, href)
    return f && /\.css$/i.test(f) && files[f] != null && /stylesheet/i.test(m) ? `<style>\n${files[f]}\n</style>` : m
  })
  html = html.replace(/<script\b([^>]*?)\bsrc=["']([^"']+)["']([^>]*)>\s*<\/script>/gi, (m, a, src, b) => {
    const f = resolvePath(page, src)
    return f && files[f] != null ? `<script${a}${b}>\n${files[f].replace(/<\/script/gi, '<\\/script')}\n</script>` : m
  })
  html = html.replace(/(<img\b[^>]*?\bsrc=["'])([^"']+\.svg)(["'])/gi, (m, a, src, b) => {
    const f = resolvePath(page, src)
    return f && files[f] != null ? `${a}data:image/svg+xml;charset=utf-8,${encodeURIComponent(files[f])}${b}` : m
  })
  return /<\/body>/i.test(html) ? html.replace(/<\/body>/i, NAV_SCRIPT + '</body>') : html + NAV_SCRIPT
}

export default function SiteBuilder({ project, files, setFiles, onClose, children }: { project: any; files: Files; setFiles: (f: Files) => void; onClose: () => void; children: ReactNode }) {
  const toast = useToast()
  const [view, setView] = useState<'preview' | 'code'>('preview')
  const [page, setPage] = useState('index.html')
  const [open, setOpen] = useState<string>('index.html')
  const [draft, setDraft] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<{ message: string; hint?: string; details?: string[] } | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const frameRef = useRef<HTMLIFrameElement>(null)
  const paths = Object.keys(files).sort((a, b) => (a === 'index.html' ? -1 : b === 'index.html' ? 1 : a.localeCompare(b)))
  const pages = paths.filter((p) => /\.html?$/i.test(p))
  const doc = useMemo(() => buildDoc(files, page), [files, page])

  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.source !== frameRef.current?.contentWindow || !e.data || typeof e.data.__siteNav !== 'string') return
      const f = resolvePath(page, e.data.__siteNav)
      if (f && files[f] != null) setPage(f)
      else toast(`'${e.data.__siteNav}' 페이지는 아직 없어요.`, true)
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [page, files, toast])
  useEffect(() => {
    if (files[page] == null) setPage(files['index.html'] != null ? 'index.html' : pages[0] || 'index.html')
    if (files[open] == null && paths.length) setOpen(paths[0])
  }, [files]) // eslint-disable-line react-hooks/exhaustive-deps

  const saveFile = async (path: string, content: string | null) => {
    try {
      const r = await api<{ files: Files }>(`/api/student/projects/${project.id}/site-files`, { method: 'PUT', body: { path, content } })
      setFiles(r.files)
      setDraft(null)
      toast(content == null ? `${path} 을(를) 지웠어요.` : `${path} 을(를) 저장했어요.`)
    } catch (e: any) {
      toast(e.message, true)
    }
  }
  const deploy = async () => {
    if (draft != null && !confirm('저장하지 않은 코드 수정이 있어요. 저장하지 않고 배포할까요?')) return
    setBusy(true)
    setErr(null)
    try {
      await post(`/api/student/projects/${project.id}/deploy-site`)
      toast('배포를 시작했어요. 끝나면 알려 드릴게요.')
    } catch (e: any) {
      if (e instanceof ApiError) setErr({ message: e.message, hint: e.data?.hint, details: e.data?.details })
      else setErr({ message: '배포하지 못했어요. 네트워크를 확인해 주세요.' })
    } finally {
      setBusy(false)
    }
  }
  const deploying = ['queued', 'deploying', 'validating'].includes(project.status)

  return (
    <div className="sb">
      <div className="sb-bar">
        <button className="btn btn-ghost btn-sm" onClick={onClose}>
          <ArrowLeft size={14} /> AI 대화로
        </button>
        <b className="ellipsis">{project.title}</b>
        <Badge kind={statusKind(project)}>
          {deploying && <span className="spinner" style={{ width: 10, height: 10 }} />} {project.status_label}
        </Badge>
        <span className="spacer" />
        {project.url && (
          <>
            <a className="btn btn-sm" href={project.url} target="_blank" rel="noopener noreferrer">
              <ExternalLink size={13} /> 내 사이트
            </a>
            <button className="btn btn-ghost btn-sm btn-icon" title="주소 복사" onClick={() => navigator.clipboard?.writeText(project.url).then(() => toast('주소를 복사했어요.'))}>
              <Copy size={13} />
            </button>
          </>
        )}
        <button className="btn btn-sm btn-primary" disabled={busy || deploying || files['index.html'] == null} onClick={deploy} title={files['index.html'] == null ? '먼저 AI 에게 사이트를 만들어 달라고 해 보세요' : undefined}>
          {project.version ? <RefreshCw size={13} /> : <Rocket size={13} />} {project.version ? '다시 배포하기' : '배포하기'}
        </button>
      </div>
      {err && (
        <div style={{ padding: '8px 12px 0' }}>
          <Alert kind="danger">
            <b>{err.message}</b>
            {err.hint && <div>{err.hint}</div>}
            {!!err.details?.length && <div className="mono tiny">{err.details.slice(0, 5).join(' · ')}</div>}
          </Alert>
        </div>
      )}
      <div className="sb-body">
        <div className="sb-chat">{children}</div>
        <div className="sb-preview">
          <div className="row" style={{ padding: '0 10px', gap: 6 }}>
            <Tabs
              tabs={[
                { id: 'preview', label: <span className="row" style={{ gap: 4 }}><Eye size={13} />미리보기</span> },
                { id: 'code', label: <span className="row" style={{ gap: 4 }}><Code2 size={13} />코드 {paths.length ? `(${paths.length})` : ''}</span> },
              ]}
              value={view}
              onChange={setView}
            />
            <span className="spacer" />
            {view === 'preview' && pages.length > 1 && (
              <select className="select" style={{ height: 28, width: 'auto' }} value={page} onChange={(e) => setPage(e.target.value)} aria-label="페이지">
                {pages.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            )}
            {view === 'preview' && (
              <button className="btn btn-ghost btn-sm btn-icon" title="새로고침" onClick={() => setReloadKey((k) => k + 1)}>
                <RefreshCw size={13} />
              </button>
            )}
          </div>
          {view === 'preview' ? (
            paths.length ? (
              <iframe key={reloadKey} ref={frameRef} title="사이트 미리보기" className="sb-frame" sandbox="allow-scripts allow-modals allow-forms" srcDoc={doc} />
            ) : (
              <div className="empty" style={{ paddingTop: 80 }}>
                <Eye size={26} />
                <div>
                  아직 만든 화면이 없어요.
                  <br />
                  왼쪽에 어떤 사이트를 만들고 싶은지 적어 보세요.
                </div>
              </div>
            )
          ) : paths.length ? (
            <div className="sb-code">
              <div className="sb-files">
                {paths.map((p) => (
                  <button key={p} className={`conv-item ${open === p ? 'active' : ''}`} onClick={() => (draft == null || confirm('저장하지 않은 수정을 버릴까요?')) && (setOpen(p), setDraft(null))}>
                    <span className="mono ellipsis" style={{ flex: 1, textAlign: 'left' }}>
                      {p}
                    </span>
                  </button>
                ))}
              </div>
              <div className="sb-editor">
                <textarea className="textarea mono" spellCheck={false} value={draft ?? files[open] ?? ''} onChange={(e) => setDraft(e.target.value)} aria-label={`${open} 코드`} />
                <div className="row" style={{ gap: 6 }}>
                  <button className="btn btn-sm btn-primary" disabled={draft == null} onClick={() => saveFile(open, draft ?? '')}>
                    <Save size={13} /> 저장
                  </button>
                  {draft != null && (
                    <button className="btn btn-sm" onClick={() => setDraft(null)}>
                      되돌리기
                    </button>
                  )}
                  <span className="spacer" />
                  <button className="btn btn-ghost btn-sm" onClick={() => confirm(`${open} 파일을 지울까요?`) && saveFile(open, null)}>
                    <Trash2 size={13} /> 파일 지우기
                  </button>
                </div>
                <p className="tiny muted" style={{ margin: 0 }}>
                  코드를 직접 고쳐도 돼요. 저장하면 미리보기와 AI 가 고친 내용을 함께 봐요.
                </p>
              </div>
            </div>
          ) : (
            <div className="empty" style={{ paddingTop: 80 }}>
              아직 파일이 없어요.
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
