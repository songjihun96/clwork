import React, { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, openFile, qs } from '../api.js'
import {
  Avatar, CertBadge, Chk, Field, Icon, Loading, MARKS, MarkBadge, TRACKS, TRACK_IC, TRACK_ICON, TrBadge, closeModal, copyText, dlabel, errToast, fsize, openModal,
  pad2, pbar, todayL, toast, useApp, useBusy, useLoad, won, perMonth, ytOk,
} from '../ui.jsx'
import { PricingCards, ProRequest, certPerks } from './Public.jsx'
import { NewsLink, openProfile } from './Profile.jsx'
import { AccountBox, NoticeBar, PostingInfo } from './Teacher.jsx'

const Lock = ({ children }) => <div className="lock" style={{ marginTop: 10 }}>{children}</div>

/* ---------- 보류 7일째 알림(로그인 뒤 한 번) ---------- */
let popupChecked = false
export function RetryPopupOnce() {
  const nav = useNavigate()
  useEffect(() => {
    if (popupChecked) return
    popupChecked = true
    api.get('/api/instructor/popup').then((r) => {
      if (!r.retry.length) return
      openModal(<div style={{ textAlign: 'center', padding: '6px 4px' }}>
        <div style={{ fontSize: 40, lineHeight: 1 }}>🎬</div>
        <h3 style={{ margin: '10px 0 6px' }}>시강 영상을 다시 올릴 수 있어요</h3>
        <p className="small muted" style={{ margin: '0 0 12px' }}>보류된 지 {r.cooldown}일이 지났어요. 새 영상으로 다시 도전해보세요.</p>
        <div className="row" style={{ justifyContent: 'center', gap: 6, marginBottom: 14 }}>{r.retry.map((n) => <span key={n} className="chip">{n}</span>)}</div>
        {!r.pro && <div className="lock small" style={{ marginBottom: 12, textAlign: 'left' }}>인증강사는 프로 회원만 도전할 수 있어요. 프로를 시작하면 바로 올릴 수 있어요.</div>}
        <div className="row" style={{ justifyContent: 'center' }}><button className="btn" onClick={closeModal}>나중에</button><button className={'btn ' + (r.pro ? 'pri' : 'acc')} onClick={() => { closeModal(); nav(r.pro ? '/i/cert' : '/i/plan') }}>{r.pro ? '지금 영상 올리기' : '프로 시작하기'}</button></div></div>)
    }).catch(() => {})
  }, []) // eslint-disable-line
  return null
}

/* ---------- 프로필 완성 안내 (서버에 저장된 값 기준) ---------- */
const GUIDE_ITEMS = [
  ['fields', '전문분야', true], ['regions', '강의 가능 지역', true], ['startYear', '강의 시작 연도', true], ['birth6', '생년월일 앞 6자리', true],
  ['photo', '프로필 사진', false], ['appeal', '나를 어필하는 한 문장', false], ['strengths', '나의 강점', false], ['careers', '주요 경력', false],
]
function guideState(d, fields) {
  const s = (v) => String(v || '').trim() !== ''
  const hasTr = (tr) => (d.fields || []).some((id) => fields.find((x) => x.id === id)?.tr === tr) || (d.etc?.[tr] || []).some(s)
  const mid = hasTr('mid'), voc = hasTr('voc')
  const done = {
    fields: mid || voc, regions: !!d.regionsAll || (d.regions || []).length > 0, startYear: d.startYear != null && d.startYear !== '',
    birth6: /^\d{6}$/.test(d.birth6 || ''), photo: !!d.photo, appeal: s(d.appeal), strengths: s(d.strengths), careers: (d.careers || []).some(s),
  }
  // 생년월일은 방침 시행일(birth6Open)부터만 칸이 있다 — 그 전에는 목록에서 뺀다
  const items = GUIDE_ITEMS.filter(([key]) => key !== 'birth6' || d.birth6Open).map(([key, label, required]) => ({ key, label, required, done: done[key] }))
  const n = items.filter((x) => x.done).length
  return { items, percent: Math.round((n / items.length) * 100), fresh: typeof d.profileSaved === 'boolean' ? !d.profileSaved : d.startYear == null, mid, voc } // 항목마다 같은 비중, 처음 가입 = 프로필을 한 번도 저장 안 함
}
function ProfileGuide({ d, uid }) {
  const { fields } = useApp()
  const key = 'gangsa.pfGuide.fold.' + uid
  const [fold, setFold] = useState(() => { try { return localStorage.getItem(key) === '1' } catch (e) { return false } })
  const g = useMemo(() => guideState(d, fields), [d, fields])
  if (g.percent >= 100) return null
  const toggle = () => { const v = !fold; setFold(v); try { v ? localStorage.setItem(key, '1') : localStorage.removeItem(key) } catch (e) { /* 저장 안 돼도 괜찮음 */ } }
  const go = (k) => {
    const el = document.getElementById('pf-' + k); if (!el) return
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    try { el.animate([{ boxShadow: '0 0 0 4px var(--acc)', background: 'var(--accL)' }, { boxShadow: '0 0 0 4px var(--acc)', background: 'var(--accL)', offset: 0.6 }, { boxShadow: '0 0 0 0 transparent', background: 'transparent' }], { duration: 2200, easing: 'ease-out' }) } catch (e) { /* 강조 없이 이동만 */ }
    const inp = el.querySelector('input:not([disabled]):not([type=file]), textarea'); if (inp) setTimeout(() => inp.focus({ preventScroll: true }), 500)
  }
  const missReq = g.items.some((x) => x.required && !x.done)
  const warn = !g.mid && !g.voc ? '아직 선생님께 보이지 않아요. 전문분야를 골라 저장하면 선생님 검색에 나와요.' : missReq ? '필수 항목을 채워 주세요.' : ''
  const oneTr = g.mid !== g.voc ? `${TRACKS[g.mid ? 'voc' : 'mid']} 선생님께는 보이지 않아요. ${TRACKS[g.mid ? 'voc' : 'mid']}용 분야도 고르면 함께 보여요.` : ''
  return <div className="card" style={{ marginBottom: 14, borderColor: 'var(--pri)' }} aria-label="프로필 완성 안내">
    <div className="row between" style={{ flexWrap: 'nowrap', gap: 10 }}>
      <div style={{ minWidth: 0 }}><b>{g.fresh ? '👋 강사잇다에 오신 걸 환영해요! 프로필부터 채워 볼까요?' : '조금만 더 채워 볼까요?'}</b>
        <div className="tiny muted">프로필 완성도 <b style={{ color: 'var(--pri)' }}>{g.percent}%</b> · 저장한 내용 기준</div></div>
      <button type="button" className="btn sm" onClick={toggle} aria-expanded={!fold}>{fold ? '펼치기' : '접기'}</button></div>
    <div className="pbar" style={{ marginTop: 10 }}><i style={{ width: g.percent + '%' }} /></div>
    {!fold && <>
      {warn && <div className="small" style={{ marginTop: 10, color: 'var(--red)', fontWeight: 700 }}>⚠️ {warn}</div>}
      {oneTr && <div className="small muted" style={{ marginTop: 6 }}>ℹ️ {oneTr}</div>}
      <div className="grid g2" style={{ marginTop: 10, gap: 6 }}>{g.items.map((x) => <button key={x.key} type="button" className="btn sm" onClick={() => go(x.key)} aria-label={`${x.label}${x.required ? ' (필수)' : ''} ${x.done ? '완료' : '아직 안 채움'} · 그 칸으로 이동`} style={{ textAlign: 'left', ...(x.done ? { color: 'var(--sub)' } : {}) }}>
        <span aria-hidden="true">{x.done ? '✅' : '⬜'}</span> <span style={x.done ? { textDecoration: 'line-through' } : null}>{x.label}</span>{x.required && <em style={{ color: 'var(--red)', fontStyle: 'normal' }}> *</em>}</button>)}</div>
      <div className="tiny muted" style={{ marginTop: 8 }}>항목을 누르면 그 칸으로 이동해요. 채운 뒤 <b>프로필 저장</b>을 눌러야 반영돼요.</div></>}
  </div>
}

