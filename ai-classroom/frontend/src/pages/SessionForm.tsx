import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Plus, Trash2 } from 'lucide-react'
import { TeacherShell } from './TeacherShell'
import { Alert, Field, useAction, useLoad } from '../components/ui'
import { get, post } from '../lib/api'

interface AssignmentDraft {
  title: string
  body: string
  steps: string
  links: string
}

function toLocalInput(d: Date) {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

export default function SessionForm() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const dir = useLoad(() => get('/api/teacher/directory'))
  const templates = useLoad(() => get<any[]>('/api/teacher/templates'))
  const { busy, run } = useAction()
  const now = new Date()
  const [f, setF] = useState<any>({
    title: '',
    description: '',
    subject: '',
    starts_at: toLocalInput(now),
    ends_at: toLocalInput(new Date(now.getTime() + 50 * 60000)),
    class_id: '',
    template_id: params.get('template') || '',
    assistant_ids: [] as number[],
    join_policy: 'approval',
    screen_share_policy: 'required',
    ai_allowed_models: [] as number[],
    ai_default_model_id: '',
    ai_advisor_model_id: '',
    ai_max_messages_per_student: 30,
    ai_max_tokens_per_student: 60000,
    ai_max_output_tokens: 1500,
    ai_max_input_chars: 4000,
    ai_session_budget_usd: 5,
    ai_instructions: '정답을 바로 알려 주기보다 힌트와 단계별 설명으로 학생이 스스로 해결하도록 도와 주세요.',
  })
  const [assigns, setAssigns] = useState<AssignmentDraft[]>([])
  const set = (k: string, v: any) => setF((x: any) => ({ ...x, [k]: v }))
  const tpl = templates.data?.find((t) => String(t.id) === String(f.template_id))
  useEffect(() => {
    if (tpl) setF((x: any) => ({ ...x, ...Object.fromEntries(Object.entries(tpl.settings || {}).filter(([k]) => k in x)), title: x.title || tpl.name, subject: x.subject || tpl.subject || '' }))
  }, [tpl?.id])

  const submit = async () => {
    const body: any = {
      ...f,
      class_id: f.class_id ? +f.class_id : null,
      template_id: f.template_id ? +f.template_id : null,
      ai_default_model_id: f.ai_default_model_id ? +f.ai_default_model_id : null,
      ai_advisor_model_id: f.ai_advisor_model_id ? +f.ai_advisor_model_id : null,
      starts_at: f.starts_at ? new Date(f.starts_at).toISOString() : null,
      ends_at: f.ends_at ? new Date(f.ends_at).toISOString() : null,
      scheduled_date: f.starts_at ? f.starts_at.slice(0, 10) : null,
      assignments: assigns
        .filter((a) => a.title.trim())
        .map((a) => ({
          title: a.title,
          body: a.body,
          steps: a.steps.split('\n').map((s) => s.trim()).filter(Boolean),
          links: a.links
            .split('\n')
            .map((s) => s.trim())
            .filter(Boolean)
            .map((u) => ({ title: u, url: u })),
        })),
    }
    const r: any = await run(() => post('/api/teacher/sessions', body), '수업을 만들었습니다.')
    if (r) {
      window.dispatchEvent(new Event('sessions:changed'))
      nav(`/teacher/sessions/${r.id}`)
    }
  }

  const models = dir.data?.models || []
  return (
    <TeacherShell>
      <div className="page" style={{ maxWidth: 980 }}>
        <div className="page-head">
          <div>
            <h1>수업 만들기</h1>
            <p>만든 뒤 '수업 시작'을 누르면 학생이 참여 코드로 들어올 수 있습니다.</p>
          </div>
          <button className="btn btn-primary" disabled={busy || !f.title.trim()} onClick={submit}>
            만들기
          </button>
        </div>
        {dir.data && !dir.data.license.active && <Alert kind="danger">학교 이용권이 없거나 만료되어 수업을 만들 수 없습니다.</Alert>}
        <div className="card card-pad col" style={{ gap: 14 }}>
          <h3>기본 정보</h3>
          {!!templates.data?.length && (
            <Field label="템플릿에서 시작(선택)">
              <select className="select" value={f.template_id} onChange={(e) => set('template_id', e.target.value)}>
                <option value="">사용 안 함</option>
                {templates.data.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <div className="grid grid-2">
            <Field label="수업명">
              <input className="input" value={f.title} onChange={(e) => set('title', e.target.value)} placeholder="예: 생성형 AI 프롬프트 실습 1차시" />
            </Field>
            <Field label="과목">
              <input className="input" value={f.subject} onChange={(e) => set('subject', e.target.value)} placeholder="예: 정보" />
            </Field>
            <Field label="시작">
              <input className="input" type="datetime-local" value={f.starts_at} onChange={(e) => set('starts_at', e.target.value)} />
            </Field>
            <Field label="종료" hint="종료 시각이 1시간 지나도 진행 중이면 자동 종료됩니다.">
              <input className="input" type="datetime-local" value={f.ends_at} onChange={(e) => set('ends_at', e.target.value)} />
            </Field>
          </div>
          <Field label="수업 설명">
            <textarea className="textarea" rows={2} value={f.description} onChange={(e) => set('description', e.target.value)} />
          </Field>
        </div>
        <div className="card card-pad col" style={{ gap: 14 }}>
          <h3>참여 학생·입장</h3>
          <div className="grid grid-2">
            <Field label="학급 명단" hint="학급 학생은 코드만 입력하면 바로 입장합니다.">
              <select className="select" value={f.class_id} onChange={(e) => set('class_id', e.target.value)}>
                <option value="">선택 안 함</option>
                {dir.data?.classes.map((c: any) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="명단에 없는 학생이 코드로 들어오면">
              <select className="select" value={f.join_policy} onChange={(e) => set('join_policy', e.target.value)}>
                <option value="approval">교사가 승인해야 입장</option>
                <option value="open">같은 학교 학생은 바로 입장</option>
                <option value="roster_only">입장 불가(명단만)</option>
              </select>
            </Field>
          </div>
          {!!dir.data?.teachers.length && (
            <div className="field">
              <span>보조 교사</span>
              <div className="row-wrap">
                {dir.data.teachers.map((t: any) => (
                  <label key={t.id} className="check small">
                    <input type="checkbox" checked={f.assistant_ids.includes(t.id)} onChange={(e) => set('assistant_ids', e.target.checked ? [...f.assistant_ids, t.id] : f.assistant_ids.filter((x: number) => x !== t.id))} />
                    {t.name}
                  </label>
                ))}
              </div>
            </div>
          )}
          <Field label="화면 공유" hint={dir.data?.license.screen_monitoring === false ? '학교 이용권에 화면 관제가 없어 끌 수만 있습니다.' : '학생이 직접 승인해야 공유가 시작되며 언제든 끌 수 있습니다. 녹화하지 않습니다.'}>
            <select className="select" value={f.screen_share_policy} onChange={(e) => set('screen_share_policy', e.target.value)} disabled={dir.data?.license.screen_monitoring === false}>
              <option value="required">입장하면 공유를 요청(권장)</option>
              <option value="optional">학생이 원할 때만</option>
              <option value="off">사용 안 함</option>
            </select>
          </Field>
        </div>
        <div className="card card-pad col" style={{ gap: 14 }}>
          <h3>AI 실습</h3>
          {!models.length && <Alert kind="warning">사용할 수 있는 AI 모델이 없습니다. 서버에 API 키가 설정되어야 합니다(개발 환경에서는 Mock 모델 사용).</Alert>}
          <div className="field">
            <span>허용할 모델(고르지 않으면 학교가 허용한 모든 모델)</span>
            <div className="row-wrap">
              {models.map((m: any) => (
                <label key={m.id} className="check small">
                  <input type="checkbox" checked={f.ai_allowed_models.includes(m.id)} onChange={(e) => set('ai_allowed_models', e.target.checked ? [...f.ai_allowed_models, m.id] : f.ai_allowed_models.filter((x: number) => x !== m.id))} />
                  {m.name}
                </label>
              ))}
            </div>
          </div>
          <div className="grid grid-3">
            <Field label="기본 모델" hint="어려운 수업만 Sonnet·Opus 를 고르세요.">
              <select className="select" value={f.ai_default_model_id} onChange={(e) => set('ai_default_model_id', e.target.value)}>
                <option value="">자동(가장 저렴한 모델)</option>
                {models
                  .filter((m: any) => !f.ai_allowed_models.length || f.ai_allowed_models.includes(m.id))
                  .map((m: any) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
              </select>
            </Field>
            <Field label="학생별 최대 질문 수" hint="0 = 제한 없음">
              <input className="input" type="number" min={0} value={f.ai_max_messages_per_student} onChange={(e) => set('ai_max_messages_per_student', +e.target.value)} />
            </Field>
            <Field label="학생별 최대 토큰(입력+출력)" hint="0 = 제한 없음">
              <input className="input" type="number" min={0} value={f.ai_max_tokens_per_student} onChange={(e) => set('ai_max_tokens_per_student', +e.target.value)} />
            </Field>
            <Field label="답변 최대 길이(출력 토큰)">
              <input className="input" type="number" min={64} value={f.ai_max_output_tokens} onChange={(e) => set('ai_max_output_tokens', +e.target.value)} />
            </Field>
            <Field label="질문 최대 글자 수">
              <input className="input" type="number" min={50} value={f.ai_max_input_chars} onChange={(e) => set('ai_max_input_chars', +e.target.value)} />
            </Field>
            <Field label="수업 전체 예산(USD)" hint="0 = 제한 없음">
              <input className="input" type="number" min={0} step="0.5" value={f.ai_session_budget_usd} onChange={(e) => set('ai_session_budget_usd', +e.target.value)} />
            </Field>
          </div>
          <Field label="AI 에게 주는 수업 지침" hint="모든 학생의 AI 대화에 적용됩니다.">
            <textarea className="textarea" rows={3} value={f.ai_instructions} onChange={(e) => set('ai_instructions', e.target.value)} />
          </Field>
          {!!dir.data?.advisors?.length && (
            <Field
              label="어려운 질문은 더 똑똑한 모델에게 자문 (실험 기능)"
              hint="학생이 Haiku·Sonnet 으로 물을 때, 모델이 어렵다고 판단한 질문에서만 자문 모델의 조언을 받아 답합니다. 자문 1회는 대략 0.03달러(Opus)이며 수업 예산에 포함됩니다. 첫 글자가 10초 정도 늦어질 수 있습니다."
            >
              <select className="select" value={f.ai_advisor_model_id} onChange={(e) => set('ai_advisor_model_id', e.target.value)}>
                <option value="">사용 안 함</option>
                {dir.data.advisors.map((m: any) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
        </div>
        <div className="card card-pad col" style={{ gap: 12 }}>
          <div className="row">
            <h3 style={{ flex: 1 }}>실습 과제{tpl ? ` (템플릿 과제 ${tpl.assignments}개가 함께 들어갑니다)` : ''}</h3>
            <button className="btn btn-sm" onClick={() => setAssigns([...assigns, { title: '', body: '', steps: '', links: '' }])}>
              <Plus size={13} /> 과제 추가
            </button>
          </div>
          {!assigns.length && <p className="muted small">수업 중에도 관제 화면에서 과제를 추가할 수 있습니다.</p>}
          {assigns.map((a, i) => (
            <div key={i} className="card card-pad col">
              <div className="row">
                <input className="input" placeholder="과제 제목" value={a.title} onChange={(e) => setAssigns(assigns.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
                <button className="btn btn-ghost btn-icon" onClick={() => setAssigns(assigns.filter((_, j) => j !== i))}>
                  <Trash2 size={14} />
                </button>
              </div>
              <textarea className="textarea" rows={3} placeholder="과제 설명(마크다운)" value={a.body} onChange={(e) => setAssigns(assigns.map((x, j) => (j === i ? { ...x, body: e.target.value } : x)))} />
              <div className="grid grid-2">
                <textarea className="textarea" rows={3} placeholder={'실습 단계(한 줄에 하나)\n1. AI 에게 자기소개 부탁하기'} value={a.steps} onChange={(e) => setAssigns(assigns.map((x, j) => (j === i ? { ...x, steps: e.target.value } : x)))} />
                <textarea className="textarea" rows={3} placeholder="참고 링크(한 줄에 하나, https://…)" value={a.links} onChange={(e) => setAssigns(assigns.map((x, j) => (j === i ? { ...x, links: e.target.value } : x)))} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </TeacherShell>
  )
}
