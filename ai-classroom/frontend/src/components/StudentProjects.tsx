// 학생 '내 프로젝트': 프로젝트 만들기 → AI 채팅으로 만들기(또는 결과물 폴더/ZIP 올리기) → 임시 배포 → 주소·미리보기 → 결과물 제출
import { useCallback, useEffect, useRef, useState } from 'react'
import { Bot, Copy, ExternalLink, Eye, FolderUp, FileArchive, Plus, RefreshCw, Rocket, Send, Trash2, Wand2, KeyRound } from 'lucide-react'
import { Alert, Badge, Empty, Field, Modal, useToast } from './ui'
import { api, ApiError, del, get, patch, post } from '../lib/api'
import { fmtDateTime } from '../lib/format'

export const STAGE_LABEL: Record<string, string> = { planning: '기획', developing: '개발 중', testing: '점검', done: '완성' }
export const TOOL_LABEL: Record<string, string> = { ai_chat: 'AI 채팅', claude_code: 'Claude Code', vscode: 'VS Code', other: '기타' }
export const SUB_LABEL: Record<string, string> = { submitted: '제출함', revision_requested: '수정 요청', approved: '확인 완료' }

export function statusKind(p: any): 'success' | 'warning' | 'danger' | 'info' | undefined {
  if (p.expiring_soon) return 'warning'
  return p.status === 'live' ? 'success' : p.status === 'failed' ? 'danger' : ['queued', 'deploying', 'validating'].includes(p.status) ? 'info' : undefined
}

export const CLAUDE_PROMPT =
  '지금 프로젝트를 정적 웹사이트로 배포할 수 있게 준비해 줘. 프로젝트 종류(HTML, React, Vite, Vue 등)를 확인하고 필요한 빌드를 실행해서, index.html 이 들어 있는 배포용 결과물 폴더(dist 또는 build)를 만들어 줘. API 키나 비밀번호 같은 비밀 정보가 화면 코드에 들어 있으면 빼 줘. 마지막에 결과물 폴더 위치를 알려 줘.'

export function PreviewModal({ url, title, onClose }: { url: string; title: string; onClose: () => void }) {
  return (
    <Modal title={title} wide onClose={onClose}>
      <div className="row small">
        <span className="mono ellipsis" style={{ flex: 1 }}>
          {url}
        </span>
        <a className="btn btn-sm" href={url} target="_blank" rel="noopener noreferrer">
          <ExternalLink size={13} /> 새 창
        </a>
      </div>
      {/* 학생 사이트는 다른 도메인(origin)에서 열리고, 이 화면(관제 툴)으로 이동·접근할 수 없게 sandbox 를 건다 */}
      <iframe title={title} src={url} sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-modals" style={{ width: '100%', height: '68vh', border: '1px solid var(--border)', borderRadius: 10, background: 'white' }} />
    </Modal>
  )
}