/* ---------- 내 프로필 ---------- */
export function IProfile() {
  const { fields, regions, settings, refreshMe, me } = useApp()
  const nav = useNavigate()
  const [d, reload, err] = useLoad('/api/instructor/profile')
  const [f, setF] = useState(null)
  const [tab, setTab] = useState('mid')
  const [busy, run] = useBusy()
  const MAX = settings.limits.maxFields
  useEffect(() => { if (d) setF({ ...d, birth6: d.birth6 || '', etc: { mid: [...d.etc.mid], voc: [...d.etc.voc] }, videos: [...d.videos, '', '', ''].slice(0, settings.limits.proVideos) }) }, [d]) // eslint-disable-line
  if (!d || !f) return <Loading err={err} />
  const pro = d.pro
  const cnt = (tr) => f.fields.filter((id) => fields.find((x) => x.id === id)?.tr === tr).length + f.etc[tr].filter((x) => x.trim()).length
  const togField = (id, tr, on) => {
    if (on && cnt(tr) >= MAX) { toast(`${TRACKS[tr]}용 분야는 기타를 포함해 최대 ${MAX}개까지 고를 수 있어요`); return }
    setF({ ...f, fields: on ? [...f.fields, id] : f.fields.filter((x) => x !== id) })
  }
  const setEtc = (tr, list) => setF({ ...f, etc: { ...f.etc, [tr]: list } })
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const cy = f.startYear ? new Date().getFullYear() - (+f.startYear) : null
  const photo = (e) => run(async () => {
    const file = e.target.files[0]; if (!file) return
    const fd = new FormData(); fd.append('photo', file)
    await api.form('/api/instructor/photo', fd); toast('사진을 바꿨어요'); reload(); refreshMe()
  })
  const save = () => run(async () => {
    await api.put('/api/instructor/profile', { ...f, startYear: f.startYear ? +f.startYear : null, etc: { mid: f.etc.mid.filter((x) => x.trim()), voc: f.etc.voc.filter((x) => x.trim()) }, videos: f.videos.filter((v) => v.trim()) })
    toast('프로필을 저장했어요'); reload(); refreshMe()
  })
  return <><NoticeBar list={d.notices} />
    <ProfileGuide d={d} uid={me?.id ?? d.id} />
    {!pro && <div className="banner info">👀 이번 주 선생님 <b>{d.weekViews}명</b>이 내 프로필을 봤어요. <Link to="/i/stats">통계 보기 →</Link></div>}
    <div className="page-title"><h1>내 프로필</h1><button className="btn" onClick={() => openProfile(0, 'instructor')}>선생님께 보이는 화면 미리보기</button></div>
    <div className="card">
      <div id="pf-photo" className="row" style={{ alignItems: 'flex-start', gap: 18, borderRadius: 10 }}><Avatar p={{ photo: d.photo }} size={96} /><div><label className="f" style={{ margin: 0 }}><span>프로필 사진</span><input type="file" accept="image/jpeg,image/png" onChange={photo} /></label><div className="help">정면 사진 권장 · jpg·png · 자동으로 800px로 줄여서 저장해요</div></div></div>
      <div className="grid g2" style={{ marginTop: 16 }}><Field label="이름" req><input className="in" value={f.name} onChange={set('name')} /></Field>
        <Field label="로그인 이메일" help="로그인에 쓰는 주소예요. 선생님께 보이는 연락 메일은 아래 연락처에서 바꿀 수 있어요."><input className="in" value={d.loginEmail} disabled /></Field></div>

      <div id="pf-fields" className="f" style={{ borderRadius: 10 }}><span>전문분야 <em>*</em> <span className="muted" style={{ fontWeight: 400 }}>(중학교·직업계고 탭마다 최대 {MAX}개)</span></span><div className="field-tip">💡 다재다능하신 거 다 알아요! 그래도 <b>"이건 내가 제일 잘한다"</b> 싶은 분야를 탭마다 딱 {MAX}개만 골라주세요. 중학교 탭에서 고른 분야는 <b>중학교 선생님</b>에게, 직업계고 탭에서 고른 분야는 <b>직업계고 선생님</b>에게 보여요 😉</div>
        <div className="tr-seg pf-seg" style={{ margin: '10px 0' }}>{['mid', 'voc'].map((tr) => <button type="button" key={tr} className={tab === tr ? 'on' : ''} onClick={() => setTab(tr)}><Icon name={TRACK_ICON[tr]} size={17} />{TRACKS[tr]}용 분야 <span className={'pf-n' + (cnt(tr) >= MAX ? ' full' : '')}><b className="pf-cnt">{cnt(tr)}</b>/{MAX}</span></button>)}</div>
        <div className="pf-grp"><div className="checks">{fields.filter((x) => x.tr === tab).map((x) => <Chk key={x.id} on={f.fields.includes(x.id)} onChange={(v) => togField(x.id, tab, v)}>{x.name}</Chk>)}</div>
          <div className="etc-box"><div className="small" style={{ marginBottom: 8 }}><b>✏️ 기타 (직접 입력)</b> <span className="tiny muted">목록에 없는 {TRACKS[tab]} 분야를 여러 개 적을 수 있어요</span></div>
            {f.etc[tab].map((n, i) => <div key={i} className="row etc-row" style={{ gap: 6, flexWrap: 'nowrap', marginBottom: 6 }}><input className="in" maxLength={20} placeholder={`목록에 없는 분야 이름 (예: ${tab === 'mid' ? '유튜브 크리에이터 체험' : '취업 포트폴리오 디자인'})`} value={n} onChange={(e) => setEtc(tab, f.etc[tab].map((x, j) => j === i ? e.target.value : x))} style={{ maxWidth: 320 }} /><button type="button" className="btn sm" title="지우기" onClick={() => setEtc(tab, f.etc[tab].filter((_, j) => j !== i))}>✕</button></div>)}
            <button type="button" className="btn sm" onClick={() => { if (cnt(tab) >= MAX) { toast(`${TRACKS[tab]}용 분야는 기타를 포함해 최대 ${MAX}개까지예요. 다른 분야를 빼고 추가해주세요`); return } setEtc(tab, [...f.etc[tab], '']) }}>+ 기타 분야 추가</button></div></div>
        <div className="tiny muted" style={{ marginTop: 6 }}>✏️ 기타 분야도 탭마다 {MAX}개 안에 함께 세요. 선생님은 검색창으로 찾을 수 있고, 많이 쓰이는 분야는 운영진이 정식 분야로 추가해드려요. 인증강사 심사는 정식 분야만 받을 수 있어요.</div>
        <div className="tiny muted" style={{ marginTop: 6 }}>{['mid', 'voc'].map((tr) => `${TRACKS[tr]}: ${[...f.fields.filter((id) => fields.find((x) => x.id === id)?.tr === tr).map((id) => fields.find((x) => x.id === id).name), ...f.etc[tr].filter((x) => x.trim()).map((n) => '기타: ' + n)].join(', ') || '아직 없음'}`).join(' · ')}</div></div>

      <div className="grid g2"><Field id="pf-startYear" label="강의 시작 연도" req><input className="in" type="number" min="1970" max={new Date().getFullYear()} placeholder="예: 2015" value={f.startYear || ''} onChange={set('startYear')} /><span className="calc">{cy != null && cy >= 0 && f.startYear > 1950 ? `강의경력 ${cy < 1 ? '1년 미만' : cy + '년'}` : '시작 연도를 넣으면 경력이 계산돼요'}</span></Field>
        {d.birth6Open && <Field id="pf-birth6" label="생년월일 앞 6자리" req help="예: 850312 · 본인 확인(동명이인 구분)에만 쓰고 선생님께는 보이지 않아요"><input className="in" inputMode="numeric" autoComplete="off" placeholder="YYMMDD" value={f.birth6} onChange={(e) => setF({ ...f, birth6: e.target.value.replace(/\D/g, '').slice(0, 6) })} /></Field>}
        <div className="f"><span>사업자 여부 <em>*</em></span><div className="checks"><Chk type="radio" name="pf-biz" on={f.biz === 'biz'} onChange={() => setF({ ...f, biz: 'biz' })}>사업자</Chk><Chk type="radio" name="pf-biz" on={f.biz !== 'biz'} onChange={() => setF({ ...f, biz: 'nonbiz' })}>비사업자</Chk></div></div></div>

      <div id="pf-regions" className="f" style={{ borderRadius: 10 }}><span>강의 가능 지역 <em>*</em></span><div className="checks"><label className={'ck ' + (f.regionsAll ? 'on' : '')} style={{ fontWeight: 700 }}><input type="checkbox" checked={f.regionsAll} onChange={(e) => setF({ ...f, regionsAll: e.target.checked, regions: e.target.checked ? [] : f.regions })} /> 전국</label>
        {regions.map((r) => <Chk key={r} cls="reg" disabled={f.regionsAll} on={!f.regionsAll && f.regions.includes(r)} onChange={(v) => setF({ ...f, regions: v ? [...f.regions, r] : f.regions.filter((x) => x !== r) })}>{r}</Chk>)}</div><div className="help">전국을 선택하면 시도 선택은 비활성화돼요.</div></div>

      <Field id="pf-appeal" label="나를 어필하는 한 문장" help="검색 결과 카드에 크게 보여요 (80자)"><input className="in" maxLength={80} placeholder="예: 고등학생이 “해보고 싶다”고 말하게 만드는 강의" value={f.appeal} onChange={set('appeal')} /></Field>
      <Field id="pf-strengths" label="나의 강점"><textarea className="in" placeholder="수업 방식, 준비물, 특별한 경험 등" value={f.strengths} onChange={set('strengths')} /></Field>
      <div id="pf-careers" className="f" style={{ borderRadius: 10 }}><span style={{ display: 'block', fontWeight: 700, fontSize: 13.5, marginBottom: 6 }}>주요 경력 (최대 10개)</span><div className="grid g2">{f.careers.map((c, k) => <input key={k} className="in" placeholder={`경력 ${k + 1}`} value={c} onChange={(e) => setF({ ...f, careers: f.careers.map((x, j) => j === k ? e.target.value : x) })} />)}</div></div>

      <div className="sec"><div className="row between"><b>현장 강의 영상 (1분, 유튜브 링크)</b><span className={'badge ' + (pro ? 'pro' : 'ok')}>{pro ? `프로 · 1~${settings.limits.proVideos}개` : '프로 회원 전용'}</span></div>
        <div className="field-tip" style={{ margin: '10px 0' }}>🎬 <b>영상을 올려 주시면 좋은 이유</b><br />학교 선생님들은 섭외하기 전에 강사님의 강의를 직접 보실 기회가 많지 않아요. 1분 정도의 짧은 영상으로 <b>강의 스타일·목소리 톤·수업 분위기</b>를 미리 보여 주시면, 선생님은 우리 학생들과 잘 맞는 강의인지 안심하고 고르실 수 있고, 강사님도 강의 스타일과 잘 맞는 학교를 만나실 수 있어요.</div>
        {pro ? <><div className="grid g3" style={{ marginTop: 10 }}>{f.videos.map((v, k) => <Field key={k} label={<>현장 영상 {k + 1}{k > 0 && <span className="tiny muted" style={{ fontWeight: 400 }}> (선택)</span>}</>}><input className="in" placeholder="https://youtu.be/..." value={v} onChange={(e) => setF({ ...f, videos: f.videos.map((x, j) => j === k ? e.target.value : x) })} /></Field>)}</div><div className="tiny muted">1개만 올려도 되고, 최대 {settings.limits.proVideos}개까지 올릴 수 있어요. 유튜브 '일부 공개' 링크도 돼요.</div></>
          : <Lock>🔒 <b>현장 강의 영상은 프로 회원만 올릴 수 있어요.</b> 프로가 되면 1분 영상을 1~{settings.limits.proVideos}개까지 올려 선생님께 실제 수업 모습을 보여줄 수 있어요. {d.videos.length > 0 && '(전에 올린 영상은 지우지 않고 숨겨 두었어요.) '}<Link to="/i/plan">프로 보기</Link></Lock>}</div>

      <div className="sec"><div className="row between"><b>분야별 교육계획서</b><span className={'badge ' + (pro ? 'pro' : 'ok')}>{pro ? '프로 · 분야마다 1개' : '프로 회원 전용'}</span></div>
        <PlanEditor d={d} reload={reload} /></div>

      <div className="sec"><b>연락처</b><div className="grid g2" style={{ marginTop: 10 }}><Field label={<>이메일 <em>*</em> <span className="badge ok">인증된 선생님께 공개</span></>}><input className="in" value={f.email} onChange={set('email')} /></Field>
        <Field label={<>휴대전화 {pro ? <span className="badge ok">공개 중</span> : <span className="badge">프로 회원만 공개</span>}</>} help="섭외가 확정된 학교 선생님께는 무료 회원도 보여요"><input className="in" value={f.phone} onChange={set('phone')} /></Field></div></div>
      <button className="btn pri" disabled={busy} onClick={save}>프로필 저장</button></div>
    <AccountBox /></>
}

function PlanEditor({ d, reload }) {
  const [busy, run] = useBusy()
  if (!d.pro) return <Lock>🔒 <b>프로 회원은 고른 분야마다 교육계획서를 1개씩</b> 올려서 선생님께 미리 보여줄 수 있어요. 선생님은 계획서를 보고 바로 섭외를 결정해요. <Link to="/i/plan">프로 보기</Link></Lock>
  if (!d.plans.length) return <div className="empty small" style={{ marginTop: 10 }}>위에서 전문분야를 고르고 <b>프로필 저장</b>을 누르면, 분야마다 계획서를 올릴 수 있어요.</div>
  const up = (k, e) => run(async () => { const file = e.target.files[0]; e.target.value = ''; if (!file) return; const fd = new FormData(); fd.append('key', k); fd.append('file', file); await api.form('/api/instructor/plans', fd); toast('교육계획서를 올렸어요. 인증된 선생님이 프로필에서 볼 수 있어요'); reload() })
  const del = (k) => run(async () => { await api.del('/api/instructor/plans?key=' + encodeURIComponent(k)); toast('교육계획서를 삭제했어요'); reload() })
  return <><div className="field-tip" style={{ margin: '10px 0' }}>📄 선생님들은 <b>"이 강사가 우리 학생들에게 실제로 뭘 할까?"</b>를 가장 궁금해하세요. 분야마다 차시별 계획서를 올려두면 섭외 연락이 훨씬 빨라져요. <span className="tiny">(PDF·한글·워드·PPT, 10MB 이하 · 같은 학교급의 인증된 선생님에게만 보여요)</span></div>
    {['mid', 'voc'].map((tr) => { const l = d.plans.filter((x) => x.tr === tr); return l.length ? <div key={tr}><div className="tiny muted" style={{ margin: '10px 0 6px', fontWeight: 700 }}>{TRACK_IC[tr]} {TRACKS[tr]}용 분야</div>
      {l.map((x) => <div key={x.k} className="plan-row"><div style={{ flex: 1, minWidth: 0 }}><b className="small">{x.name}</b>{x.etc && <span className="tiny muted"> (기타)</span>}<div className={'tiny ' + (x.file ? '' : 'muted')}>{x.file ? `📎 ${x.file.name} · ${fsize(x.file.size)} · ${x.file.at} 올림` : '아직 안 올렸어요'}</div></div>
        <label className={'btn sm ' + (x.file ? '' : 'pri')} style={{ cursor: 'pointer' }}>{x.file ? '바꾸기' : '계획서 올리기'}<input type="file" hidden disabled={busy} accept=".pdf,.hwp,.hwpx,.doc,.docx,.ppt,.pptx" onChange={(e) => up(x.k, e)} /></label>
        {x.file && <><button type="button" className="btn sm" onClick={() => openFile(`/api/files/link/plan/${d.id}?key=${encodeURIComponent(x.k)}`).catch(errToast)}>받기</button><button type="button" className="btn sm red" onClick={() => del(x.k)}>삭제</button></>}</div>)}</div> : null })}
    <div className="tiny muted" style={{ marginTop: 8 }}>전문분야를 바꾸면 먼저 <b>프로필 저장</b>을 눌러주세요. 분야를 빼면 그 분야 계획서는 선생님께 보이지 않아요.</div></>
}

