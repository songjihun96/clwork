import { useState } from 'react'
import { api, Link, navigate, toast, Top, useData, useRoute } from '../lib.jsx'

// 견적서·영수증(2026-12-03). 세 서비스 학교 견적서·영수증을 운영실에서도 발행한다.
// 번호·기록·PDF 는 우리업무 서버가 만든다(우리업무 '견적서·영수증' 메뉴와 같은 목록).
const SERVICES = [['udj', '우리동네 직업계고'], ['diary', '기록해'], ['readyhae', '준비해'], ['etc', '기타']]
const PAY = ['계좌 입금', '카드', '현금', '기타']
const KIND = { quote: '견적서', receipt: '영수증' }

const won = (v) => `${(Number(v) || 0).toLocaleString('ko-KR')}원`
const today = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10)
const digits = (s) => Number(String(s).replace(/[^\d]/g, '')) || 0
const pdfUrl = (id) => `/api/billing/docs/${id}/pdf`

function emptyForm(kind) {
  return {
    kind, school_name: '', udj_school_id: null, school_address: '', recipient_name: '', recipient_email: '',
    items: [{ service: 'udj', name: '', spec: '', qty: 1, unit_price: 0 }],
    issue_date: today(), valid_days: 30, paid_on: kind === 'receipt' ? today() : '', pay_method: '계좌 입금', note: '', source: '',
  }
}

function PdfButtons({ id, primary }) {
  return (
    <>
      <a className={`btn sm${primary ? ' primary' : ''}`} href={pdfUrl(id)} target="_blank" rel="noreferrer">PDF 보기</a>
      <a className="btn sm" href={pdfUrl(id)} download>받기</a>
    </>
  )
}

