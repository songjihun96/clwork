export function fmtDateTime(v?: string | null): string {
  if (!v) return '-'
  const d = new Date(v)
  return d.toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function fmtDate(v?: string | null): string {
  if (!v) return '-'
  return new Date(v).toLocaleDateString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric' })
}

export function fmtTime(v?: string | number | null): string {
  if (!v) return '-'
  const d = typeof v === 'number' ? new Date(v * 1000) : new Date(v)
  return d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })
}

export function ago(v?: string | number | null): string {
  if (!v) return '-'
  const t = typeof v === 'number' ? v * 1000 : new Date(v).getTime()
  const s = Math.max(0, Math.round((Date.now() - t) / 1000))
  if (s < 10) return '방금'
  if (s < 60) return `${s}초 전`
  if (s < 3600) return `${Math.floor(s / 60)}분 전`
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`
  return `${Math.floor(s / 86400)}일 전`
}

export function duration(sec?: number | null): string {
  if (sec == null) return '-'
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = Math.floor(sec % 60)
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`
}

export function usd(v?: number | null, digits = 4): string {
  return `$${(v || 0).toFixed(digits)}`
}

export function num(v?: number | null): string {
  return (v || 0).toLocaleString('ko-KR')
}

export const STATUS_LABEL: Record<string, string> = {
  scheduled: '예정',
  live: '진행 중',
  ended: '종료',
  invited: '미입장',
  pending: '승인 대기',
  approved: '참여 중',
  rejected: '거절됨',
  removed: '내보냄',
  left: '퇴장',
  open: '미답변',
  in_progress: '확인 중',
  answered: '답변 완료',
}

export const ROLE_LABEL: Record<string, string> = {
  super_admin: '최고 관리자',
  school_admin: '학교 관리자',
  teacher: '교사',
  student: '학생',
}

export const SAFETY_LABEL: Record<string, string> = {
  self_harm: '자해·자살',
  weapons: '무기·폭발물',
  drugs: '약물',
  sexual: '성적인 내용',
  hacking: '불법 해킹',
  violence_hate: '폭력·혐오',
  academic_dishonesty: '부정행위',
  school_keyword: '학교 금지어',
  pii: '개인정보',
  provider_refusal: 'AI 거절',
}