/* ---------- 통계 ---------- */
function Hbars({ rows }) {
  const max = Math.max(1, ...rows.map((r) => r[1]))
  return rows.length ? rows.map(([l, n]) => <div key={l} className="hrow" title={`${l}: ${n}명`}><span className="nw" style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{l}</span><div className="bar"><i style={{ width: n / max * 100 + '%' }} /></div><b>{n}</b></div>) : <p className="small muted">아직 기록이 없어요</p>
}
function StatsDetail({ s }) {
  const max = Math.max(1, ...s.weeks)
  return <><div className="card"><div className="row between"><h3 style={{ margin: 0 }}>주간 프로필 조회</h3><span className="tiny muted">최근 8주 · 선생님 수</span></div>
    <div className="wchart" style={{ marginTop: 14 }}>{s.weeks.map((n, i) => { const k = 7 - i; return <div key={i} className={'wcol ' + (k === 0 ? 'now' : '')} title={`${k === 0 ? '이번 주' : k + '주 전'}: ${n}명`}><div className="wa"><span className="wv">{n}</span><i style={{ height: n / max * 80 + '%' }} /></div><span className="wl">{k === 0 ? '이번 주' : k + '주 전'}</span></div> })}</div></div>
    <div className="grid g2" style={{ marginTop: 14, alignItems: 'start' }}>
      <div className="card"><h3 style={{ marginTop: 0 }}>어느 지역 선생님이 봤나요</h3><p className="tiny muted" style={{ marginTop: -4 }}>최근 30일 · 상위 6개 지역</p><Hbars rows={s.regions} /></div>
      <div className="card"><h3 style={{ marginTop: 0 }}>어느 학교급 선생님이 봤나요</h3><p className="tiny muted" style={{ marginTop: -4 }}>최근 30일</p><Hbars rows={s.levels} /></div></div></>
}
const FAKE = { weeks: [3, 4, 2, 5, 6, 4, 7, 5], regions: [['서울', 6], ['경기', 4], ['부산', 2]], levels: [['특성화고', 7], ['중학교', 3]] }
export function IStats() {
  const nav = useNavigate()
  const [s, , err] = useLoad('/api/instructor/stats')
  if (!s) return <Loading err={err} />
  const head = <div className="page-title"><div><h1>내 프로필 통계</h1><div className="small muted">선생님 이름과 학교는 공개하지 않고, 숫자로만 보여드려요.</div></div></div>
  if (!s.pro) return <>{head}
    <div className="card" style={{ textAlign: 'center', padding: '30px 20px' }}><div className="small muted">이번 주 내 프로필을 본 선생님</div><div style={{ fontSize: 44, fontWeight: 900, lineHeight: 1.2 }}>{s.week}명</div>
      <p className="small" style={{ margin: '8px 0 0' }}>무료 회원은 전화번호가 공개되지 않아서, 이 선생님들은 <b>이메일로만</b> 연락할 수 있었어요.</p></div>
    <div style={{ position: 'relative', marginTop: 16, minHeight: 300 }}><div style={{ filter: 'blur(6px)', pointerEvents: 'none', userSelect: 'none' }} aria-hidden="true"><StatsDetail s={FAKE} /></div>
      <div className="statlock"><div className="card" style={{ maxWidth: 420, textAlign: 'center', boxShadow: '0 12px 30px rgba(0,0,0,.12)' }}><h3>프로 회원은 이런 걸 볼 수 있어요</h3><p className="small muted">주간 조회 추이 · 어느 지역·학교급 선생님이 봤는지 · 검색에 몇 번 나왔는지</p><button className="btn acc" onClick={() => nav('/i/plan')}>프로 시작하기</button></div></div></div></>
  const diff = s.week - s.prev
  return <>{head}
    <div className="grid g4" style={{ marginBottom: 14 }}>
      <div className="stat"><span className="small muted">이번 주 조회</span><b>{s.week}명</b><span className="tiny" style={{ color: diff >= 0 ? 'var(--pri)' : 'var(--red)' }}>지난주보다 {diff >= 0 ? '+' : ''}{diff}명</span></div>
      <div className="stat"><span className="small muted">이번 주 검색 노출</span><b>{s.impr}회</b><span className="tiny muted">선생님 검색 결과에 나온 횟수</span></div>
      <div className="stat"><span className="small muted">노출 대비 조회</span><b>{s.impr ? Math.round(s.week / s.impr * 100) : 0}%</b><span className="tiny muted">검색에서 보고 눌러본 비율</span></div>
      <div className="stat"><span className="small muted">최근 30일 조회</span><b>{s.m30}명</b><span className="tiny muted">하루 평균 {(s.m30 / 30).toFixed(1)}명</span></div></div>
    <StatsDetail s={s} />
    <p className="tiny muted" style={{ marginTop: 12 }}>노출 대비 조회가 낮다면 어필 문장과 프로필 사진을 바꿔보세요. 검색 결과 카드에서 가장 먼저 보이는 부분이에요.</p></>
}

/* ---------- 인증강사 되기 ---------- */
const CHECKS = ['얼굴이 정면으로 또렷하게 보여요 (흐리거나 어둡지 않아요)', "유튜브에서 '일부 공개'로 설정했어요", '10분 안팎 분량이에요 (현장 영상이면 학생 얼굴은 가렸어요)', '제가 직접 강의한 영상이에요']
export function ICert() {
  const nav = useNavigate()
  const [d, reload, err] = useLoad('/api/instructor/certs')
  const [f, setF] = useState({ fieldId: '', title: '', url: '', intro: '' })
  const [ck, setCk] = useState([false, false, false, false])
  const [re, setRe] = useState({})
  const [busy, run] = useBusy()
  if (!d) return <Loading err={err} />
  const r = d.rule, pro = d.pro
  const fieldId = f.fieldId || (d.avail[0]?.id ?? '')
  return <><div className="page-title"><h1>학교 선생님에게 인증받은 강사 되기</h1></div>
    <div className="hero" style={{ padding: '30px 32px', marginBottom: 16 }}><div style={{ position: 'relative', zIndex: 1, maxWidth: 660 }}>
      <div className="tiny" style={{ letterSpacing: 2, opacity: 0.75, fontWeight: 700 }}>프로 회원만 · 중학교·직업계고 인증강사</div>
      <h2 style={{ fontSize: 24, fontWeight: 900, letterSpacing: -0.5, margin: '6px 0 10px' }}>학교 현장 경험이 풍부한 선생님 {r.target}명이 강사님의 10분 시강을 함께 봐드려요</h2>
      <p style={{ margin: 0 }}>강사잇다에 가입해 교사 인증을 마친 {r.minYears ? `진로·취업 업무 경력 ${r.minYears}년 이상의 ` : '현직 '}선생님 {r.target}명이, 오랫동안 교실에서 학생들을 만나 온 눈으로 강사님의 시강 영상을 보고 <b>추천 의견</b>을 남겨드려요. 강사님이 강의하실 학교가 아니라 전국의 회원 선생님들이 함께해요. <b>중학교 분야는 중학교 선생님</b>이, <b>직업계고 분야는 직업계고 선생님</b>이 맡고, 인증도 분야별로 받아요. 선생님들의 추천 점수가 <b>10점 만점에 {r.pass}점 이상</b>이고 운영진 최종 승인을 받으면 인증강사가 되어, 학교 선생님들께 <b>가장 먼저 소개</b>됩니다.</p>
    </div></div>
    <div className="field-tip" style={{ margin: '0 0 16px' }}>🎬 <b>시강 영상을 올려 주시면 좋은 이유</b><br />학교 선생님들은 섭외하기 전에 강사님의 강의를 직접 보실 기회가 많지 않아요. 10분 시강 영상으로 <b>강의 스타일·말투·수업 흐름</b>을 미리 보여 주시면, 선생님들은 우리 학생들과 잘 맞는 강의인지 안심하고 살펴보실 수 있고, 강사님도 강의를 믿고 맡겨 주실 학교를 더 쉽게 만나실 수 있어요.</div>
    <div className="perk-box"><div className="row between" style={{ marginBottom: 10 }}><h3 style={{ margin: 0 }}>인증강사가 되면 이런 혜택이 있어요</h3>{pro ? <span className="badge pro">PRO 이용 중 · 도전 가능</span> : <Link className="small" to="/i/plan">프로 회원만 도전할 수 있어요 →</Link>}</div>
      <div className="grid g3">{certPerks().map((x) => <div key={x[1]} className="perk"><div className="perk-ic">{x[0]}</div><b>{x[1]}</b><p className="small muted" style={{ margin: '4px 0 0' }}>{x[2]}</p></div>)}</div>
      <div className="tiny muted" style={{ marginTop: 10 }}>프로가 끝나면 인증 표시와 맨 위 노출이 잠시 꺼지고, 프로를 다시 시작하면 바로 돌아와요.</div></div>
    <div className="step-flow" style={{ marginBottom: 16 }}>{[['① 영상 올리기', '분야마다 10분 시강 1개'], ['② 운영진 영상 확인', '얼굴·화질·소리 확인 (1~2일)'], [`③ 선생님 ${r.target}명 추천`, `1~10점과 의견 · 최대 ${r.days}일`], ['④ 인증 완료', '인증 표시 · 검색 우선 노출']].map((x) => <div key={x[0]}><b>{x[0]}</b><span className="tiny muted">{x[1]}</span></div>)}</div>
    <div className="grid g2" style={{ alignItems: 'start' }}>
      <div className="card"><h3>영상은 이렇게 찍어주세요</h3><ul className="rule-list small">
        <li><b>실제 학교 강의 현장 영상도 좋아요.</b> 따로 찍지 않아도 수업 장면 중 <b>10분 안팎</b>을 잘라서 올리면 돼요. 학생 얼굴이 나오면 <b>모자이크하거나 뒷모습만</b> 나오게 해주세요.</li>
        <li><b>얼굴이 정면으로 또렷하게</b> 보이게 찍어주세요. 화면이 흐리거나 어두우면 선생님들이 강의를 살펴보시기 어려워서, 다시 올려 주시길 부탁드릴 수 있어요.</li>
        <li>밝은 곳에서, 가능하면 <b>1080p 이상</b> 화질로 찍어주세요.</li>
        <li>목소리가 잘 들리도록 <b>마이크 사용을 추천</b>드려요. 마이크를 쓰기 어렵다면 <b>소리가 최대한 잘 녹음되게</b> 촬영해주세요 (조용한 곳에서, 카메라를 가까이 두고).</li>
        <li>유튜브에 <b>'일부 공개'</b>로 올린 뒤 링크를 붙여 넣어주세요. '비공개'로 올리면 선생님들이 볼 수 없어요.</li>
        <li>자신 있는 분야마다 <b>영상을 따로</b> 올려주세요. 인증도 분야별로 받아요.</li></ul></div>
      <div className="card"><h3>점수는 공개되지 않아요</h3><p className="small">누가 몇 점을 줬는지, 어떤 의견을 썼는지는 강사님께 보여드리지 않아요. 선생님들이 부담 없이 솔직하게 추천할 수 있게 하려는 거예요.</p><p className="small" style={{ marginBottom: 0 }}>강사님께는 <b>몇 명이 추천했는지</b>와 <b>최종 결과</b>만 알려드려요. 이번에 인증받지 못해도 <b>{r.cooldown}일 뒤</b>에 새 영상으로 다시 도전할 수 있고, 그날이 되면 알림창과 메일로 알려드려요.</p></div></div>
    <h3 style={{ marginTop: 24 }}>내 인증 현황</h3>
    {d.items.length ? d.items.map((c) => <div key={c.id} className="card" style={{ marginBottom: 10 }}><div className="row between"><div><TrBadge tr={c.tr} /><span className="chip">{c.field}</span> <b>{c.title}</b></div><CertBadge s={c.status} /></div>
      <div className="tiny muted" style={{ marginTop: 4 }}>{c.createdAt} 신청 · <a href={c.url} target="_blank" rel="noopener noreferrer">내 영상 보기</a></div>
      {c.status === 'reviewing' && pbar(c.n, r.target)}
      {c.status === 'screening' && <p className="small muted" style={{ margin: '8px 0 0' }}>운영진이 영상을 확인하고 있어요. 확인이 끝나면 선생님들께 공개돼요.</p>}
      {c.status === 'ready' && <p className="small muted" style={{ margin: '8px 0 0' }}>선생님 {r.target}명의 추천이 모두 끝났어요. 결과를 정리하고 있어요.</p>}
      {c.status === 'certified' && <><p className="small" style={{ margin: '8px 0 0', color: 'var(--pri)' }}><b>{c.decidedAt} 인증 완료.</b> 선생님들이 이 분야 강사를 찾을 때 강사님이 먼저 보여요.</p>{!pro && <div className="lock small" style={{ marginTop: 8 }}>프로 기간이 끝나서 <b>인증 표시와 맨 위 노출이 잠시 꺼져 있어요.</b> 프로를 다시 시작하면 바로 돌아와요. <Link to="/i/plan">프로 다시 시작하기</Link></div>}</>}
      {!pro && ['screening', 'reviewing', 'ready'].includes(c.status) && <div className="lock small" style={{ marginTop: 8 }}>프로 회원이 아니어서 <b>심사가 멈춰 있어요.</b> 프로를 시작하면 이어서 진행돼요. <Link to="/i/plan">프로 보기</Link></div>}
      {c.status === 'held' && <p className="small muted" style={{ margin: '8px 0 0' }}>이번에는 인증 기준에 닿지 못했어요. {c.coolUntil ? <><b>{c.coolUntil}</b>부터 새 영상으로 다시 올릴 수 있어요. 그날 로그인하시면 알림창으로 알려드릴게요.</> : '지금 새 영상으로 다시 올릴 수 있어요.'}</p>}
      {c.status === 'returned' && <><p className="small" style={{ margin: '8px 0 0', color: 'var(--red)' }}><b>운영진 요청:</b> {c.returnWhy || '영상을 다시 올려주세요.'}</p>
        <div className="row" style={{ marginTop: 8 }}><input className="in" style={{ maxWidth: 360 }} placeholder="새 유튜브 링크 (일부 공개)" value={re[c.id] || ''} onChange={(e) => setRe({ ...re, [c.id]: e.target.value })} />
          <button className="btn sm pri" disabled={busy} onClick={() => run(async () => { await api.post(`/api/instructor/certs/${c.id}/resubmit`, { url: re[c.id] }); toast('새 영상을 올렸어요. 운영진이 다시 확인해요'); reload() })}>새 영상 제출</button></div></>}
    </div>) : <div className="empty small">아직 신청한 분야가 없어요</div>}
    <h3 style={{ marginTop: 24 }}>시강 영상 올리기 <span className="small muted" style={{ fontWeight: 400 }}>분야마다 1개씩 · {d.avail.length ? `지금 ${d.avail.length}개 분야를 더 올릴 수 있어요` : '더 올릴 분야가 없어요'}</span></h3>
    <div className="card">{!pro ? <div className="lock" style={{ textAlign: 'center', padding: '22px 16px' }}>🔒 <b>인증강사(중학교·직업계고)는 프로 회원만 도전할 수 있어요.</b><div className="small" style={{ margin: '8px 0 12px' }}>인증받으면 선생님 검색 맨 위에 나오고, 학교 캠프를 섭외할 때 먼저 연락드려요.</div><button className="btn acc" onClick={() => nav('/i/plan')}>프로 시작하고 인증 도전하기</button></div>
      : !d.hasFields ? <div className="empty small">먼저 <Link to="/i/profile">내 프로필</Link>에서 전문분야를 골라주세요. (기타 분야는 심사할 수 없어요)</div>
        : !d.avail.length ? <div className="empty small">모든 전문분야를 신청했어요. 심사 결과를 기다려주세요.</div> : <>
          <div className="grid g2"><Field label="심사받을 분야" req help="중학교 분야는 중학교 선생님이, 직업계고 분야는 직업계고 선생님이 추천해요"><select className="in" value={fieldId} onChange={(e) => setF({ ...f, fieldId: e.target.value })}>{d.avail.map((x) => <option key={x.id} value={x.id}>[{TRACKS[x.tr]}] {x.name}</option>)}</select></Field>
            <Field label="시강 제목" req><input className="in" maxLength={60} placeholder="예: 고3 실전 면접 도입 10분" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field></div>
          <Field label="유튜브 링크 (일부 공개)" req><input className="in" placeholder="https://youtu.be/..." value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} /></Field>
          <Field label="한 줄 소개"><input className="in" maxLength={80} placeholder="선생님들께 이 수업을 한 줄로 소개해주세요" value={f.intro} onChange={(e) => setF({ ...f, intro: e.target.value })} /></Field>
          <div className="f"><b className="small" style={{ display: 'block', marginBottom: 6 }}>올리기 전에 확인해주세요 <em style={{ color: 'var(--red)', fontStyle: 'normal' }}>*</em></b><div className="grid" style={{ gap: 6 }}>{CHECKS.map((x, i) => <label key={i} className="row small" style={{ gap: 8, cursor: 'pointer', flexWrap: 'nowrap' }}><input type="checkbox" checked={ck[i]} onChange={(e) => setCk(ck.map((v, j) => j === i ? e.target.checked : v))} style={{ accentColor: 'var(--pri)' }} /> {x}</label>)}</div></div>
          <button className="btn pri" disabled={busy} onClick={() => run(async () => {
            if (!ytOk(f.url)) { toast('유튜브 링크를 넣어주세요 (https://youtu.be/... 또는 https://www.youtube.com/...)'); return }
            if (ck.some((x) => !x)) { toast('확인 항목 4개를 모두 체크해주세요'); return }
            await api.post('/api/instructor/certs', { ...f, fieldId, checked: true })
            toast('제출했어요. 운영진이 영상을 확인한 뒤 선생님들께 공개해요'); setF({ fieldId: '', title: '', url: '', intro: '' }); setCk([false, false, false, false]); reload()
          })}>시강 영상 제출</button></>}</div></>
}

