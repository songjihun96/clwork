import { useState } from 'react'
import { ago, api, CATEGORY_NAME, Switch, toast, Top, useData, useRoute, when } from '../lib.jsx'
import { InstallGuide, isStandalone, PushCard } from './Push.jsx'

const SENT = { sent: '보냄', grouped: '묶어 보냄', failed: '실패', skipped: '건너뜀', queued: '대기' }

export default function Settings({ me, reloadMe }) {
  const route = useRoute()
  const welcome = route.includes('welcome=1')
  const { data: m, reload, setData } = useData('/me')
  const [busy, setBusy] = useState('')

  if (!m) return <><Top title="설정" /><div className="page muted">불러오는 중…</div></>

  const setPref = async (cat, key, value) => {
    const cur = m.prefs[cat]
    const next = { ...cur, [key]: value }
    setData({ ...m, prefs: { ...m.prefs, [cat]: next } })
    try { await api('/me/prefs', { method: 'PUT', body: { category: cat, sms: next.sms, push: next.push } }) } catch (e) { toast(e.message); reload() }
  }
  const setSetting = async (body) => {
    setData({ ...m, ...body })
    try { await api('/me/settings', { method: 'PUT', body }) } catch (e) { toast(e.message); reload() }
  }
  const test = async (kind) => {
    setBusy(kind)
    try { await api(`/me/test-${kind}`, { method: 'POST' }); toast(kind === 'sms' ? '시험 문자를 보냈습니다' : '시험 알림을 보냈습니다') } catch (e) { toast(e.message) } finally { setBusy('') }
  }
  const logout = async () => {
    await api('/auth/logout', { method: 'POST' }).catch(() => {})
    window.dispatchEvent(new CustomEvent('ops-logout'))
  }

  return (
    <>
      <Top title="설정" sub={`${m.name} · ${m.phone}${m.role === 'owner' ? ' · 대표 관리자' : ''}`} />
      <div className="page">
        {welcome && <div className="notice small" style={{ marginBottom: 12 }}>
          번호 등록이 끝났습니다. {isStandalone() ? '아래에서 앱 알림을 켜 주세요.' : '먼저 홈 화면에 추가한 뒤, 거기서 열어 앱 알림을 켜 주세요.'}
          {!isStandalone() && <InstallGuide />}
        </div>}

        <div className="section-title">이 휴대폰</div>
        <PushCard pushKey={m.push_key} onChange={reload} />
        <div className="btns" style={{ marginTop: 8 }}>
          <button className="btn sm" disabled={!!busy || !m.push_devices} onClick={() => test('push')}>시험 앱 알림</button>
          <button className="btn sm" disabled={!!busy} onClick={() => test('sms')}>시험 문자</button>
          <span className="tiny muted" style={{ alignSelf: 'center' }}>알림 켠 기기 {m.push_devices}대 · 오늘 문자 {m.sms_today}통</span>
        </div>
        {!m.sms_ready && <div className="notice warn small" style={{ marginTop: 8 }}>문자 발송 설정이 없어 문자가 나가지 않습니다.</div>}

        <div className="section-title">무엇을 어떻게 받을지</div>
        <div className="card">
          <div className="pref-head"><span>알림</span><span>문자</span><span>앱</span></div>
          {m.categories.map((c) => (
            <div key={c.id} className="pref">
              <div>
                <div style={{ fontWeight: 600 }}>{c.name}</div>
                <div className="tiny muted">{c.desc}</div>
              </div>
              <Switch label={`${c.name} 문자`} on={m.prefs[c.id]?.sms} onChange={(v) => setPref(c.id, 'sms', v)} />
              <Switch label={`${c.name} 앱 알림`} on={m.prefs[c.id]?.push} onChange={(v) => setPref(c.id, 'push', v)} />
            </div>
          ))}
        </div>

        <div className="section-title">문자 받는 방법</div>
        <div className="card">
          <div className="pref" style={{ gridTemplateColumns: '1fr auto' }}>
            <div><div style={{ fontWeight: 600 }}>복구 알림도 받기</div><div className="tiny muted">멈춤·오류 급증 등이 정상으로 돌아오면 한 번 더 알림</div></div>
            <Switch label="복구 알림" on={m.recovery} onChange={(v) => setSetting({ recovery: v })} />
          </div>
          <div className="pref" style={{ gridTemplateColumns: '1fr auto' }}>
            <div><div style={{ fontWeight: 600 }}>밤(23시~7시)엔 멈춤만 문자</div><div className="tiny muted">그 시간 다른 문자는 보내지 않고 앱 알림만</div></div>
            <Switch label="조용한 시간" on={m.quiet_night} onChange={(v) => setSetting({ quiet_night: v })} />
          </div>
          <div className="pref" style={{ gridTemplateColumns: '1fr auto' }}>
            <div><div style={{ fontWeight: 600 }}>하루 문자 한도</div><div className="tiny muted">넘으면 그날은 앱 알림만(1분 안에 몰린 알림은 한 통으로 묶음)</div></div>
            <select className="input" style={{ width: 96, fontSize: 15, padding: '6px 8px' }} value={m.sms_daily_cap}
              onChange={(e) => setSetting({ sms_daily_cap: Number(e.target.value) })}>
              {[10, 20, 40, 80, 150].map((v) => <option key={v} value={v}>{v}통</option>)}
            </select>
          </div>
        </div>

        <PhoneChange me={m} onDone={() => { reload(); reloadMe() }} />
        <Members me={m} />
        <Log />

        <div style={{ marginTop: 24 }}>
          <button className="btn block danger" onClick={logout}>로그아웃</button>
        </div>
        <p className="tiny muted" style={{ textAlign: 'center', marginTop: 16 }}>운영실 · ops.ggm.kr</p>
      </div>
    </>
  )
}

