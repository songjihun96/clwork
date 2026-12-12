import { useEffect, useState } from 'react'
import { api, toast } from '../lib.jsx'

export const isIOS = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
export const isStandalone = () => window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true
export const pushSupported = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

function b64ToBytes(s) {
  const pad = '='.repeat((4 - (s.length % 4)) % 4)
  const raw = atob((s + pad).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)))
}

export async function currentSub() {
  if (!pushSupported()) return null
  const reg = await Promise.race([
    navigator.serviceWorker.ready,
    new Promise((_, rej) => setTimeout(() => rej(new Error('서비스 워커 준비 안 됨')), 4000)),
  ])
  return reg.pushManager.getSubscription()
}

export async function enablePush(key) {
  if (!pushSupported()) throw new Error('이 브라우저는 앱 알림을 지원하지 않습니다')
  const perm = await Notification.requestPermission()
  if (perm !== 'granted') throw new Error('알림 권한이 꺼져 있습니다. 휴대폰 설정에서 운영실 알림을 허용해 주세요')
  const reg = await navigator.serviceWorker.ready
  let sub = await reg.pushManager.getSubscription()
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(key) })
  await api('/push/subscribe', { method: 'POST', body: sub.toJSON() })
  return sub
}

export async function disablePush() {
  const sub = await currentSub()
  if (sub) {
    await api('/push/unsubscribe', { method: 'POST', body: { endpoint: sub.endpoint } }).catch(() => {})
    await sub.unsubscribe()
  }
}

/** 이 기기 알림 상태: 'on' | 'off' | 'install'(아이폰인데 홈 화면 앱이 아님) | 'unsupported' */
export function usePushState() {
  const [state, setState] = useState('checking')
  const check = async () => {
    if (isIOS() && !isStandalone()) return setState('install')
    if (!pushSupported()) return setState('unsupported')
    try {
      const sub = await currentSub()
      setState(sub && Notification.permission === 'granted' ? 'on' : 'off')
    } catch (_) {
      setState('unsupported')
    }
  }
  useEffect(() => { check() }, [])
  return [state, check]
}

export function InstallGuide() {
  if (isStandalone()) return null
  return (
    <div className="small">
      {isIOS() ? (
        <ol style={{ margin: '6px 0 0', paddingLeft: 20 }}>
          <li>Safari 아래쪽 <b>공유 버튼(□↑)</b>을 누릅니다.</li>
          <li><b>홈 화면에 추가</b>를 누릅니다.</li>
          <li>홈 화면의 <b>운영실</b> 아이콘으로 다시 열고, 여기서 <b>알림 켜기</b>를 누릅니다. (iOS 16.4 이상)</li>
        </ol>
      ) : (
        <ol style={{ margin: '6px 0 0', paddingLeft: 20 }}>
          <li>Chrome 오른쪽 위 <b>⋮</b> 메뉴를 누릅니다.</li>
          <li><b>홈 화면에 추가</b> 또는 <b>앱 설치</b>를 누릅니다.</li>
          <li>홈 화면의 <b>운영실</b> 아이콘으로 열면 앱처럼 쓰입니다.</li>
        </ol>
      )}
    </div>
  )
}

export function PushCard({ pushKey, onChange, compact }) {
  const [state, check] = usePushState()
  const [busy, setBusy] = useState(false)
  if (state === 'checking') return null
  if (compact && state === 'on') return null
  const on = async () => {
    setBusy(true)
    try { await enablePush(pushKey); toast('이 휴대폰에서 앱 알림을 켰습니다'); await check(); onChange && onChange() } catch (e) { toast(e.message) } finally { setBusy(false) }
  }
  const off = async () => {
    setBusy(true)
    try { await disablePush(); toast('이 휴대폰 앱 알림을 껐습니다'); await check(); onChange && onChange() } finally { setBusy(false) }
  }
  return (
    <div className={`card card-pad ${compact ? 'notice' : ''}`} style={compact ? { border: 0 } : undefined}>
      {state === 'install' && <>
        <b>홈 화면에 추가하면 앱 알림을 받을 수 있어요</b>
        <InstallGuide />
      </>}
      {state === 'unsupported' && <div className="small">이 브라우저는 앱 알림을 지원하지 않습니다. 문자 알림은 그대로 옵니다.</div>}
      {state === 'off' && <div className="row">
        <div className="grow small"><b>이 휴대폰 앱 알림 꺼짐</b><div className="muted">켜 두면 오류·메일·문의가 바로 옵니다.</div></div>
        <button className="btn primary sm" disabled={busy || !pushKey} onClick={on}>알림 켜기</button>
      </div>}
      {state === 'on' && <div className="row">
        <div className="grow small"><b>이 휴대폰 앱 알림 켜짐</b></div>
        <button className="btn sm" disabled={busy} onClick={off}>끄기</button>
      </div>}
    </div>
  )
}