/* ---------- 일정 캘린더 ---------- */
const PARTS = ['오전', '오후', '종일']
const WD = ['일', '월', '화', '수', '목', '금', '토']
export function ICal() {
  const [d, reload, err] = useLoad('/api/instructor/cal')
  const [m, setM] = useState(0)
  const [busy, run] = useBusy()
  if (!d) return <Loading err={err} />
  if (!d.pro) return <><div className="page-title"><h1>일정 캘린더 공유</h1></div>
    <div className="lock" style={{ marginBottom: 16 }}>🔒 일정 캘린더 공유는 <b>프로 회원</b> 기능이에요. <Link to="/i/plan">멤버십 보기</Link></div>
    <div className="cal-guide"><div className="cal-guide-key"><b>이런 기능이에요</b> · 강의할 수 있는 날을 올려두면, 선생님이 내 프로필에서 그 날짜를 보고 바로 신청해요.</div>
      <ol className="cal-steps"><li><b>일정 올리기</b> · 강의할 수 있는 날짜와 시간대(오전·오후·종일)를 캘린더에 올려요. <b>올린 날짜만</b> 선생님께 보이고, 비워둔 날짜는 보이지 않아요.</li><li><b>선생님 신청</b> · 선생님이 내 프로필에서 날짜를 골라 바로 신청해요.</li><li><b>연락처 전달</b> · 신청할 때 선생님이 전화번호와 학교 정보를 함께 보내줘요.</li><li><b>직접 연락</b> · 강사님이 직접 학교에 연락해서 일정을 조율해요.</li></ol></div>
    {d.bookings.length > 0 && <><h3 style={{ marginTop: 24 }}>전에 받은 신청 {d.bookings.length}건</h3>{d.bookings.map((b) => <BookCard key={b.id} b={b} reload={reload} />)}</>}</>
  const base = new Date(); base.setDate(1); base.setMonth(base.getMonth() + m)
  const y = base.getFullYear(), mo = base.getMonth(), first = new Date(y, mo, 1).getDay(), days = new Date(y, mo + 1, 0).getDate()
  const today = todayL()
  const cells = []
  for (let k = 0; k < first; k++) cells.push(<div key={'o' + k} className="d off" />)
  for (let dd = 1; dd <= days; dd++) {
    const ds = `${y}-${pad2(mo + 1)}-${pad2(dd)}`, past = ds < today
    const ss = d.slots.filter((s) => s.date === ds).sort((a, b) => PARTS.indexOf(a.part) - PARTS.indexOf(b.part))
    cells.push(<div key={ds} className={`d ${past ? 'past' : ''} ${ds === today ? 'today' : ''}`} onClick={past ? undefined : () => openModal(<SlotDay ds={ds} slots={ss} reload={reload} />)}><b>{dd}</b>{ss.map((s) => <span key={s.id} className={'slot ' + (s.state === 'open' ? '' : s.state)}>{s.part}{s.state === 'req' ? ' 신청' : s.state === 'done' ? ' 확정' : ''}</span>)}</div>)
  }
  const up = d.slots.filter((s) => s.date >= today).length
  return <><div className="page-title"><div><h1>일정 캘린더 공유</h1><div className="small muted">강의할 수 있는 날짜를 누르면 오전·오후·종일로 올릴 수 있어요. 올린 일정은 선생님들이 내 프로필에서 보고 신청해요.</div></div><button className="btn" onClick={() => openProfile(0, 'instructor')}>선생님께 보이는 화면</button></div>
    <div className="cal-guide"><div className="cal-guide-key">📌 <b>내가 올린 날짜만 선생님께 '강의 가능 일정'으로 보여요.</b> 비워둔 날짜는 선생님 화면에 아예 나오지 않아요. 비워두면 가능한 날로 보이는 게 아니니, 강의할 수 있는 날은 꼭 올려주세요.</div>
      <ol className="cal-steps"><li><b>일정 올리기</b> · 달력에서 강의 가능한 날짜를 누르고 오전·오후·종일 중 하나를 골라 올려요. 이동 가능 지역 같은 메모도 붙일 수 있어요.</li><li><b>선생님 신청</b> · 선생님이 내 프로필의 「강의 가능 일정」에서 그 날짜를 눌러 신청해요.</li><li><b>직접 연락</b> · 신청이 오면 아래 「선생님 신청」에 선생님 연락처와 학교 정보가 와요(메일로도 알려드려요). 강사님이 직접 연락해서 조율해요.</li><li><b>확정</b> · 「일정 확정」을 누르면 선생님 화면에 그 일정이 「마감」으로 바뀌고, 같은 시간대의 다른 신청은 자동으로 마감돼요.</li></ol>
      <div className="tiny muted">💡 다른 일정이 생기면 그 날짜를 눌러 지워주세요. 신청이 들어온 일정은 지울 수 없으니 「이 일정은 어려워요」를 눌러주세요. 프로필에는 가까운 날짜부터 12개까지 보여요.</div>
      <div className="tiny muted" style={{ marginTop: 4 }}>선생님 화면에는 진행 상태가 「강사 확인 중 → 연락 완료 → 확정」으로 보여요. 연락한 뒤 「연락했어요」를 눌러두면 선생님이 진행 상황을 알 수 있어요.</div></div>
    <div className="card"><div className="row between" style={{ marginBottom: 10 }}><button className="btn sm" onClick={() => setM(m - 1)} disabled={m <= 0}>‹ 이전 달</button><b style={{ fontSize: 17 }}>{y}년 {mo + 1}월</b><button className="btn sm" onClick={() => setM(m + 1)} disabled={m >= 5}>다음 달 ›</button></div>
      <div className="cal">{WD.map((w) => <div key={w} className="dow">{w}</div>)}{cells}</div>
      <div className="row small muted" style={{ marginTop: 12, gap: 14 }}><span><span className="slot">오전</span> 신청 받는 중</span><span><span className="slot req">오후 신청</span> 신청이 들어옴</span><span><span className="slot done">종일 확정</span> 확정</span><span>앞으로 올린 일정 {up}개</span></div></div>
    <h3 style={{ marginTop: 24 }}>선생님 신청 {d.bookings.length}건</h3>
    {d.bookings.length ? d.bookings.map((b) => <BookCard key={b.id} b={b} reload={reload} />) : <div className="empty small">아직 들어온 신청이 없어요</div>}</>
}
function SlotDay({ ds, slots, reload }) {
  const [part, setPart] = useState('오전'); const [memo, setMemo] = useState('')
  const [list, setList] = useState(slots)
  const [busy, run] = useBusy()
  return <><h2>{dlabel(ds)} 강의 가능 시간</h2>
    {list.length ? <div className="grid" style={{ gap: 8, margin: '10px 0 16px' }}>{list.map((s) => <div key={s.id} className="assign"><b>{s.part}</b><span className="small muted" style={{ flex: 1 }}>{s.memo}</span>{s.state === 'open' ? <button className="btn sm red" disabled={busy} onClick={() => run(async () => { await api.del('/api/instructor/slots/' + s.id); setList(list.filter((x) => x.id !== s.id)); reload() })}>삭제</button> : <span className={'badge ' + (s.state === 'done' ? 'ok' : 'wait')}>{s.state === 'done' ? '확정' : '신청 있음'}</span>}</div>)}</div> : <p className="small muted">아직 올린 일정이 없어요.</p>}
    <div className="f"><span>시간대</span><div className="checks">{PARTS.map((x) => <Chk key={x} type="radio" name="sl-part" on={part === x} onChange={() => setPart(x)}>{x}</Chk>)}</div></div>
    <Field label={<>메모 <span className="muted" style={{ fontWeight: 400 }}>(선택)</span></>}><input className="in" maxLength={40} placeholder="예: 경기 남부 이동 가능 / 캠프 가능" value={memo} onChange={(e) => setMemo(e.target.value)} /></Field>
    <button className="btn pri" disabled={busy} onClick={() => run(async () => { await api.post('/api/instructor/slots', { date: ds, part, memo }); closeModal(); toast(`${dlabel(ds)} ${part} 일정을 올렸어요`); reload() })}>이 날짜에 일정 올리기</button></>
}
function BookCard({ b, reload }) {
  const open = b.status === '신청' || b.status === '연락 완료'
  const set = async (st) => { try { await api.post('/api/instructor/bookings/' + b.id, { status: st }); toast(st === '확정' ? '일정을 확정했어요' : st === '불가' ? '선생님께 어렵다고 알렸어요' : '연락 완료로 표시했어요'); reload() } catch (e) { errToast(e) } }
  return <div className="card" style={{ marginBottom: 10 }}><div className="row between"><div><b>{dlabel(b.date)} {b.part}</b> · {b.school}</div><span className={'badge ' + (b.status === '신청' ? 'no' : b.status === '확정' ? 'ok' : b.status === '불가' ? '' : 'blue')}>{b.status === '신청' ? '새 신청' : b.status}</span></div>
    <div className="grid g4 small" style={{ marginTop: 10 }}><div><span className="tiny muted">담당 선생님</span><br />{b.teacherName}{b.level && <span className="tiny muted"> ({b.level})</span>}</div><div><span className="tiny muted">연락처</span><br /><b style={{ userSelect: 'all' }}>{b.phone}</b> <button className="btn sm" style={{ padding: '1px 7px', fontSize: 11.5 }} onClick={() => copyText(b.phone)}>복사</button></div><div><span className="tiny muted">대상</span><br />{b.target}</div><div><span className="tiny muted">주제 · 시간</span><br />{b.topic} · {b.hours}시간</div></div>
    <div className="small" style={{ marginTop: 8 }}><span className="tiny muted">학교 정보</span> {b.school}{b.addr ? ` · ${b.addr}` : ''}</div>
    {b.memo && <div className="small" style={{ marginTop: 4 }}><span className="tiny muted">요청사항</span> {b.memo}</div>}
    <div className="row" style={{ marginTop: 12, gap: 6 }}>{open ? <>{b.status === '신청' && <button className="btn sm" onClick={() => set('연락 완료')}>연락했어요</button>}<button className="btn sm pri" onClick={() => set('확정')}>일정 확정</button><button className="btn sm red" onClick={() => set('불가')}>이 일정은 어려워요</button></> : <span className="tiny muted">{b.status === '확정' ? '확정된 일정이에요. 같은 시간대의 다른 신청은 자동으로 마감됐어요.' : '선생님께 이 일정은 어렵다고 알렸어요.'}</span>}</div>
    <p className="tiny muted" style={{ margin: '8px 0 0' }}>선생님 연락처는 이 신청을 받은 강사님에게만 보여요. 일정 조율 말고 다른 용도로 쓰지 말아주세요.</p></div>
}