function PhoneChange({ me, onDone }) {
  const [open, setOpen] = useState(false)
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(false)
  const [err, setErr] = useState('')
  const send = async () => {
    setErr('')
    try { await api('/me/phone/code', { method: 'POST', body: { phone } }); setSent(true) } catch (e) { setErr(e.message) }
  }
  const verify = async () => {
    setErr('')
    try { await api('/me/phone/verify', { method: 'POST', body: { phone, code } }); toast('번호를 바꿨습니다'); setOpen(false); setSent(false); onDone() } catch (e) { setErr(e.message) }
  }
  return (
    <>
      <div className="section-title">내 번호 <button className="btn sm" style={{ marginLeft: 'auto' }} onClick={() => setOpen(!open)}>{open ? '닫기' : '바꾸기'}</button></div>
      <div className="card card-pad">
        <div className="small">{me.phone} — 로그인 인증번호와 문자 알림이 이 번호로 갑니다.</div>
        {open && <div style={{ marginTop: 10 }}>
          <div className="row">
            <input className="input" type="tel" inputMode="numeric" placeholder="새 번호" value={phone} onChange={(e) => setPhone(e.target.value)} />
            <button className="btn" onClick={send} disabled={phone.replace(/\D/g, '').length < 10}>인증</button>
          </div>
          {sent && <div className="row" style={{ marginTop: 8 }}>
            <input className="input code" inputMode="numeric" maxLength={6} placeholder="인증번호" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
            <button className="btn primary" onClick={verify} disabled={code.length !== 6}>확인</button>
          </div>}
          {err && <div className="err">{err}</div>}
        </div>}
      </div>
    </>
  )
}