export default function Billing() {
  const query = new URLSearchParams(useRoute().split('?')[1] || '')
  const kind = query.get('kind') || ''
  const search = query.get('q') || ''
  const access = useData('/billing/access')
  const path = access.data?.ok ? `/billing/docs?kind=${kind}&search=${encodeURIComponent(search)}` : null
  const { data: docs, error, reload } = useData(path)
  const [q, setQ] = useState(search)

  const go = (k, s) => navigate(`/sales/docs?${new URLSearchParams({ ...(k ? { kind: k } : {}), ...(s ? { q: s } : {}) })}`, { replace: true })

  async function cancel(d) {
    const reason = prompt(`${d.doc_no} 발행을 취소할까요?\n취소 사유를 적어 주세요(두 글자 이상). 목록과 번호는 남습니다.`)
    if (reason === null) return
    if (reason.trim().length < 2) { toast('사유를 두 글자 이상 적어 주세요'); return }
    try {
      await api(`/billing/docs/${d.id}/cancel`, { method: 'POST', body: { reason: reason.trim() } })
      toast('발행을 취소했습니다')
      reload()
    } catch (e) { toast(e.message) }
  }

  const top = <Top title="견적서·영수증" sub="우리동네 직업계고 · 기록해 · 준비해" backTo="/sales" />
  if (access.error) return <>{top}<div className="page"><div className="notice bad">{access.error}</div></div></>
  if (!access.data) return <>{top}<div className="page muted">불러오는 중…</div></>
  if (!access.data.ok) {
    return <>{top}<div className="page"><div className="notice warn">우리업무 서버와 아직 연결되지 않았습니다. 우리업무(workwoori.ggm.kr)의 '견적서·영수증' 메뉴를 쓰세요.</div></div></>
  }
  return (
    <>
      {top}
      <div className="page">
        <div className="btns" style={{ marginBottom: 6 }}>
          <button className="btn primary" style={{ flex: 1 }} onClick={() => navigate('/sales/docs/new?kind=quote')}>견적서 발행</button>
          <button className="btn primary" style={{ flex: 1 }} onClick={() => navigate('/sales/docs/new?kind=receipt')}>영수증 발행</button>
        </div>
        <div className="tiny muted" style={{ margin: '0 4px 10px' }}>공급자 특성화고신문, 금액은 부가세 포함. 우리업무에서 발행한 것도 함께 보입니다.</div>

        <div className="chips">
          {[['', '전체'], ['quote', '견적서'], ['receipt', '영수증']].map(([k, label]) => (
            <button key={k} className={`chip ${kind === k ? 'on' : ''}`} onClick={() => go(k, search)}>{label}</button>
          ))}
        </div>
        <form className="row" style={{ gap: 8, marginBottom: 10 }} onSubmit={(e) => { e.preventDefault(); go(kind, q.trim()) }}>
          <input className="input" type="search" enterKeyHint="search" placeholder="학교 이름·문서 번호" value={q}
            onChange={(e) => setQ(e.target.value)} style={{ fontSize: 15, padding: '9px 11px' }} />
          <button className="btn" type="submit" style={{ flex: 'none' }}>찾기</button>
        </form>

        {error && <div className="notice bad">{error}</div>}
        {!docs && !error && <div className="muted">불러오는 중…</div>}
        {docs && (docs.length ? (
          <div className="card list">
            {docs.map((d) => (
              <div key={d.id} className="item bill-doc" style={d.canceled ? { opacity: 0.6 } : undefined}>
                <div className="grow">
                  <div className="row" style={{ gap: 6 }}>
                    <span className={`status ${d.canceled ? 'down' : d.kind === 'receipt' ? 'ok' : 'unknown'}`}>{d.canceled ? '취소' : d.kind_label}</span>
                    <span className="title ellipsis">{d.school_name}</span>
                    <b className="num" style={{ marginLeft: 'auto', flex: 'none' }}>{won(d.total)}</b>
                  </div>
                  <div className="tiny muted ellipsis" style={{ marginTop: 4 }}>
                    {d.doc_no} · {(d.service_labels || []).join('·')} · {d.kind === 'receipt' ? `받은 날 ${d.paid_on}` : `발행 ${d.issue_date}`}
                  </div>
                  <div className="tiny muted ellipsis">{d.issued_by}{String(d.issued_by).includes(d.issued_via) ? '' : ` · ${d.issued_via}`}{d.canceled ? ` · 취소: ${d.cancel_reason}` : ''}</div>
                  <div className="btns" style={{ marginTop: 8 }}>
                    <PdfButtons id={d.id} />
                    {!d.canceled && <button className="btn sm danger" onClick={() => cancel(d)}>발행 취소</button>}
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : <div className="card card-pad muted">아직 발행한 문서가 없습니다</div>)}
      </div>
    </>
  )
}

export function BillingNew() {
  const query = new URLSearchParams(useRoute().split('?')[1] || '')
  const [f, setF] = useState(() => emptyForm(query.get('kind') === 'receipt' ? 'receipt' : 'quote'))
  const [srcQ, setSrcQ] = useState('')
  const [src, setSrc] = useState(null)
  const [schools, setSchools] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [made, setMade] = useState(null)

  const set = (k, v) => setF((o) => ({ ...o, [k]: v }))
  const setItem = (i, k, v) => setF((o) => ({ ...o, items: o.items.map((it, j) => (j === i ? { ...it, [k]: v } : it)) }))
  const isR = f.kind === 'receipt'
  const total = f.items.reduce((s, it) => s + (Number(it.qty) || 0) * (Number(it.unit_price) || 0), 0)
  const supply = Math.round(total / 1.1)

  async function loadSrc(e) {
    e?.preventDefault()
    try { setSrc(await api(`/billing/sources?search=${encodeURIComponent(srcQ.trim())}`)) } catch (x) { toast(x.message) }
  }
  function fill(s) {
    setF((o) => ({
      ...o, school_name: s.school_name || '', udj_school_id: s.udj_school_id || null, school_address: s.school_address || '',
      recipient_name: s.recipient_name || '', recipient_email: s.recipient_email || '',
      items: (s.items?.length ? s.items : o.items).map((it) => ({ ...it })), source: s.source || '',
      paid_on: o.kind === 'receipt' && s.paid_on ? s.paid_on : o.paid_on,
    }))
    setSrc(null); setSchools(null)
    if (isR && !s.paid_on) toast('아직 입금 확인 전입니다. 받은 날을 직접 넣어 주세요')
    window.scrollTo(0, 0)
  }
  async function findSchool() {
    if (f.school_name.trim().length < 2) { toast('학교 이름을 두 글자 이상 적어 주세요'); return }
    try { setSchools(await api(`/billing/schools?search=${encodeURIComponent(f.school_name.trim())}`)) } catch (x) { toast(x.message) }
  }

  async function submit(e) {
    e.preventDefault()
    setErr('')
    const items = f.items.filter((it) => it.name.trim() || it.unit_price)
    if (!f.school_name.trim()) return setErr('학교 이름을 넣어 주세요.')
    if (!items.length || items.some((it) => !it.name.trim() || !(Number(it.qty) >= 1))) return setErr('품목 이름과 수량을 확인해 주세요.')
    const sum = items.reduce((s, it) => s + it.qty * it.unit_price, 0)
    if (!sum) return setErr('금액이 0원입니다. 단가를 넣어 주세요.')
    const body = {
      kind: f.kind, school_name: f.school_name.trim(), udj_school_id: f.udj_school_id, school_address: f.school_address.trim(),
      recipient_name: f.recipient_name.trim(), recipient_email: f.recipient_email.trim(),
      items: items.map((it) => ({ service: it.service, name: it.name.trim(), spec: it.spec.trim(), qty: Number(it.qty), unit_price: Number(it.unit_price) })),
      issue_date: f.issue_date, note: f.note.trim(), source: f.source,
      ...(isR ? { paid_on: f.paid_on, pay_method: f.pay_method } : { valid_days: Number(f.valid_days) || 30 }),
    }
    if (!confirm(`${KIND[f.kind]}를 발행할까요?\n\n${body.school_name}\n합계 ${won(sum)}${isR ? `\n받은 날 ${f.paid_on} · ${f.pay_method}` : ''}`)) return
    setBusy(true)
    try {
      setMade(await api('/billing/docs', { method: 'POST', body }))
      window.scrollTo(0, 0)
    } catch (x) { setErr(x.message) }
    setBusy(false)
  }

  if (made) {
    return (
      <>
        <Top title={`${made.kind_label} 발행 완료`} backTo="/sales/docs" />
        <div className="page">
          <div className="card card-pad">
            <div className="title" style={{ fontWeight: 700, fontSize: 17 }}>{made.school_name}</div>
            <div className="small muted" style={{ marginTop: 4 }}>{made.doc_no}{made.recipient_name ? ` · ${made.recipient_name}` : ''}</div>
            <div style={{ marginTop: 10, fontSize: 20, fontWeight: 800 }} className="num">{won(made.total)}</div>
            <div className="tiny muted">공급가액 {won(made.supply)} · 부가세 {won(made.vat)}</div>
            <div className="small" style={{ marginTop: 8 }}>
              {made.kind === 'receipt' ? `받은 날 ${made.paid_on} · ${made.pay_method}` : `유효 기간 ${made.issue_date} ~ ${made.valid_until}`}
            </div>
            <div className="btns" style={{ marginTop: 14 }}><PdfButtons id={made.id} primary /></div>
          </div>
          <div className="btns" style={{ marginTop: 12 }}>
            <Link className="btn" to="/sales/docs">목록으로</Link>
            <button className="btn" onClick={() => { setMade(null); setF(emptyForm(f.kind)) }}>하나 더 발행</button>
          </div>
        </div>
      </>
    )
  }

  const inp = { fontSize: 15, padding: '9px 11px' }
  return (
    <>
      <Top title={`${KIND[f.kind]} 발행`} backTo="/sales/docs" />
      <form className="page" onSubmit={submit} autoComplete="off">
        <div className="chips">
          {['quote', 'receipt'].map((k) => (
            <button type="button" key={k} className={`chip ${f.kind === k ? 'on' : ''}`}
              onClick={() => setF((o) => ({ ...o, kind: k, paid_on: k === 'receipt' && !o.paid_on ? today() : o.paid_on }))}>{KIND[k]}</button>
          ))}
        </div>

        <div className="section-title">신청·계약에서 불러오기</div>
        <div className="card card-pad">
          <div className="tiny muted" style={{ marginBottom: 8 }}>매출표 시트 · 우리동네 직업계고 플랜 신청 · 기록해 좌석 신청 · 준비해 이용권 신청</div>
          <div className="row" style={{ gap: 8 }}>
            <input className="input" type="search" enterKeyHint="search" placeholder="학교 이름 (비우면 최근 것)" value={srcQ}
              onChange={(e) => setSrcQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') loadSrc(e) }} style={inp} />
            <button type="button" className="btn" onClick={loadSrc} style={{ flex: 'none' }}>찾기</button>
          </div>
          {src && (src.length ? (
            <div className="list bill-src" style={{ marginTop: 8 }}>
              {src.map((s) => (
                <button type="button" key={s.key} className="item" onClick={() => fill(s)}>
                  <div className="grow" style={{ textAlign: 'left' }}>
                    <div className="tiny muted">{s.src_label}</div>
                    <div className="small" style={{ fontWeight: 600 }}>{s.title}</div>
                    <div className="tiny muted">{s.status}</div>
                  </div>
                  <span className="chev">›</span>
                </button>
              ))}
            </div>
          ) : <div className="small muted" style={{ marginTop: 8 }}>불러올 신청·계약이 없습니다</div>)}
        </div>

        <div className="section-title">받는 곳</div>
        <div className="card card-pad">
          <label className="field" style={{ marginTop: 0 }}><span>학교</span>
            <div className="row" style={{ gap: 8 }}>
              <input className="input" value={f.school_name} maxLength={120} required style={inp}
                onChange={(e) => setF((o) => ({ ...o, school_name: e.target.value, udj_school_id: null }))}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); findSchool() } }} />
              <button type="button" className="btn" onClick={findSchool} style={{ flex: 'none' }}>찾기</button>
            </div>
          </label>
          {f.udj_school_id && <div className="tiny muted" style={{ marginTop: -6 }}>우리동네 직업계고 학교 #{f.udj_school_id} 와 연결됨</div>}
          {schools && (schools.length ? (
            <div className="list bill-src">
              {schools.map((s) => (
                <button type="button" key={s.id} className="item" onClick={() => { setF((o) => ({ ...o, school_name: s.name, udj_school_id: s.id, school_address: s.address || o.school_address })); setSchools(null) }}>
                  <div className="grow" style={{ textAlign: 'left' }}><div className="small" style={{ fontWeight: 600 }}>{s.name}</div><div className="tiny muted">{s.address || s.region}</div></div>
                  <span className="chev">›</span>
                </button>
              ))}
            </div>
          ) : <div className="tiny muted">찾는 학교가 없습니다 — 이름을 그대로 적어도 발행할 수 있습니다</div>)}
          <label className="field"><span>학교 주소 (비워도 됨)</span>
            <input className="input" value={f.school_address} maxLength={200} onChange={(e) => set('school_address', e.target.value)} style={inp} /></label>
          <label className="field"><span>담당자 (예: 교무부장 홍길동)</span>
            <input className="input" value={f.recipient_name} maxLength={60} onChange={(e) => set('recipient_name', e.target.value)} style={inp} /></label>
          <label className="field" style={{ marginBottom: 0 }}><span>담당자 이메일</span>
            <input className="input" type="email" value={f.recipient_email} maxLength={120} onChange={(e) => set('recipient_email', e.target.value)} style={inp} /></label>
        </div>

        <div className="section-title">품목 <span className="tiny muted" style={{ marginLeft: 'auto', fontWeight: 500 }}>부가세 포함</span></div>
        {f.items.map((it, i) => (
          <div key={i} className="card card-pad" style={{ marginTop: i ? 8 : 0 }}>
            <div className="row" style={{ gap: 8 }}>
              <select className="input" value={it.service} onChange={(e) => setItem(i, 'service', e.target.value)} style={inp}>
                {SERVICES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              {f.items.length > 1 && <button type="button" className="btn sm danger" onClick={() => setF((o) => ({ ...o, items: o.items.filter((_, j) => j !== i) }))}>빼기</button>}
            </div>
            <input className="input" placeholder="품목 (예: 학교 이용권 프리미엄)" value={it.name} maxLength={80}
              onChange={(e) => setItem(i, 'name', e.target.value)} style={{ ...inp, marginTop: 8 }} />
            <input className="input" placeholder="기간·인원 (예: 1년)" value={it.spec} maxLength={60}
              onChange={(e) => setItem(i, 'spec', e.target.value)} style={{ ...inp, marginTop: 8 }} />
            <div className="row" style={{ gap: 8, marginTop: 8 }}>
              <input className="input" type="number" min="1" max="100000" aria-label="수량" value={it.qty}
                onChange={(e) => setItem(i, 'qty', e.target.value === '' ? '' : Number(e.target.value))} style={{ ...inp, width: 76, flex: 'none' }} />
              <input className="input num" inputMode="numeric" placeholder="단가(원)" aria-label="단가"
                value={it.unit_price ? Number(it.unit_price).toLocaleString('ko-KR') : ''}
                onChange={(e) => setItem(i, 'unit_price', digits(e.target.value))} style={{ ...inp, textAlign: 'right' }} />
            </div>
            <div className="small num" style={{ textAlign: 'right', marginTop: 6, fontWeight: 700 }}>{won((Number(it.qty) || 0) * (Number(it.unit_price) || 0))}</div>
          </div>
        ))}
        {f.items.length < 12 && (
          <button type="button" className="btn sm" style={{ marginTop: 8 }}
            onClick={() => setF((o) => ({ ...o, items: [...o.items, { service: o.items[o.items.length - 1]?.service || 'udj', name: '', spec: '', qty: 1, unit_price: 0 }] }))}>+ 품목 더하기</button>
        )}
        <div className="card card-pad" style={{ marginTop: 10 }}>
          <div className="row"><span className="grow">합계</span><b className="num" style={{ fontSize: 18 }}>{won(total)}</b></div>
          <div className="tiny muted" style={{ textAlign: 'right' }}>공급가액 {won(supply)} · 부가세 {won(total - supply)}</div>
        </div>

        <div className="section-title">{isR ? '받은 돈' : '견적'}</div>
        <div className="card card-pad">
          <label className="field" style={{ marginTop: 0 }}><span>발행일</span>
            <input className="input" type="date" value={f.issue_date} onChange={(e) => set('issue_date', e.target.value)} style={inp} /></label>
          {isR ? (
            <>
              <label className="field"><span>받은 날</span>
                <input className="input" type="date" required max={today()} value={f.paid_on} onChange={(e) => set('paid_on', e.target.value)} style={inp} /></label>
              <label className="field"><span>결제 방법</span>
                <select className="input" value={f.pay_method} onChange={(e) => set('pay_method', e.target.value)} style={inp}>
                  {PAY.map((p) => <option key={p}>{p}</option>)}
                </select></label>
            </>
          ) : (
            <label className="field"><span>유효 기간(일)</span>
              <input className="input" type="number" min="1" max="365" value={f.valid_days} onChange={(e) => set('valid_days', e.target.value)} style={inp} /></label>
          )}
          <label className="field" style={{ marginBottom: 0 }}><span>비고 (문서 아래에 그대로 찍힙니다)</span>
            <textarea className="input" rows={2} maxLength={500} value={f.note} onChange={(e) => set('note', e.target.value)} style={inp} /></label>
          {f.source && <div className="tiny muted" style={{ marginTop: 8 }}>불러온 곳: {f.source}</div>}
        </div>

        {err && <div className="notice bad small" style={{ marginTop: 12 }}>{err}</div>}
        <button className="btn primary block" style={{ marginTop: 14 }} disabled={busy}>{busy ? '발행하는 중…' : `${KIND[f.kind]} 발행`}</button>
      </form>
    </>
  )
}