/* ---------- 공고 ---------- */
export function IJobs() {
  const [d, reload, err] = useLoad('/api/instructor/jobs')
  const [tr, setTr] = useState('all')
  if (!d) return <Loading err={err} />
  const list = tr === 'all' ? d.items : d.items.filter((x) => x.tr === tr)
  return <><div className="page-title"><h1>강사 모집 공고</h1><span className="muted small">{d.items.length}건 모집 중</span></div>
    <div className="tr-seg" style={{ marginBottom: 14 }}>{[['all', '전체'], ['mid', '🏫 중학교'], ['voc', '🏭 직업계고']].map(([k, l]) => <button key={k} className={tr === k ? 'on' : ''} onClick={() => setTr(k)}>{l} <b>{k === 'all' ? d.items.length : d.items.filter((x) => x.tr === k).length}</b></button>)}</div>
    {!d.pro && <div className="lock" style={{ marginBottom: 16 }}>무료 회원은 <b>한 달에 {d.limit}건</b> 지원할 수 있어요 (이번 달 {d.used}/{d.limit}건 사용). 무제한 지원과 계획서 파일 첨부는 <b>프로 멤버십</b>에서 쓸 수 있어요. <Link to="/i/plan">멤버십 보기</Link></div>}
    <AlertCard d={d} reload={reload} />
    {list.length ? list.map((x) => <div key={x.id} style={{ marginBottom: 14 }}><div className="row" style={{ marginBottom: 6 }}><TrBadge tr={x.tr} /><b>{x.title}</b>{x.fit && <span className="badge ok">내 분야</span>}{x.applied && <span className="badge blue">지원 완료</span>}</div><PostingInfo p={x} />
      <div className="row" style={{ marginTop: 8 }}>{!x.applied && <button className="btn pri sm" onClick={() => openModal(<ApplyForm x={x} d={d} onDone={reload} />)}>강의계획서 제출하기</button>}</div></div>)
      : <div className="empty">{tr === 'all' ? '지금 모집 중인 공고가 없어요' : TRACKS[tr] + ' 공고가 지금은 없어요'}</div>}</>
}
function AlertCard({ d, reload }) {
  const [on, setOn] = useState(d.alert.on)
  const [fl, setFl] = useState(d.alert.fields)
  if (!d.pro) return <div className="card" style={{ marginBottom: 16 }}><div className="row between"><b>새 공고 알림</b><span className="badge">무료 · 주 1회 이메일</span></div>
    <p className="small" style={{ margin: '6px 0 0' }}>매주 월요일 아침, 한 주 동안 올라온 내 분야 공고를 <b>{d.email}</b>로 모아서 보내드려요. 지금 내 분야 공고는 <b>{d.myFieldOpen}건</b>이에요.</p>
    <div className="lock small" style={{ marginTop: 10 }}>🔒 내 분야·지역 공고가 올라올 때마다 <b>바로 알림 메일</b>을 받아서 먼저 지원하려면 프로 회원이 필요해요. <Link to="/i/plan">프로 보기</Link></div></div>
  return <div className="card" style={{ marginBottom: 16 }}><div className="row between"><b>내 분야·지역 공고 알림 메일</b><span className="badge pro">프로</span></div>
    <p className="small muted" style={{ margin: '4px 0 10px' }}>고른 분야의 공고가 강의 가능 지역({d.region})에 올라오면 <b>{d.email}</b>로 바로 알림 메일을 보내드려요. 지금 내 분야 공고는 <b>{d.myFieldOpen}건</b>이에요.</p>
    <div className="row" style={{ gap: 8, marginBottom: 8 }}><Chk on={on} onChange={setOn}>공고 알림 메일 받기</Chk><span className="tiny muted">받는 메일 주소는 내 프로필에서 바꿀 수 있어요</span></div>
    <div className="checks" style={{ marginBottom: 10 }}>{d.myFields.length ? d.myFields.map((f) => <Chk key={f.id} on={fl.includes(f.id)} onChange={(v) => setFl(v ? [...fl, f.id] : fl.filter((x) => x !== f.id))}><span className="tiny muted">{TRACKS[f.tr]}</span> {f.name}</Chk>) : <span className="small muted">프로필에서 전문분야를 먼저 골라주세요</span>}</div>
    <button className="btn sm pri" onClick={async () => { try { await api.put('/api/instructor/alert', { on, fields: fl }); toast('알림 메일 설정을 저장했어요'); reload() } catch (e) { errToast(e) } }}>알림 설정 저장</button></div>
}
function ApplyForm({ x, d, onDone }) {
  const nav = useNavigate()
  const [title, setTitle] = useState(''); const [plan, setPlan] = useState(''); const [file, setFile] = useState(null)
  const [busy, run] = useBusy()
  if (!d.pro && d.used >= d.limit) return <><h2>이번 달 무료 지원 {d.limit}건을 모두 썼어요</h2><p className="muted">무료 회원은 한 달에 {d.limit}건 지원할 수 있어요. 다음 달 1일에 다시 열려요. 지금 더 지원하려면 프로 멤버십을 이용해주세요.</p><PricingCards cur="free" /><div className="row" style={{ marginTop: 16 }}><button className="btn acc" onClick={() => { closeModal(); nav('/i/plan') }}>멤버십 보기</button></div></>
  return <><h2>강의계획서 제출</h2><p className="small muted">{x.title} · {x.target} · {x.hours}시간</p>
    <Field label="강의 제목" req><input className="in" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
    <Field label="강의 구성 · 차시별 계획" req><textarea className="in" style={{ minHeight: 160 }} placeholder={'1교시: ...\n2교시: ...'} value={plan} onChange={(e) => setPlan(e.target.value)} /></Field>
    {d.pro ? <Field label="강의계획서 · 제안서 파일 첨부" help="PDF·워드·한글·PPT, 10MB 이하"><input type="file" accept=".pdf,.docx,.pptx,.hwp,.hwpx,.doc,.ppt" onChange={(e) => setFile(e.target.files[0])} /></Field>
      : <div className="lock small" style={{ marginBottom: 14 }}>🔒 파일 첨부는 프로 회원 기능이에요. 무료 회원은 계획서를 위 칸에 글로 써주세요. · 이번 달 무료 지원 {d.used}/{d.limit}건 사용</div>}
    <div className="banner info small">제출하면 선생님이 계획서와 함께 내 프로필(경력·영상·연락처)을 볼 수 있어요.</div>
    <button className="btn pri" disabled={busy} onClick={() => run(async () => {
      if (!title || !plan) { toast('강의 제목과 계획을 입력해주세요'); return }
      const fd = new FormData(); fd.append('postingId', x.id); fd.append('title', title); fd.append('plan', plan); if (file) fd.append('file', file)
      await api.form('/api/instructor/apply', fd); closeModal(); toast('지원했어요! 선생님이 검토 후 연락드려요'); onDone(); nav('/i/apps')
    })}>제출</button></>
}

/* ---------- 내 지원 ---------- */
export function InstNote({ compact }) {
  const nav = useNavigate()
  return <div className="press inst"><div className="press-ic">🎤</div><div style={{ flex: 1 }}>
    <b className="press-h">학교 선생님께서 강사님에게 이렇게 부탁하실 수도 있어요</b>
    <div className="press-q">“강사님, 오늘 수업 내용 '특성화고신문 기사 신청'에 간단히 남겨주실 수 있을까요?”</div>
    <p className="small" style={{ marginTop: 10 }}><b>의무는 아니에요.</b> 그런데 5분만 써주시면 이런 일이 생겨요 👇</p>
    <div className="inst-gain"><div><b>📰 내 이름이 기사에</b><span>한 달에 12만 명이 보는 특성화고신문에 강사님 출강 기사가 남아요</span></div><div><b>🏫 학교는 보도자료 GET</b><span>선생님이 학교 홍보에 바로 쓰실 수 있어요</span></div><div><b>💚 호감도 쑥 → 재섭외</b><span>"다음에도 그 강사님!" 고마움은 다음 섭외로 돌아와요</span></div></div>
    {compact && <button className="btn sm pri" style={{ marginTop: 12 }} onClick={() => nav('/i/article')}>특성화고신문 기사 신청하러 가기 →</button>}</div></div>
}
export function IApps() {
  const [d, , err] = useLoad('/api/instructor/apps')
  if (!d) return <Loading err={err} />
  const hasSel = d.items.some((a) => a.status === 'selected' && a.tr === 'voc')
  return <><div className="page-title"><h1>내 지원 현황</h1></div>{hasSel && <InstNote compact />}
    {d.items.length ? <><div className="card tbl-wrap"><table className="t"><tbody><tr><th>공고</th><th>학교</th><th>제출일</th><th>첨부</th><th>상태</th></tr>{d.items.map((a) => <React.Fragment key={a.id}><tr><td><b>{a.postingTitle}</b><div className="tiny muted">내 계획서: {a.title} · 강의일 {a.lectureDate}</div></td><td>{a.school}</td><td>{a.date}</td><td>{a.file || '-'}</td><td>{a.status === 'selected' ? <span className="badge ok">섭외 확정</span> : a.status === 'rejected' ? <span className="badge">미선정</span> : <span className="badge wait">검토 중</span>}</td></tr>
      {a.contact && <tr><td colSpan={5} className="small" style={{ background: 'var(--priL)' }}>📞 담당 선생님 {a.contact.name} · {a.contact.school} · 전화 {a.contact.phone || '-'} · 이메일 {a.contact.email}</td></tr>}</React.Fragment>)}</tbody></table></div>
      <p className="tiny muted">섭외 확정된 강의의 후기는 선생님만 볼 수 있어요. 선생님 연락처는 일정 조율에만 써주세요.</p></> : <div className="empty">아직 지원한 공고가 없어요</div>}</>
}

/* ---------- 학생 고민 답변(2026-12-06) ----------
   글·답변은 출근해(기록해는 준비 중)에 있고 강사잇다 서버가 중계한다(/api/instructor/concerns*).
   학생 이름·학교·반·회사는 서버 응답에 없고, 화면은 profile{grade,status,industry,job}만 보여 준다.
   채택 버튼은 없다(학생·담당 선생님만 채택). 오류 구분은 HTTP 상태로 한다(400 입력·403 정지/숨김·404 없음·409 채택됨/닫힘·503 연결 실패). */