function Members({ me }) {
  const { data, reload } = useData('/members')
  const [name, setName] = useState('')
  const [role, setRole] = useState('member')
  const [link, setLink] = useState('')
  const owner = me.role === 'owner'
  const invite = async (e) => {
    e.preventDefault()
    try {
      const r = await api('/invites', { method: 'POST', body: { name, role } })
      setLink(r.url); setName(''); reload()
    } catch (x) { toast(x.message) }
  }
  const share = async () => {
    const text = `운영실 초대 링크입니다. 72시간 안에 휴대폰에서 열어 번호를 등록해 주세요.\n${link}`
    if (navigator.share) { navigator.share({ title: '운영실 초대', text }).catch(() => {}) } else {
      await navigator.clipboard.writeText(link).catch(() => {}); toast('링크를 복사했습니다')
    }
  }
  const remove = async (m) => {
    if (!confirm(`${m.name}님을 운영실에서 뺄까요? 로그인과 모든 알림이 멈춥니다.`)) return
    await api(`/members/${m.id}`, { method: 'DELETE' }).catch((e) => toast(e.message)); reload()
  }
  const dropInvite = async (i) => { await api(`/invites/${i.id}`, { method: 'DELETE' }); reload() }
  return (
    <>
      <div className="section-title">사람</div>
      <div className="card list">
        {data && data.members.map((m) => (
          <div key={m.id} className="item">
            <div className="grow">
              <div className="title">{m.name}{m.role === 'owner' ? ' · 대표' : ''}{!m.active ? ' (꺼짐)' : ''}</div>
              <div className="tiny muted">{m.phone} · 알림 기기 {m.devices}대 · 로그인 {m.last_login_at ? ago(m.last_login_at) : '없음'}</div>
            </div>
            {owner && m.id !== me.id && <button className="btn sm danger" onClick={() => remove(m)}>빼기</button>}
          </div>
        ))}
        {data && data.invites.map((i) => (
          <div key={i.id} className="item">
            <div className="grow"><div className="title">{i.name} (초대 대기)</div><div className="tiny muted">{when(i.expires_at)}까지</div></div>
            <button className="btn sm" onClick={() => dropInvite(i)}>취소</button>
          </div>
        ))}
      </div>
      {owner && <div className="card card-pad" style={{ marginTop: 8 }}>
        <form onSubmit={invite} className="row">
          <input className="input" style={{ fontSize: 15 }} placeholder="초대할 사람 이름" value={name} onChange={(e) => setName(e.target.value)} />
          <select className="input" style={{ width: 92, fontSize: 14, padding: '10px 6px' }} value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="member">일반</option><option value="owner">대표</option>
          </select>
          <button className="btn primary" disabled={!name.trim()}>초대</button>
        </form>
        {link && <div className="notice small" style={{ marginTop: 10, wordBreak: 'break-all' }}>
          {link}
          <div className="btns" style={{ marginTop: 8 }}><button className="btn sm primary" onClick={share}>카톡 등으로 보내기</button></div>
          <div className="tiny muted" style={{ marginTop: 6 }}>받은 사람이 링크를 열어 자기 번호를 인증하면 등록됩니다(72시간, 한 번만).</div>
        </div>}
      </div>}
    </>
  )
}

function Log() {
  const [open, setOpen] = useState(false)
  const { data } = useData(open ? '/me/notifications?limit=60' : '')
  return (
    <>
      <div className="section-title">내게 보낸 알림 <button className="btn sm" style={{ marginLeft: 'auto' }} onClick={() => setOpen(!open)}>{open ? '접기' : '보기'}</button></div>
      {open && <div className="card list">
        {data && data.items.length === 0 && <div className="empty">아직 없습니다</div>}
        {data && data.items.map((x) => (
          <div key={x.id} className="item">
            <div className="grow">
              <div className="tiny muted">{x.channel === 'sms' ? '문자' : '앱'} · {CATEGORY_NAME[x.category] || x.category} · {SENT[x.status] || x.status}{x.error ? ` (${x.error})` : ''}</div>
              <div className="small ellipsis">{x.title}</div>
            </div>
            <span className="tiny muted">{ago(x.created_at)}</span>
          </div>
        ))}
      </div>}
    </>
  )
}
