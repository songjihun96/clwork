// UDS AI Guardian 브라우저 SDK 타입(TypeScript 프로젝트용). 구현은 guardian-browser.js(의존성 없음).
// 화면은 키를 갖지 않는다 — 오류는 같은 주소의 서비스 서버(/api/_guardian/client-errors)로 보내고,
// 서버의 Python SDK 가 서명해서 Guardian 으로 넘긴다.

export type GuardianKind =
  | 'js_error' | 'unhandled_rejection' | 'render_error' | 'page_load_failure' | 'render_blank' | 'api_failure'

export interface InitOptions {
  enabled?: boolean          // false 면 아무것도 하지 않음(기본: 켬)
  endpoint?: string          // 기본 '/api/_guardian/client-errors'
  release?: string           // 빌드 버전(64자)
  rootId?: string            // 빈 화면 감지할 요소 id(기본 'root')
  maxPerMinute?: number
  maxPerPage?: number
  flushMs?: number
}

export function init(opts?: InitOptions): void
export function capture(kind: GuardianKind, fields?: Record<string, unknown>): void
export function flush(useBeacon?: boolean): Promise<boolean>
export function reportApiFailure(f: { method?: string; path?: string; status?: number; ms?: number; message?: string }): void
export function scrub(text: string, limit?: number): string
export function normalizePath(path: string): string

export interface BoundaryProps { boundary?: string; name?: string; fallback?: unknown; children?: unknown }
// React 를 넘겨서 ErrorBoundary 클래스를 만든다(SDK 가 React 에 묶이지 않게).
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function createErrorBoundary(React: any): any