const W_SRC = { chulgeun: ['🏭', '출근해'], diary: ['📒', '기록해'] }
const W_MIN = 30, W_MAX = 3000, W_LIMIT = 50
const W_TABS = [['open', '답변 기다리는 고민'], ['mine', '내가 답한 글'], ['adopted', '채택된 내 답변']]
const W_EMPTY = {
  open: '지금 답변을 기다리는 고민이 없어요. 새 고민이 올라오면 메뉴에 숫자로 알려 드려요.',
  mine: "아직 답한 글이 없어요. '답변 기다리는 고민'에서 내가 잘 아는 글부터 골라 보세요.",
  adopted: '아직 채택된 답변이 없어요. 학생이 답변을 읽고 도움이 됐다고 고르면 여기에 모여요.',
}
// 화면에서 먼저 막는 연락처 형식(서버도 다시 확인한다)
const W_CONTACT = /(01[016789]|0\d{1,2})[-.\s]?\d{3,4}[-.\s]?\d{4}|[\w.+-]+@[\w-]+\.[\w.-]+/
const wDate = (iso) => { const d = new Date(iso || ''); return isNaN(d) ? '' : `${d.getMonth() + 1}/${d.getDate()}` }
const wTime = (iso) => { const d = new Date(iso || ''); return isNaN(d) ? '' : `${d.getMonth() + 1}/${d.getDate()} ${pad2(d.getHours())}:${pad2(d.getMinutes())}` }
const wAgo = (n) => (n > 0 ? `${n}일 전` : '오늘')
const wAdopted = (by, mine) => (by === 'teacher' ? `담당 선생님이 추천한 ${mine ? '내 ' : ''}답변` : `학생이 채택한 ${mine ? '내 ' : ''}답변`)
const wLocked = (st) => st === 'adopted' || st === 'closed'
// '직업계고 3학년 · 현장실습 3주차 · 제조업 / 생산관리' — 업종·직무가 비면 '업종 미입력'
const wProfile = (pf) => {
  if (!pf || !(pf.grade || pf.status || pf.industry || pf.job)) return ''   // 출근해 방침 시행일 전에는 모두 빈 값
  const job = [pf.industry, pf.job].filter(Boolean).join(' / ')
  return [pf.grade, pf.status, job || '업종 미입력'].filter(Boolean).join(' · ')
}
function wState(x) {
  if (x.state === 'adopted') return ['채택 끝남', 'ok']
  if (x.state === 'closed') return ['닫힘', '']
  if (x.answerCount > 0 || x.state === 'answered') return [`답변 ${x.answerCount}개`, 'blue']
  return ['답변 기다림', 'wait']
}

function WSuspended() {
  return <div className="banner wait"><b>답변이 정지되었습니다</b> — 운영자가 이 계정의 학생 고민 답변을 멈췄어요. 새 답변을 쓰거나 고칠 수 없어요. 이미 받은 채택 수는 그대로 남아요. 궁금한 점은 <Link to="/i/ask">관리자에게 건의하기</Link>로 알려 주세요.</div>
}

export function IConcerns() {
  const { me, refreshMe } = useApp()
  const [sum, reloadSum] = useLoad('/api/instructor/concerns/summary')
  const [tab, setTab] = useState('open')
  const [src, setSrc] = useState('all')
  const [offset, setOffset] = useState(0)
  const [items, setItems] = useState([])
  const [sel, setSel] = useState(null) // { source, id }
  const [blockedHit, setBlockedHit] = useState(false)
  const [guide, setGuide] = useState(null)
  const [d, reloadList, listErr] = useLoad('/api/instructor/concerns' + qs({ tab, source: src, limit: W_LIMIT, offset }))
  useEffect(() => { if (d) setItems((old) => (offset === 0 ? d.items || [] : [...old, ...(d.items || [])])) }, [d]) // eslint-disable-line
  useEffect(() => { if (listErr?.status === 403) setBlockedHit(true) }, [listErr])
  // 막힌 강사의 목록은 200 + suspended:true 로 온다(sources.chulgeun.ok 는 true 일 수 있음)
  useEffect(() => { if (d?.suspended === true) setBlockedHit(true) }, [d])
  const go = (t, s) => { if (t === tab && s === src && offset === 0) return; setOffset(0); setItems([]); setTab(t); setSrc(s) }
  const refresh = () => { if (offset === 0) reloadList(); else setOffset(0); reloadSum(); refreshMe() }

  const ch = d?.sources?.chulgeun
  const dy = d?.sources?.diary
  const diaryReady = dy?.ok === true
  const chDown = !!ch && ch.ok === false
  // 정지된 강사: 목록은 200 + suspended:true, 상세·쓰기는 403. 옛 응답(ok=false + '정지' 문구)도 함께 본다
  const blocked = blockedHit || d?.suspended === true || (chDown && /정지/.test(ch.message || ''))
  const cnt = sum?.counts || {}
  const total = cnt.total ?? ((cnt.chulgeun || 0) + (cnt.diary || 0))
  const next = sum?.next
  const marks = (sum?.thresholds || []).length ? sum.thresholds : MARKS.map((m) => ({ level: m[0], name: m[1], need: m[2] }))
  const openN = me?.badges?.['i-concern']
  const showGuide = guide ?? (sum ? total === 0 : false)

  const stats = <div className="grid g4" style={{ marginBottom: 8 }}>
    <div className="stat"><span className="small muted">내 마크</span><b style={{ fontSize: 20, margin: '4px 0' }}>{sum?.mark ? <MarkBadge mark={sum.mark} /> : '아직 없어요'}</b><span className="tiny muted">채택 {marks[0]?.need || 30}회부터 받아요</span></div>
    <div className="stat"><span className="small muted">채택 수</span><b>{sum ? `${total}회` : '-'}</b><span className="tiny muted">출근해 {cnt.chulgeun || 0} · 기록해 {cnt.diary || 0}{sum ? ` · 내 답변 ${sum.answers || 0}개` : ''}</span></div>
    <div className="stat"><span className="small muted">다음 마크까지</span>{next ? <><b>{next.name}까지 {next.left}회</b><div className="row" style={{ marginTop: 6, gap: 8, flexWrap: 'nowrap' }}><div className="pbar" style={{ flex: 1 }}><i style={{ width: Math.min(100, total / Math.max(1, next.need) * 100) + '%' }} /></div><span className="tiny muted nw">{total}/{next.need}회</span></div></>
      : sum ? <><b style={{ fontSize: 20 }}>가장 높은 마크예요</b><span className="tiny muted">학생들에게 등대가 되어 주셔서 고마워요</span></> : <b>-</b>}</div>
    <div className="stat"><span className="small muted">답변 기다리는 고민</span><b>{openN != null ? `${openN}건` : '-'}</b><span className="tiny muted">아직 내가 답하지 않은 글</span></div></div>

  const MARK_TXT = ['어두운 길에 처음 불을 켜 준 강사님. 학생 고민에 꾸준히 답해 온 첫 표시예요.', '늘 같은 자리에서 길을 밝혀 주는 강사님. 많은 학생이 도움을 받았다는 표시예요.', '멀리서도 방향을 알려 주는 강사님. 가장 높은 마크예요.']
  const guideBox = <div className="trust">
    <div className="row between"><div className="trust-h">💬 학생 고민에 답하고 <b>학생상담인증마크</b>를 받으세요</div><button className="btn sm" onClick={() => setGuide(!showGuide)}>{showGuide ? '접기 ▴' : '마크 기준·연결 방법 보기 ▾'}</button></div>
    {showGuide && <>
      <p className="trust-p">학생이 "이 답변이 도움이 됐어요"라고 고른 답변을 '채택'이라고 해요. 채택 수가 쌓이면 마크가 붙고, 학교 선생님이 강사를 찾을 때 이름 옆에 함께 보여요.</p>
      <div className="trust-g">{marks.map((t, i) => { const m = MARKS.find((x) => x[0] === Number(t.level)) || MARKS[i] || MARKS[0]; return <div key={t.level || i}><span>{m[3]}</span><b>{t.name} · 채택 {t.need}회</b><p>{MARK_TXT[m[0] - 1]}</p></div> })}</div>
      <div className="grid g2" style={{ marginTop: 12 }}>
        <div className="card"><div className="row between"><b>🏭 출근해</b>{!d ? <span className="badge">확인 중</span> : chDown ? <span className="badge wait">연결 안 됨</span> : <span className="badge ok">연결됨</span>}</div>
          <p className="small" style={{ margin: '6px 0' }}>직업계고 3학년부터 졸업 후 1년까지, 현장실습·첫 직장 학생들이 회사 생활 고민을 올리는 곳이에요. 학생 이름·학교·회사는 가려서 보여 드려요.</p>
          {chDown && ch.message && <span className="tiny muted">{ch.message}</span>}</div>
        <div className="card" style={diaryReady ? undefined : { opacity: 0.7 }}><div className="row between"><b>📒 기록해</b>{diaryReady ? <span className="badge ok">연결됨</span> : <span className="badge">준비 중</span>}</div>
          <p className="small" style={{ margin: '6px 0 0' }}>직업계고 학생들이 학교생활을 기록하는 서비스예요. 고민 답변은 준비하고 있어요. 열리면 여기서 함께 답할 수 있고, 채택 수도 합쳐서 세요.</p></div></div>
      <div className="grid g3 small" style={{ marginTop: 12 }}>
        <div className="card"><b>① 고민 고르기</b><p className="muted" style={{ margin: '4px 0 0' }}>답변 기다리는 고민에서 내가 잘 아는 업종·직무 글을 골라요</p></div>
        <div className="card"><b>② 답변 쓰기</b><p className="muted" style={{ margin: '4px 0 0' }}>30자 이상, 학생이 오늘 바로 해 볼 수 있는 방법으로 써요. 채택 전에는 고치거나 지울 수 있어요</p></div>
        <div className="card"><b>③ 채택·마크</b><p className="muted" style={{ margin: '4px 0 0' }}>학생이 채택하면 채택 수가 올라가고, {marks.map((t) => t.need).join('·')}회에 마크가 붙어 선생님 화면에도 보여요</p></div></div>
      <p className="tiny muted" style={{ margin: '10px 0 0' }}>출근해 계정을 따로 만들 필요 없어요. 처음 답변을 올리면 강사잇다 이름으로 자동 연결돼요. 같은 학생에게 받은 채택은 3회까지만 세요. 학생이 채택하지 않아 담당 선생님이 추천한 답변도 채택 1회로 세요. 마크는 10분 시강으로 받는 '인증강사'와는 따로예요.</p></>}
  </div>

  if (sel) return <><div className="page-title"><h1>학생 고민 답변</h1></div>
    {blocked && <WSuspended />}
    <ConcernDetail key={sel.source + ':' + sel.id} sel={sel} blocked={blocked} onBack={() => { setSel(null); refresh() }} onChanged={() => { reloadSum(); refreshMe() }} onBlocked={() => setBlockedHit(true)} /></>

  const listMsg = listErr && (listErr.status === 403 ? '답변이 정지되어 이 목록을 볼 수 없어요.' : listErr.message || '글을 지금 불러오지 못했어요. 잠시 뒤 다시 해 주세요.')
  return <><div className="page-title"><div><h1>학생 고민 답변</h1><div className="small muted">직업계고 학생들이 현장실습·취업 고민을 올리면 강사님이 답해요. 학생이 채택한 답변 수로 학생상담인증마크를 받아요.</div></div></div>
    {stats}
    <p className="tiny muted" style={{ margin: '0 0 12px' }}>{sum?.syncedAt ? `채택 수는 ${wTime(sum.syncedAt)} 기준이에요. 출근해에 잠시 연결되지 않으면 마지막으로 받은 값을 보여 드려요.` : sum ? '아직 채택 수를 받은 적이 없어요.' : ''}</p>
    {blocked && <WSuspended />}
    {!blocked && chDown && src !== 'diary' && <div className="banner wait small">출근해 연결 안 됨 — {ch.message || '출근해에 잠시 연결하지 못했어요.'} 채택 수는 마지막으로 받은 값이에요.</div>}
    {guideBox}
    <div className="tr-seg">{W_TABS.map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => go(k, src)}>{l}{k === 'open' && openN ? <> <b>{openN}</b></> : null}</button>)}</div>
    <div><div className="tr-seg" style={{ marginBottom: 12 }}>
      <button className={src === 'all' ? 'on' : ''} onClick={() => go(tab, 'all')}>전체</button>
      <button className={src === 'chulgeun' ? 'on' : ''} onClick={() => go(tab, 'chulgeun')}>🏭 출근해</button>
      <button className={src === 'diary' ? 'on' : ''} onClick={() => go(tab, 'diary')}>📒 기록해{diaryReady ? '' : ' (준비 중)'}</button></div></div>
    {listErr ? <div className="empty">{listMsg}<div style={{ marginTop: 10 }}><button className="btn sm" onClick={reloadList}>다시 불러오기</button></div></div>
      : !d && offset === 0 ? <Loading />
        : src === 'diary' && !diaryReady ? <div className="empty">기록해 고민 답변은 준비 중이에요. 열리면 여기서 함께 답할 수 있어요.</div>
          : items.length ? <>{items.map((x) => { const st = wState(x); const [ic, sn] = W_SRC[x.source] || ['', x.source]; return <div key={x.source + ':' + x.id} className="card click" style={{ marginBottom: 10 }} onClick={() => setSel({ source: x.source, id: x.id })}>
            <div className="row between" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}><div style={{ minWidth: 0 }}><span className="chip">{ic} {sn}</span> <b>{x.title}</b></div><span className={'badge ' + st[1]}>{st[0]}</span></div>
            <div className="row" style={{ gap: 6, marginTop: 6 }}>{x.answeredByMe && <span className="badge blue">내가 답함</span>}{x.myAnswerAdopted && <span className="badge ok">✔ {wAdopted(x.adoptedBy, true)}</span>}{x.danger && <span className="badge no">선생님이 함께 봐요</span>}{!x.danger && x.labor && <span className="badge wait">1350 안내</span>}{x.commentCount > 0 && <span className="badge">담당 선생님 코멘트 {x.commentCount}</span>}
              <span className="tiny muted">{[wProfile(x.profile), wAgo(x.days), `답변 ${x.answerCount}개`].filter(Boolean).join(' · ')}</span></div></div> })}
            {d?.hasMore && <div style={{ textAlign: 'center', marginTop: 14 }}><button className="btn" onClick={() => setOffset(items.length)}>더 보기</button></div>}</>
            : <div className="empty">{blocked ? '답변이 정지되었습니다. 지금은 고민 글을 볼 수 없어요.' : W_EMPTY[tab]}</div>}
  </>
}