function GuideModal({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  return (
    <Modal title="배포 준비하기" onClose={onClose}>
      <p>웹사이트를 올리려면 먼저 '배포용 결과물 폴더'가 필요해요. 프로젝트 종류에 따라 이렇게 준비하세요.</p>
      <div className="col small">
        <div className="q-item">
          <b>HTML·CSS·JavaScript 로 직접 만든 사이트</b>
          <span>index.html 이 들어 있는 프로젝트 폴더를 그대로 올리면 돼요.</span>
        </div>
        <div className="q-item">
          <b>Vite · React · Vue 프로젝트</b>
          <span>
            터미널에서 <code className="mono">npm run build</code> 를 실행하면 <code className="mono">dist</code> 폴더가 생겨요. (만든 방식에 따라 <code className="mono">build</code> 폴더일 수도 있어요) 그 폴더를 올리세요.
          </span>
        </div>
        <div className="q-item">
          <b>Next.js</b>
          <span>정적 내보내기(output: 'export')가 되는 경우만 올릴 수 있어요. 결과물은 보통 out 폴더예요.</span>
        </div>
        <div className="q-item">
          <b>서버가 필요한 프로젝트(Node.js·Python 서버 등)</b>
          <span>지금은 화면 파일만 배포할 수 있어요. 서버 기능이 필요하면 선생님께 문의하세요.</span>
        </div>
      </div>
      <Alert kind="info">내 컴퓨터에 아무것도 없어도 괜찮아요. 프로젝트의 'AI 로 만들기'를 누르면 AI 와 대화하며 사이트를 만들고 올리기 없이 바로 배포할 수 있어요.</Alert>
      <Field label="Claude Code 같은 AI 코딩 도구를 쓴다면 이렇게 부탁해 보세요">
        <textarea className="textarea" readOnly rows={4} value={CLAUDE_PROMPT} />
      </Field>
      <button className="btn" onClick={() => navigator.clipboard?.writeText(CLAUDE_PROMPT).then(() => toast('복사했어요. Claude Code 에 붙여 넣으세요.'))}>
        <Copy size={14} /> 부탁 문장 복사
      </button>
      <Alert kind="warning">API 키·비밀번호·주민등록번호 같은 정보는 사이트에 넣지 마세요. 들어 있으면 배포가 멈춰요. 배포한 사이트는 주소를 아는 누구나 볼 수 있어요.</Alert>
    </Modal>
  )
}

function UploadModal({ project, onClose, onDone }: { project: any; onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<{ message: string; hint?: string; details?: string[] } | null>(null)
  const [result, setResult] = useState<any>(null)
  const folderRef = useRef<HTMLInputElement>(null)
  useEffect(() => {
    // 폴더 선택은 표준 속성이 아니라 직접 붙인다(Chrome·Edge 지원)
    folderRef.current?.setAttribute('webkitdirectory', '')
  }, [])
  const send = async (fd: FormData) => {
    setBusy(true)
    setError(null)
    try {
      const r = await api(`/api/student/projects/${project.id}/deploy`, { form: fd })
      setResult(r)
      onDone()
    } catch (e: any) {
      if (e instanceof ApiError) setError({ message: e.message, hint: e.data?.hint, details: e.data?.details })
      else setError({ message: '올리지 못했어요. 네트워크를 확인해 주세요.' })
    } finally {
      setBusy(false)
    }
  }
  const pickFolder = (files: FileList | null) => {
    if (!files?.length) return
    const fd = new FormData()
    const skip = /(^|\/)(node_modules|\.git)(\/|$)/
    let n = 0
    for (const f of Array.from(files)) {
      const rel = (f as any).webkitRelativePath || f.name
      if (skip.test(rel)) continue // 큰 개발용 폴더는 아예 보내지 않는다
      fd.append('files', f, rel)
      n++
    }
    if (!n) return setError({ message: '올릴 파일이 없어요.', hint: 'index.html 이 들어 있는 결과물 폴더를 골라 주세요.' })
    send(fd)
  }
  const pickZip = (files: FileList | null) => {
    if (!files?.[0]) return
    const fd = new FormData()
    fd.append('zip', files[0])
    send(fd)
  }
  return (
    <Modal title={`'${project.title}' 올리고 배포하기`} onClose={onClose}>
      {!result ? (
        <>
          <p className="small muted">결과물 폴더(dist·build 또는 index.html 이 있는 폴더)를 고르거나, 그 폴더를 ZIP 으로 압축해 올리세요. 내가 고른 파일만 올라가요.</p>
          <div className="grid grid-2">
            <label className="card card-pad col" style={{ alignItems: 'center', cursor: busy ? 'wait' : 'pointer', textAlign: 'center' }}>
              <FolderUp size={26} color="var(--accent)" />
              <b>폴더 고르기</b>
              <span className="tiny muted">Chrome·Edge</span>
              <input ref={folderRef} type="file" multiple hidden disabled={busy} onChange={(e) => pickFolder(e.target.files)} />
            </label>
            <label className="card card-pad col" style={{ alignItems: 'center', cursor: busy ? 'wait' : 'pointer', textAlign: 'center' }}>
              <FileArchive size={26} color="var(--accent)" />
              <b>ZIP 파일 고르기</b>
              <span className="tiny muted">.zip</span>
              <input type="file" accept=".zip,application/zip" hidden disabled={busy} onChange={(e) => pickZip(e.target.files)} />
            </label>
          </div>
          {busy && (
            <div className="row">
              <span className="spinner" /> 올리고 파일을 검사하는 중이에요…
            </div>
          )}
          {error && (
            <Alert kind="danger">
              <b>{error.message}</b>
              {error.hint && <div>{error.hint}</div>}
              {!!error.details?.length && (
                <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                  {error.details.slice(0, 8).map((d, i) => (
                    <li key={i} className="mono tiny">
                      {d}
                    </li>
                  ))}
                </ul>
              )}
            </Alert>
          )}
        </>
      ) : (
        <>
          <Alert kind="success">
            파일 검사를 통과했어요({result.files}개, {(result.size_bytes / 1024 / 1024).toFixed(1)}MB{result.root ? `, '${result.root}' 폴더 사용` : ''}). 배포를 시작했어요. 목록에서 진행 상황을 볼 수 있어요.
          </Alert>
          {!!result.warnings?.length && (
            <Alert kind="warning">
              {result.warnings.slice(0, 6).map((w: string, i: number) => (
                <div key={i}>{w}</div>
              ))}
            </Alert>
          )}
          <button className="btn btn-primary" onClick={onClose}>
            확인
          </button>
        </>
      )}
    </Modal>
  )
}

export default function StudentProjects({ sid, version, building, onBuild }: { sid: number; version: number; building?: number; onBuild?: (p: any) => void }) {
  const toast = useToast()
  const [data, setData] = useState<any>(null)
  const [title, setTitle] = useState('')
  const [guide, setGuide] = useState(false)
  const [upload, setUpload] = useState<any>(null)
  const [preview, setPreview] = useState<any>(null)
  const [submitFor, setSubmitFor] = useState<any>(null)
  const [message, setMessage] = useState('')
  const [license, setLicense] = useState<any>(null)
  const load = useCallback(() => get(`/api/student/sessions/${sid}/projects`).then(setData).catch(() => {}), [sid])
  useEffect(() => {
    load()
  }, [load, version])
  useEffect(() => {
    get('/api/student/ai-license').then(setLicense).catch(() => {})
  }, [])
  const act = async (fn: () => Promise<any>, ok?: string) => {
    try {
      await fn()
      if (ok) toast(ok)
      load()
    } catch (e: any) {
      toast(e.message, true)
    }
  }
  if (!data) return <span className="spinner" />
  const subsBy: Record<number, any> = {}
  for (const s of data.submissions) if (s.project_id && !subsBy[s.project_id]) subsBy[s.project_id] = s
  return (
    <>
      <div className="row">
        <button className="btn btn-sm" onClick={() => setGuide(true)}>
          <Wand2 size={13} /> 폴더 올리기 안내
        </button>
        <span className="spacer" />
        <span className="tiny muted">보관 {data.limits.deploy_retention_days}일</span>
      </div>
      {!data.limits.deploy_enabled && <Alert kind="warning">학교에서 임시 배포를 사용하지 않도록 설정했어요.</Alert>}
      {data.projects.map((p: any) => {
        const sub = subsBy[p.id]
        return (
          <div key={p.id} className="q-item">
            <div className="row">
              <b className="ellipsis" style={{ flex: 1 }}>
                {p.title}
              </b>
              <Badge kind={statusKind(p)}>
                {['queued', 'deploying', 'validating'].includes(p.status) && <span className="spinner" style={{ width: 10, height: 10 }} />} {p.status_label}
              </Badge>
            </div>
            <div className="row small">
              <select className="select" style={{ height: 28, width: 'auto' }} value={p.stage} onChange={(e) => act(() => patch(`/api/student/projects/${p.id}`, { stage: e.target.value }), '진행 단계를 바꿨어요.')}>
                {Object.entries(STAGE_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <span className="muted">
                {TOOL_LABEL[p.tool]}
                {p.site_file_count ? ` · 파일 ${p.site_file_count}개` : ''}
              </span>
            </div>
            {p.url && (
              <div className="row small">
                <a className="mono ellipsis" href={p.url} target="_blank" rel="noopener noreferrer" style={{ flex: 1 }}>
                  {p.url.replace(/^https?:\/\//, '')}
                </a>
                <button className="btn btn-ghost btn-sm btn-icon" title="주소 복사" onClick={() => navigator.clipboard?.writeText(p.url).then(() => toast('주소를 복사했어요.'))}>
                  <Copy size={13} />
                </button>
                <button className="btn btn-ghost btn-sm btn-icon" title="미리보기" onClick={() => setPreview(p)}>
                  <Eye size={13} />
                </button>
              </div>
            )}
            {p.expires_at && p.status === 'live' && <div className={`tiny ${p.expiring_soon ? '' : 'muted'}`} style={p.expiring_soon ? { color: 'var(--warning)' } : undefined}>만료 {fmtDateTime(p.expires_at)} · 최근 배포 {fmtDateTime(p.last_deployed_at)}</div>}
            {p.error_message && <div className="tiny" style={{ color: p.status === 'failed' ? 'var(--danger)' : 'var(--info)' }}>{p.error_message}</div>}
            {!!p.warnings?.length && p.status === 'live' && <div className="tiny" style={{ color: 'var(--warning)' }}>{p.warnings[0]}</div>}
            {sub && (
              <div className="tiny">
                <Badge kind={sub.status === 'approved' ? 'success' : sub.status === 'revision_requested' ? 'warning' : 'info'}>{SUB_LABEL[sub.status]}</Badge> {sub.feedback && <span>선생님: {sub.feedback}</span>}
              </div>
            )}
            <div className="row-wrap" style={{ gap: 4 }}>
              {p.tool === 'ai_chat' && onBuild ? (
                <>
                  <button className="btn btn-sm btn-primary" disabled={building === p.id} onClick={() => onBuild(p)}>
                    <Bot size={13} /> {building === p.id ? '만드는 중' : p.site_file_count ? 'AI 로 이어서 만들기' : 'AI 로 만들기'}
                  </button>
                  <button className="btn btn-sm btn-ghost btn-icon" title="내 컴퓨터의 폴더·ZIP 올리기" disabled={['queued', 'deploying', 'validating'].includes(p.status)} onClick={() => setUpload(p)}>
                    <FolderUp size={13} />
                  </button>
                </>
              ) : (
                <button className="btn btn-sm btn-primary" disabled={['queued', 'deploying', 'validating'].includes(p.status)} onClick={() => setUpload(p)}>
                  {p.version ? <RefreshCw size={13} /> : <Rocket size={13} />} {p.version ? '다시 배포하기' : '올리고 배포하기'}
                </button>
              )}
              <button className="btn btn-sm" onClick={() => (setSubmitFor(p), setMessage(''))}>
                <Send size={13} /> 제출
              </button>
              <button className="btn btn-sm btn-ghost btn-icon" title="프로젝트 삭제" onClick={() => confirm(`'${p.title}' 프로젝트와 배포한 사이트를 지울까요? (제출한 기록은 남아요)`) && act(() => del(`/api/student/projects/${p.id}`), '삭제했어요.')}>
                <Trash2 size={13} />
              </button>
            </div>
          </div>
        )
      })}
      {data.projects.length < data.limits.projects_per_student ? (
        <div className="row">
          <input className="input" style={{ height: 32 }} placeholder="새 프로젝트 이름" value={title} onChange={(e) => setTitle(e.target.value)} />
          <button
            className="btn btn-sm"
            disabled={!title.trim()}
            onClick={async () => {
              try {
                const p = await post(`/api/student/sessions/${sid}/projects`, { title, tool: 'ai_chat' })
                setTitle('')
                load()
                onBuild?.(p)
              } catch (e: any) {
                toast(e.message, true)
              }
            }}
          >
            <Plus size={13} />
          </button>
        </div>
      ) : (
        <p className="tiny muted">프로젝트는 {data.limits.projects_per_student}개까지 만들 수 있어요.</p>
      )}
      {!data.projects.length && <Empty>AI 와 대화하며 웹사이트를 만들고 바로 배포할 수 있어요. 위에 프로젝트 이름을 적고 + 를 눌러 시작하세요.</Empty>}
      {license?.license && (
        <div className="q-item">
          <b className="row small">
            <KeyRound size={13} /> 내 Claude Code 이용권
          </b>
          {license.license ? (
            <span className="small">
              {license.license.license_name} · {license.license.billing_mode_label} · {license.license.active ? `~${license.license.ends_on}` : '이용 기간 아님'}
              {license.license.spend_limit_usd != null && ` · 한도 $${license.license.spend_limit_usd}`}
            </span>
          ) : null}
          <span className="tiny muted">{license.guide}</span>
          <span className="tiny muted">{license.never}</span>
        </div>
      )}
      {guide && <GuideModal onClose={() => setGuide(false)} />}
      {upload && <UploadModal project={upload} onClose={() => setUpload(null)} onDone={load} />}
      {preview && <PreviewModal url={preview.url} title={preview.title} onClose={() => setPreview(null)} />}
      {submitFor && (
        <Modal
          title={`'${submitFor.title}' 결과물 제출`}
          onClose={() => setSubmitFor(null)}
          footer={
            <button className="btn btn-primary" onClick={() => act(() => post(`/api/student/projects/${submitFor.id}/submit`, { message }), '선생님께 제출했어요.').then(() => setSubmitFor(null))}>
              제출하기
            </button>
          }
        >
          {submitFor.status !== 'live' && <Alert kind="warning">아직 배포된 주소가 없어요. 주소 없이 제출할 수도 있지만, 먼저 배포하면 선생님이 바로 볼 수 있어요.</Alert>}
          <Field label="선생님께 남길 말(선택)">
            <textarea className="textarea" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} />
          </Field>
        </Modal>
      )}
    </>
  )
}