function ConcernDetail({ sel, blocked, onBack, onChanged, onBlocked }) {
  const [p, reload, err, setP] = useLoad(`/api/instructor/concerns/${sel.source}/${sel.id}`)
  const [text, setText] = useState('')
  const [busy, run] = useBusy()
  useEffect(() => { if (p) setText(p.myAnswer?.body || '') }, [p?.myAnswer?.id, p?.id]) // eslint-disable-line
  useEffect(() => { if (err?.status === 403) onBlocked() }, [err]) // eslint-disable-line
  const back = <button className="btn sm" style={{ marginBottom: 12 }} onClick={onBack}>← 목록으로</button>
  if (!p) return <>{back}<Loading err={err && err.status === 403 ? { message: '답변이 정지되어 이 글을 볼 수 없어요.' } : err} /></>
  const [ic, sn] = W_SRC[p.source] || ['', p.source]
  const n = text.trim().length
  const mine = p.myAnswer
  const locked = wLocked(p.state)
  const hidden = !!mine?.hidden
  const canWrite = !blocked && !locked && !hidden && (mine ? mine.editable !== false : true)
  const canDelete = !!mine && canWrite && !mine.adopted
  // 403(정지·숨김)·404·409(채택됨·닫힘) 뒤에는 글을 다시 불러 지금 상태를 보여 준다. 다시 불러도 403 이면 정지로 본다.
  const fail = (e) => { if ([403, 404, 409].includes(e?.status)) reload(); throw e }
  const save = () => run(async () => {
    if (n < W_MIN) { toast(`답변은 ${W_MIN}자 이상 써 주세요.`); return }
    if (W_CONTACT.test(text)) { toast('전화번호·이메일은 답변에 쓸 수 없어요. 학생과 따로 연락하지 않아요.'); return }
    const r = await api.put(`/api/instructor/concerns/${p.source}/${p.id}/answer`, { body: text.trim() }).catch(fail)
    setP(r); onChanged()
    toast(mine ? '답변을 고쳤어요' : '답변을 올렸어요. 학생이 채택하면 채택 수가 올라가요')
  })
  const del = () => run(async () => {
    if (!window.confirm('이 답변을 지울까요? 학생에게 이미 간 알림은 그대로 남아요. 지운 뒤에는 이 글에 다시 쓸 수 있어요.')) return
    await api.del(`/api/instructor/concerns/${p.source}/${p.id}/answer`).catch(fail)
    toast('답변을 지웠어요'); setText(''); reload(); onChanged()
  })
  const others = (p.answers || []).filter((a) => !a.mine)
  return <>{back}
    <div className="card"><div className="small muted">{[`${ic} ${sn}`, wDate(p.createdAt), wProfile(p.profile)].filter(Boolean).join(' · ')}</div>
      <h2 style={{ margin: '6px 0 8px' }}>{p.title}</h2>
      <p style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{p.body}</p></div>
    {p.danger && <div className="banner wait" style={{ marginTop: 12 }}><b>선생님이 함께 보고 있어요.</b> 걱정되는 내용이 있어 학생의 담당 선생님께 이미 알렸어요. 답변에는 1350(고용노동부)·112·119처럼 바로 도움받을 곳도 함께 적어 주세요.</div>}
    {!p.danger && p.labor && <div className="banner info small" style={{ marginTop: 12 }}>📞 노동·근로조건 문제는 고용노동부 고객상담센터(☎1350)에서 도움을 받을 수 있어요. 답변에 1350 안내를 함께 적어 주세요.</div>}
    {p.aiAnswer && <div className="card" style={{ marginTop: 12, background: 'var(--blueL)' }}><b className="small">AI 첫 답변(학생이 먼저 본 내용)</b><p className="small" style={{ whiteSpace: 'pre-wrap', margin: '6px 0 0' }}>{p.aiAnswer}</p></div>}
    {(p.teacherComments || []).length > 0 && <div className="card" style={{ marginTop: 12 }}><div className="tiny muted" style={{ marginBottom: 8 }}>학생의 학교 담당 선생님이 남긴 코멘트예요. 강사님 답변과 따로이며 채택 대상이 아니에요. 답변할 때 참고해 주세요.</div>
      {p.teacherComments.map((c, i) => <div key={i} style={{ marginBottom: 8 }}><span className="badge ok">{c.label || '담당 선생님'}</span> <span className="tiny muted">{wDate(c.createdAt)}{c.edited ? ' · 고침' : ''}</span><p className="small" style={{ whiteSpace: 'pre-wrap', margin: '4px 0 0' }}>{c.body}</p></div>)}</div>}
    {(p.reasks || []).map((r, i) => <div key={i} className="card" style={{ marginTop: 12 }}><span className="badge wait">학생이 답변을 다시 부탁했어요 · {wDate(r.createdAt)}</span>
      {r.reasons?.length > 0 && <div className="small" style={{ marginTop: 6 }}>{r.reasons.join(' · ')}</div>}{r.note && <p className="small muted" style={{ whiteSpace: 'pre-wrap', margin: '4px 0 0' }}>{r.note}</p>}</div>)}
    {others.length > 0 && <h3 style={{ marginTop: 20 }}>다른 강사님 답변 {others.length}개</h3>}
    {others.map((a) => <div key={a.id} className="card" style={{ marginBottom: 10 }}>
      {a.adopted && <div style={{ marginBottom: 6 }}><span className="badge ok">✔ {wAdopted(a.adoptedBy)}</span></div>}
      <div className="row" style={{ gap: 6 }}><b>{a.counselor}</b><MarkBadge mark={a.mark} />{a.certified && <span className="cert-mark">✔ 인증</span>}<span className="tiny muted">{wDate(a.createdAt)}</span></div>
      <p className="small" style={{ whiteSpace: 'pre-wrap', margin: '6px 0 0' }}>{a.body}</p></div>)}
    <h3 style={{ marginTop: 20 }}>{mine && !canWrite ? '내 답변' : mine ? '내 답변 고치기' : '답변 쓰기'}</h3>
    {mine?.adopted && <div style={{ marginBottom: 8 }}><span className="badge ok">✔ {wAdopted(mine.adoptedBy, true)}</span></div>}
    {canWrite ? <div className="card">
      <div className="banner info small">✍️ 답변 규칙 · 한 글에 한 번만 답할 수 있어요(채택 전까지 고치기·지우기 가능) · 30자 이상 3000자 이하 · 전화번호·이메일은 쓸 수 없어요(학생과 따로 연락하지 않아요) · 학생 이름·학교·회사를 묻지 마세요</div>
      <textarea className="in" style={{ minHeight: 170 }} maxLength={W_MAX} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="학생이 오늘 바로 해 볼 수 있는 방법을 구체적으로 적어 주세요. 참으라고만 하지 말고, 법·안전 문제는 선생님이나 1350에 알리도록 안내해 주세요." />
      <div className="tiny muted" style={{ margin: '4px 0 10px' }}>{n} / {W_MAX}자 · {n < W_MIN ? `${W_MIN}자까지 ${W_MIN - n}자 남았어요` : `${W_MIN}자 이상`}{mine ? ' · 채택 전에 고쳐도 학생에게 다시 알림이 가지 않아요.' : ''}</div>
      <div className="row" style={{ gap: 8 }}><button className="btn pri" disabled={busy || n < W_MIN || n > W_MAX} onClick={save}>{mine ? '고친 답변 올리기' : '답변 올리기'}</button>
        {canDelete && <button className="btn sm red" disabled={busy} onClick={del}>답변 지우기</button>}</div></div>
      : <>{mine && <div className="card"><p className="small" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{mine.body}</p></div>}
        {hidden ? <div className="lock" style={{ marginTop: 10 }}>운영자가 이 답변을 숨겼어요. 학생에게 보이지 않고 고치거나 지울 수 없어요.</div>
          : blocked ? <div className="empty small" style={{ marginTop: 10 }}>답변이 정지되었습니다. 새 답변을 쓰거나 고칠 수 없어요.</div>
            : mine?.adopted ? <div className="empty small" style={{ marginTop: 10 }}>채택된 답변은 고치거나 지울 수 없어요.</div>
              : locked ? <div className="empty small" style={{ marginTop: 10 }}>{p.state === 'adopted' ? '채택이 끝난 글이라 새 답변을 받지 않아요.' : '닫힌 글이라 새 답변을 받지 않아요.'}</div> : null}</>}
  </>
}

/* ---------- 기사 신청 ---------- */
export function IArticle() {
  const { regions } = useApp()
  const nav = useNavigate()
  const [d, reload, err] = useLoad('/api/instructor/articles')
  const empty = { appId: '', school: '', principal: '', region: '서울', instName: '', coHas: false, company: '', date: '', topic: '', target: '', hours: '', acts: [], reacts: [], note: '', send: true }
  const [f, setF] = useState(empty)
  const [photos, setPhotos] = useState([])
  const [caps, setCaps] = useState([])
  const [draft, setDraft] = useState('')
  const [busy, run] = useBusy()
  useEffect(() => { if (d) setF((x) => ({ ...x, instName: x.instName || d.name, coHas: x.coHas || !!d.company, company: x.company || d.company })) }, [d])
  const previews = useMemo(() => photos.map((p) => URL.createObjectURL(p)), [photos])
  if (!d) return <Loading err={err} />
  const left = d.cap - d.used
  const set = (k) => (e) => { setDraft(''); setF({ ...f, [k]: e.target.value }) }
  const pick = (id) => { const x = d.picks.find((p) => String(p.appId) === String(id)); setDraft(''); setF(x ? { ...f, appId: id, school: x.school, region: x.region || f.region, date: x.date, topic: x.topic, target: x.target, hours: x.hours } : { ...f, appId: '' }) }
  const pk = d.picks.find((p) => String(p.appId) === String(f.appId))
  const body = () => ({ ...f, hours: +f.hours || 0, captions: caps, press: draft })
  const openDraft = () => run(async () => {
    const r = draft ? { text: draft } : await api.post('/api/instructor/press-draft', body())
    openModal(<DraftModal text={r.text} onSave={setDraft} picks={d.picks} appId={f.appId} reload={reload} />)
  })
  return <><div className="page-title"><h1>특성화고신문 기사 신청</h1></div>
    <div className="banner info small"><b>직업계고 강의만 신청할 수 있어요.</b> 특성화고·마이스터고·일반고(직업계열)에서 한 강의가 대상이에요. 중학교 강의는 특성화고신문 기사로 신청하지 않아요.</div>
    <InstNote />
    <div className="card"><div className="row between"><b>이번 달 {Math.min(d.used, d.cap)}/{d.cap}건 사용 <span className="tiny muted">({d.pro ? '프로' : '무료'} 회원 월 {d.cap}건)</span></b>{left <= 0 ? <span className="badge no">작성 마감</span> : <span className="badge ok">{left}건 남음</span>}</div>
      {left <= 0 && <div className="full-msg">✅ 이번 달 {d.cap}건을 모두 작성했습니다.<div className="small" style={{ fontWeight: 400, marginTop: 4 }}>다음 달 1일부터 다시 신청할 수 있어요.{!d.pro && <> 프로 회원은 한 달에 더 많이 신청할 수 있어요. <Link to="/i/plan">멤버십 보기</Link></>}</div></div>}
      <fieldset className="art-form" disabled={left <= 0}>
        <div className="field-tip" style={{ margin: '12px 0' }}>📰 <b>고르고, 사진마다 한 줄만 쓰면 기사는 편집부가 써드려요.</b> 1~2분이면 끝나요.</div>
        {d.picks.length > 0 && <Field label="섭외 확정된 강의에서 고르기" help="고르면 학교·날짜·주제·대상·시간이 자동으로 채워져요. 강의일이 지난 강의만 신청할 수 있어요."><select className="in" value={f.appId} onChange={(e) => pick(e.target.value)}><option value="">직접 입력</option>{d.picks.map((x) => <option key={x.appId} value={x.appId} disabled={!x.done}>{x.date} · {x.school} · {x.topic}{x.done ? '' : ' (강의 전)'}</option>)}</select></Field>}
        <div className="grid g3"><Field label="강의한 학교(장소)" req><input className="in" value={f.school} onChange={set('school')} /></Field><Field label="교장 선생님 성함" help="기사·보도자료에 들어가요. 비우면 ○○○로 들어가요."><input className="in" placeholder="예: 김○○" value={f.principal} onChange={set('principal')} /></Field><Field label="지역"><select className="in" value={f.region} onChange={set('region')}>{regions.map((r) => <option key={r}>{r}</option>)}</select></Field></div>
        <div className="grid g3"><Field label="강사 이름" req help="기사에 실릴 이름이에요. 활동명이 있으면 그걸로 적어도 돼요."><input className="in" value={f.instName} onChange={set('instName')} /></Field>
          <Field label="소속 회사" req><select className="in" value={f.coHas ? 'yes' : 'none'} onChange={(e) => { setDraft(''); setF({ ...f, coHas: e.target.value === 'yes' }) }}><option value="none">회사 없음</option><option value="yes">회사 있음</option></select></Field>
          {f.coHas && <Field label="회사 이름" req help="다음 신청 때는 자동으로 채워져요."><input className="in" placeholder="예: ○○교육컨설팅" value={f.company} onChange={set('company')} /></Field>}</div>
        <div className="grid g4"><Field label="강의 날짜" req><input className="in" type="date" max={todayL()} value={f.date} onChange={set('date')} /></Field><Field label="주제" req><input className="in" placeholder="예: 면접 이미지메이킹" value={f.topic} onChange={set('topic')} /></Field><Field label="대상 (인원 포함)" req><input className="in" placeholder="예: 고등학교 3학년 24명" value={f.target} onChange={set('target')} /></Field><Field label="강의 시간" req><input className="in" type="number" placeholder="시간" value={f.hours} onChange={set('hours')} /></Field></div>
        <div className="f"><span>학생들이 한 활동 <em>*</em> <span className="tiny muted">여러 개 골라도 돼요</span></span><div className="checks">{d.acts.map((a) => <Chk key={a} on={f.acts.includes(a)} onChange={(v) => { setDraft(''); setF({ ...f, acts: v ? [...f.acts, a] : f.acts.filter((x) => x !== a) }) }}>{a}</Chk>)}</div></div>
        <div className="f"><span>학생 반응 <span className="badge">선택</span></span><div className="checks">{d.reacts.map((a) => <Chk key={a} on={f.reacts.includes(a)} onChange={(v) => { setDraft(''); setF({ ...f, reacts: v ? [...f.reacts, a] : f.reacts.filter((x) => x !== a) }) }}>{a}</Chk>)}</div></div>
        <div className="f"><span>강의 사진 + 사진마다 한 줄 설명 <em>*</em> (1~5장, jpg·png)</span><input type="file" accept="image/jpeg,image/png" multiple onChange={(e) => { const l = [...e.target.files].slice(0, 5); setPhotos(l); setCaps(l.map(() => '')) }} />
          {previews.map((s, k) => <div key={k} className="row" style={{ gap: 10, alignItems: 'center', marginTop: 8, flexWrap: 'nowrap' }}><img src={s} alt="" style={{ width: 76, height: 56, objectFit: 'cover', borderRadius: 8, flex: 'none' }} /><input className="in" style={{ minWidth: 0 }} placeholder={k === 0 ? '이 사진은 어떤 장면인가요? 예: 4명씩 조를 나눠 서로 면접관이 되어보는 모습' : '이 사진은 어떤 장면인가요?'} value={caps[k] || ''} onChange={(e) => { setDraft(''); setCaps(caps.map((c, j) => j === k ? e.target.value : c)) }} /></div>)}
          <div className="help">학생 얼굴이 식별되는 사진은 학교 동의가 필요해요.</div></div>
        <Field label={<>학생 소감 · 기억에 남는 장면 <span className="badge">선택</span></>} help="한 줄만 있어도 기사가 훨씬 살아나요."><input className="in" placeholder='예: "이제 면접이 덜 무서워요" (3학년 김○○)' value={f.note} onChange={set('note')} /></Field>
        {pk && <label className="row small" style={{ gap: 8, cursor: 'pointer', flexWrap: 'nowrap', marginBottom: 12 }}><input type="checkbox" checked={f.send} onChange={(e) => setF({ ...f, send: e.target.checked })} style={{ accentColor: 'var(--pri)' }} /> <span>이 강의를 섭외한 <b>{pk.teacher} 선생님</b>께도 보도자료 초안을 보내드려요 <span className="tiny muted">(학교 홍보에 바로 쓰실 수 있어요)</span></span></label>}
        <div className="row" style={{ gap: 8 }}><button className="btn" type="button" disabled={busy} onClick={openDraft}>보도자료 초안 미리보기·고치기{draft ? ' (고친 글 있음)' : ''}</button>
          <button className="btn pri" disabled={busy} onClick={() => run(async () => {
            const fd = new FormData(); fd.append('data', JSON.stringify(body())); photos.forEach((p) => fd.append('photos', p))
            const r = await api.form('/api/instructor/articles', fd)
            toast(`신청했어요. 보도자료 초안을 편집부${r.sentTo ? `와 ${r.sentTo} 선생님께` : '로'} 함께 보냈어요`)
            setF({ ...empty, instName: f.instName, coHas: f.coHas, company: f.company }); setPhotos([]); setCaps([]); setDraft(''); reload()
          })}>{left <= 0 ? `이번 달 ${d.cap}건을 모두 작성했습니다` : '기사 게재 신청'}</button></div>
        <div className="help">신청하면 적은 내용으로 보도자료 초안이 만들어져 편집부로 함께 가요.</div></fieldset></div>
    {d.sent.length > 0 && <><h3 style={{ marginTop: 24 }}>선생님께 보낸 보도자료</h3>{d.sent.map((s) => { const PS = { new: ['wait', '아직 안 읽으셨어요'], read: ['blue', '선생님이 읽으셨어요'], used: ['ok', '학교 홍보에 쓰셨어요 🎉'] }[s.status]; return <div key={s.id} className="card" style={{ marginBottom: 10 }}><div className="row between"><b>{s.school} · {s.topic}</b><span className={'badge ' + PS[0]}>{PS[1]}</span></div><div className="tiny muted">{s.teacher} 선생님께 · {s.date}{s.version > 1 ? ` · 수정본 ${s.version}` : ''}</div></div> })}</>}
    <h3 style={{ marginTop: 24 }}>신청 내역</h3>{d.mine.length ? d.mine.map((a) => <div key={a.id} className="card" style={{ marginBottom: 10 }}><div className="row between"><b>{a.school} · {a.topic}</b>{a.status === '게재완료' ? <span className="badge ok">게재 완료</span> : <span className="badge wait">검토 중</span>}</div><div className="tiny muted">{a.date} · {a.target} · {a.hours}시간</div><div className="thumbs" style={{ marginTop: 8 }}>{a.photos.map((s, i) => <img key={i} src={s} alt="" />)}</div>{a.url && <NewsLink a={{ ...a, title: a.title || a.topic }} />}</div>) : <div className="empty small">아직 신청한 기사가 없어요</div>}</>
}
function DraftModal({ text, onSave, picks, appId, reload }) {
  const [t, setT] = useState(text)
  const [to, setTo] = useState(appId || picks[0]?.appId || '')
  const [busy, run] = useBusy()
  return <><h2>학교 보도자료 초안</h2><p className="small muted">여기서 고친 내용은 <b>기사 게재 신청</b> 때 편집부로 그대로 보내져요.</p>
    <textarea className="in" style={{ minHeight: 300 }} value={t} onChange={(e) => setT(e.target.value)} />
    <div className="row" style={{ marginTop: 10, gap: 8 }}><button className="btn pri" onClick={() => { onSave(t); closeModal(); toast('고친 글을 신청서에 넣어 뒀어요') }}>이 글로 신청하기</button><button className="btn" onClick={() => copyText(t)}>복사하기</button></div>
    {picks.length ? <div className="sec" style={{ marginTop: 14 }}><b>섭외한 선생님께 바로 보내기</b><p className="tiny muted" style={{ margin: '4px 0 8px' }}>선생님 화면에 바로 도착해요(메일로도 알려드려요). 다시 보내면 수정본으로 바뀌어요.</p>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}><select className="in" style={{ flex: '1 1 260px', minWidth: 0 }} value={to} onChange={(e) => setTo(e.target.value)}>{picks.map((x) => <option key={x.appId} value={x.appId}>{x.teacher} 선생님 · {x.school} · {x.topic}</option>)}</select>
        <button className="btn" disabled={busy} onClick={() => run(async () => { const r = await api.post('/api/instructor/press/send', { appId: +to, text: t }); closeModal(); toast(`${r.sentTo} 선생님께 보냈어요`); reload() })}>선생님께 보내기</button></div></div>
      : <div className="sec small muted" style={{ marginTop: 14 }}>플랫폼으로 섭외가 확정된 직업계고 강의는 여기서 선생님께 바로 보낼 수 있어요. 이 강의는 복사해서 카톡·이메일로 보내주세요.</div>}</>
}

/* ---------- 멤버십 ---------- */
export function IPlan() {
  const { settings } = useApp()
  const [d, , err] = useLoad('/api/instructor/membership')
  if (!d) return <Loading err={err} />
  return <><div className="page-title"><h1>멤버십</h1>{d.pro && <span className="small muted">프로 이용 중 · {d.proUntil}까지</span>}</div>
    {d.promo && <div className="banner info">🎁 {d.promo}</div>}
    <PricingCards cur={d.pro ? 'pro' : 'free'} />
    <div className="card" style={{ marginTop: 16 }}><div className="row between"><div><b>{d.pro ? `프로 멤버십을 이용 중이에요 (~${d.proUntil})` : '프로로 업그레이드'}</b><div className="tiny muted">카드 결제는 준비 중이에요. 기간을 골라 신청하시면 운영진이 확인하고 프로 기간을 넣어드려요{d.pro ? '(지금 기간 뒤에 이어 붙어요)' : ''}.</div></div></div>
      {<div className="grid g4" style={{ marginTop: 14 }}>{settings.price.plans.map((pl) => <div key={pl.m} className={'buy ' + (pl.best ? 'best' : '')}>{pl.best && <span className="buy-flag">가장 인기</span>}<b style={{ fontSize: 17 }}>{pl.label}</b><div className="buy-amt">{won(pl.total)}</div><div className="buy-sub"><div className="small muted">월 {won(perMonth(pl))}</div><div className="small muted">{pl.m > 1 ? `${won(settings.price.proMonth * pl.m - pl.total)} 절약` : ' '}</div><div className="tiny" style={{ marginTop: 4, color: 'var(--pri)', fontWeight: 700 }}>{pl.tag || ' '}</div></div><button className={'btn ' + (pl.best ? 'acc' : 'pri')} style={{ width: '100%' }} onClick={() => openModal(<ProRequest pl={pl} />)}>{pl.label} 신청하기</button></div>)}</div>}
      {d.history.length > 0 && <div className="sec" style={{ marginTop: 14 }}><b className="small">프로 기간 기록</b>{d.history.map((h, i) => <div key={i} className="tiny muted">{h.start} ~ {h.until} · {{ admin: '운영진 부여', promotion: '프로모션', payment: '결제' }[h.source] || h.source}{h.canceled ? ' · 취소됨' : ''}</div>)}</div>}</div></>
}
