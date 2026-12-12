// 관리자: AI·결제/이용권·외부 연동·파일/작업·부정 수강 의심·감사 기록·기관 설정(화이트라벨).
import { Fragment, useState } from "react";
import { Card, DataTable, Empty, FormModal, Loading, Modal, Page, Pager, Progress, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, qs } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { bytes, dt, num, pct, rel, won } from "../../lib/format";

export function AI() {
  const st = useAsync(() => api.get("/api/admin/ai/status"), []);
  const usage = useAsync(() => api.get("/api/admin/ai/usage?days=30"), []);
  const [form, setForm] = useState(null);
  if (st.loading) return <Page title="AI"><Loading /></Page>;
  const s = st.data;
  const total = (usage.data?.rows || []).reduce((a, r) => ({ req: a.req + r.requests, tok: a.tok + r.input_tokens + r.output_tokens, cost: a.cost + r.cost_usd }), { req: 0, tok: 0, cost: 0 });
  return (
    <Page title="AI" actions={<button className="btn primary" onClick={() => setForm(s.tenant)}>기관 AI 설정</button>}>
      <div className="grid c3">
        {"ready" in s.providers ? (
          <Card title="사용 가능 여부">
            <div className="row between"><b>AI 기능</b>{s.providers.ready ? <span className="badge good">✓ 사용 가능</span> : <span className="badge warn">준비 안 됨</span>}</div>
            <div className="row between"><b>자동 자막(음성 인식)</b>{s.providers.stt_ready ? <span className="badge good">✓ 사용 가능</span> : <span className="badge warn">준비 안 됨</span>}</div>
            {(!s.providers.ready || !s.providers.stt_ready) && <p className="small muted">준비 안 된 기능은 플랫폼 운영자가 설정하면 사용할 수 있습니다.</p>}
          </Card>
        ) : (
          <Card title="제공자(플랫폼 관리자에게만 보임)">{Object.entries(s.providers).filter(([k]) => k !== "default").map(([k, v]) => (
            <div key={k} className="row between"><b>{k}</b>{v.configured ? <span className="badge good">✓ 연결됨 · {v.model}</span> : <span className="badge warn">! 연결 대기(API 키 필요)</span>}</div>))}
            <p className="small muted">기본 제공자: {s.providers.default}. 음성 인식(자동 자막)은 OpenAI 키가 있어야 합니다. 키는 서버 환경변수에만 둡니다.</p></Card>
        )}
        <Card title="이번 달 사용"><div className="stat"><span className="value">{num(s.month_tokens)}</span><span className="sub">토큰{s.tenant.monthly_token_limit ? ` / 한도 ${num(s.tenant.monthly_token_limit)}` : " (한도 없음)"}</span></div>
          {s.tenant.monthly_token_limit && <Progress value={s.month_tokens / s.tenant.monthly_token_limit} label="한도 사용률" />}</Card>
        <Card title="최근 30일"><div className="stat"><span className="value">{num(total.req)}건</span><span className="sub">{num(total.tok)} 토큰 · 추정 ${total.cost.toFixed(2)}</span></div>
          <p className="small muted">비용은 1M 토큰당 공개 단가로 계산한 추정치입니다.</p></Card>
      </div>
      <Card title="기능별 사용량" className="mt">{usage.loading ? <Loading /> : <DataTable rows={usage.data.rows} rowKey="feature" columns={[{ key: "feature", label: "기능" }, ...("ready" in s.providers ? [] : [{ key: "model", label: "모델" }]),
        { key: "ok", label: "결과", render: (r) => (r.ok ? "성공" : <span className="badge bad">실패</span>) }, { key: "requests", label: "요청", num: true },
        { key: "tok", label: "토큰(입/출)", num: true, render: (r) => `${num(r.input_tokens)} / ${num(r.output_tokens)}` }, { key: "cost_usd", label: "추정 비용", num: true, render: (r) => `$${r.cost_usd}` },
        { key: "avg_latency_ms", label: "평균 응답(ms)", num: true }]} empty="사용 기록이 없습니다" />}</Card>
      {usage.data?.errors.length > 0 && <Card title="최근 오류"><ul className="timeline">{usage.data.errors.map((e, i) => <li key={i}><time>{rel(e.at)}</time><span>{e.feature}: {e.error}</span></li>)}</ul></Card>}
      {form && <FormModal title="기관 AI 설정" initial={{ ...form, f_qa: form.features?.qa !== false, f_summary: form.features?.summary !== false, f_quiz_gen: form.features?.quiz_gen !== false,
        f_grade: form.features?.grade !== false, f_feedback: form.features?.feedback !== false, f_coach: form.features?.coach !== false, f_stt: form.features?.stt !== false }} onClose={() => setForm(null)}
        onSubmit={async (v) => { await api.put("/api/admin/ai/settings", { enabled: !!v.enabled, monthly_token_limit: v.monthly_token_limit || null, provider: v.provider || null, auto_stt: !!v.auto_stt,
          features: { qa: v.f_qa, summary: v.f_summary, quiz_gen: v.f_quiz_gen, grade: v.f_grade, feedback: v.f_feedback, coach: v.f_coach, stt: v.f_stt } }); st.reload(); }}
        fields={[{ name: "enabled", label: "AI 기능 사용", type: "checkbox" }, { name: "monthly_token_limit", label: "월 토큰 한도(비우면 없음)", type: "number" },
          ...("ready" in s.providers ? [] : [{ name: "provider", label: "선호 제공자", type: "select", options: [["anthropic", "Anthropic"], ["openai", "OpenAI"]] }]), { name: "auto_stt", label: "영상 변환 후 자동 자막 생성", type: "checkbox" },
          { name: "f_qa", label: "학습 도우미·영상 질문", type: "checkbox" }, { name: "f_summary", label: "요약·목차", type: "checkbox" }, { name: "f_quiz_gen", label: "문제 생성", type: "checkbox" },
          { name: "f_grade", label: "서술형 채점 제안", type: "checkbox" }, { name: "f_feedback", label: "과제 피드백", type: "checkbox" }, { name: "f_coach", label: "학습 상담", type: "checkbox" }, { name: "f_stt", label: "음성 인식", type: "checkbox" }]} />}
    </Page>
  );
}

export function Billing() {
  const [tab, setTab] = useState(() => new URLSearchParams(window.location.search).get("tab") || "orders");
  return (
    <Page title="결제·이용권">
      <Tabs value={tab} onChange={setTab} tabs={[["orders", "주문"], ["refunds", "환불 요청"], ["products", "상품"], ["coupons", "쿠폰"], ["grants", "이용권 지급"]]} />
      {tab === "orders" && <Orders />}{tab === "refunds" && <Refunds />}{tab === "products" && <Products />}{tab === "coupons" && <Coupons />}{tab === "grants" && <Grants />}
    </Page>
  );
}

const ORDER_STATUS = [["awaiting_deposit", "입금 대기"], ["pending", "결제 중"], ["paid", "결제 완료"], ["failed", "실패"], ["canceled", "취소"], ["refunded", "환불"], ["partial_refunded", "부분 환불"]];
const PROVIDER = { toss: "카드(토스)", bank: "무통장입금", mock: "모의 결제", free: "무료" };

function Orders() {
  const list = usePagedList((f) => api.get(`/api/admin/orders${qs({ ...f, size: 30 })}`), { status: "", q: "" });
  const [run] = useAction();
  const sum = list.data?.summary;
  return (
    <Card actions={sum && <span className="small">결제 합계 <b>{won(sum.paid_amount)}</b> · 환불 대기 {sum.refunds_requested}
      {sum.awaiting_deposit > 0 && <> · <button className="btn sm" onClick={() => list.setFilters({ ...list.filters, status: "awaiting_deposit" })}>입금 대기 {sum.awaiting_deposit}건 보기</button></>}</span>}>
      <div className="toolbar"><input className="input grow" placeholder="주문 번호·상품" value={list.filters.q} onChange={(e) => list.setFilters({ ...list.filters, q: e.target.value })} aria-label="검색" />
        <select className="input" value={list.filters.status} onChange={(e) => list.setFilters({ ...list.filters, status: e.target.value })} aria-label="상태">
          <option value="">모든 상태</option>{ORDER_STATUS.map(([s, l]) => <option key={s} value={s}>{l}</option>)}</select></div>
      <DataTable rows={list.data?.items} columns={[{ key: "order_no", label: "주문 번호", render: (o) => <span className="mono">{o.order_no}</span> }, { key: "user", label: "구매자", render: (o) => o.user.name },
        { key: "product_name", label: "상품" }, { key: "amount", label: "금액", num: true, render: (o) => won(o.amount) },
        { key: "provider", label: "결제 방법", render: (o) => <>{PROVIDER[o.provider] || o.provider}{o.provider === "bank" && o.depositor_name && <div className="small muted">입금자 {o.depositor_name}</div>}</> },
        { key: "status", label: "상태", render: (o) => <><Status value={o.status} />{o.status === "awaiting_deposit" && <div className="small muted">{dt(o.deposit_due_at, false)}까지</div>}</> },
        { key: "paid_at", label: "결제", render: (o) => dt(o.paid_at) }, { key: "failure_reason", label: "메모", render: (o) => <span className="small">{o.failure_reason}</span> },
        { key: "act", label: "", render: (o) => (o.provider === "bank" && (o.status === "awaiting_deposit" || (o.status === "canceled" && o.failure_reason === "입금 기한 지남")) ? <span className="row">
          <button className="btn sm primary" onClick={() => { if (confirm(`${o.depositor_name || o.user.name} 님의 ${won(o.amount)} 입금을 통장에서 확인하셨나요? 확인하면 바로 수강이 열립니다.`)) run(async () => { await api.post(`/api/admin/orders/${o.id}/confirm-deposit`); list.reload(); }, "입금을 확인했습니다. 수강이 열렸습니다."); }}>입금 확인</button>
          {o.status === "awaiting_deposit" && <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/orders/${o.id}/cancel`, { reason: prompt("취소 사유", "입금 확인 안 됨") || "입금 확인 안 됨" }); list.reload(); }, "주문을 취소했습니다.")}>취소</button>}</span> : null) }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
    </Card>
  );
}

function Refunds() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/refunds"), []);
  const [run] = useAction();
  if (loading) return <Loading />;
  return <Card><DataTable rows={data.items} columns={[{ key: "o", label: "주문", render: (r) => `${r.order.order_no} · ${r.order.product_name}` }, { key: "amount", label: "환불 금액", num: true, render: (r) => won(r.amount) },
    { key: "reason", label: "사유" }, { key: "created_at", label: "요청", render: (r) => rel(r.created_at) },
    { key: "how", label: "방법", render: (r) => (r.order.provider === "bank" ? <span className="small">무통장입금 — 직접 계좌로 돌려준 뒤 승인</span> : <span className="small">{PROVIDER[r.order.provider] || r.order.provider} — 승인하면 결제 취소</span>) },
    { key: "act", label: "", render: (r) => <span className="row"><button className="btn sm primary" onClick={() => {
      if (r.order.provider === "bank" && !confirm(`${won(r.amount)}을(를) 학습자 계좌로 직접 돌려주셨나요? 승인하면 이용권이 회수됩니다.`)) return;
      run(async () => { await api.post(`/api/admin/refunds/${r.id}`, { approve: true }); reload(); }, r.order.provider === "bank" ? "환불 완료로 처리했습니다." : "결제사에 취소를 요청하고 환불했습니다."); }}>승인</button>
      <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/refunds/${r.id}`, { approve: false, note: prompt("거절 사유") || "" }); reload(); })}>거절</button></span> }]} empty="환불 요청이 없습니다" /></Card>;
}

function Products() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/products"), []);
  const courses = useAsync(() => api.get("/api/admin/courses?size=200"), []);
  const curs = useAsync(() => api.get("/api/admin/curricula?size=200"), []);
  const [form, setForm] = useState(null);
  if (loading) return <Loading />;
  const ps = data.payment;
  return (
    <Card actions={<button className="btn primary sm" onClick={() => setForm({ kind: "course", price: 0, active: true })}>상품 추가</button>}>
      <div className={`alert ${ps.methods?.default && ps.methods.default !== "mock" ? "good" : "warn"}`}>학습자 결제: {[ps.methods?.toss && `카드(토스${ps.methods.toss_test_mode ? " 테스트 키" : ""})`, ps.methods?.bank && "무통장입금"].filter(Boolean).join(" · ") || "아직 연결된 결제 방법이 없습니다"}
        {" "}<a href="/admin/sales">판매 설정</a>{ps.mock?.ready && " · 개발 환경이라 '모의 결제'를 쓸 수 있습니다(운영에서는 꺼짐)."}</div>
      <DataTable rows={data.items} columns={[{ key: "name", label: "상품" }, { key: "kind", label: "종류" }, { key: "price", label: "가격", num: true, render: (p) => won(p.price) },
        { key: "duration_days", label: "기간(일)", num: true }, { key: "active", label: "판매", render: (p) => (p.active ? "판매 중" : "중지") }, { key: "act", label: "", render: (p) => <button className="btn sm" onClick={() => setForm(p)}>수정</button> }]} />
      {form && <FormModal title="상품" initial={form} onClose={() => setForm(null)} onSubmit={async (v) => { const body = { name: v.name, description: v.description, kind: v.kind, course_id: v.course_id || null, curriculum_id: v.curriculum_id || null,
        price: v.price || 0, duration_days: v.duration_days || null, billing_cycle: v.billing_cycle || null, active: !!v.active };
        if (form.id) await api.patch(`/api/admin/products/${form.id}`, body); else await api.post("/api/admin/products", body); reload(); }}
        fields={[{ name: "name", label: "이름", required: true, full: true }, { name: "kind", label: "종류", type: "select", placeholder: false, options: [["course", "강의"], ["curriculum", "교육과정 패키지"], ["pass", "기간제 전체 이용권"], ["subscription", "구독"]] },
          { name: "course_id", label: "강의", type: "select", number: true, show: (v) => v.kind === "course", options: (courses.data?.items || []).map((c) => [c.id, c.title]) },
          { name: "curriculum_id", label: "교육과정", type: "select", number: true, show: (v) => v.kind === "curriculum", options: (curs.data?.items || []).map((c) => [c.id, c.title]) },
          { name: "price", label: "가격(원)", type: "number" }, { name: "duration_days", label: "이용 기간(일, 30/90/365…)", type: "number" },
          { name: "billing_cycle", label: "구독 주기", type: "select", show: (v) => v.kind === "subscription", options: [["monthly", "월간"], ["yearly", "연간"]] },
          { name: "description", label: "설명", type: "textarea", full: true }, { name: "active", label: "판매", type: "checkbox" }]} />}
    </Card>
  );
}

function Coupons() {
  const products = useAsync(() => api.get("/api/admin/products").catch(() => ({ items: [] })), []);
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/coupons"), []);
  const [form, setForm] = useState(false);
  if (loading) return <Loading />;
  return (
    <Card actions={<button className="btn primary sm" onClick={() => setForm(true)}>쿠폰 만들기</button>}>
      <DataTable rows={data.items} columns={[{ key: "code", label: "코드", render: (c) => <span className="mono">{c.code}</span> }, { key: "v", label: "할인", render: (c) => (c.kind === "percent" ? `${c.value}%` : won(c.value)) },
        { key: "uses", label: "사용", render: (c) => `${c.uses}${c.max_uses ? `/${c.max_uses}` : ""}` }, { key: "period", label: "기간", render: (c) => `${dt(c.starts_at, false)} ~ ${dt(c.ends_at, false)}` }]} />
      {form && <FormModal title="쿠폰" initial={{ kind: "percent", per_user_once: true, active: true, product_ids: [] }} onClose={() => setForm(false)} onSubmit={async (v) => { await api.post("/api/admin/coupons", { ...v, product_ids: (v.product_ids || []).map(Number) }); reload(); }}
        fields={[{ name: "code", label: "코드(영문·숫자)", required: true }, { name: "kind", label: "방식", type: "select", placeholder: false, options: [["percent", "비율(%)"], ["amount", "금액(원)"]] },
          { name: "value", label: "값", type: "number", required: true }, { name: "max_uses", label: "총 사용 한도", type: "number" }, { name: "starts_at", label: "시작", type: "datetime" }, { name: "ends_at", label: "끝", type: "datetime" },
          { name: "product_ids", label: "적용 상품(고르지 않으면 전체)", type: "list", full: true, choices: (products.data?.items || []).map((x) => [x.id, x.name]) }, { name: "per_user_once", label: "1인 1회", type: "checkbox" }]} />}
    </Card>
  );
}

function Grants() {
  const list = usePagedList((f) => api.get(`/api/admin/entitlements${qs({ ...f, size: 30 })}`), { source: "" });
  const curs = useAsync(() => api.get("/api/admin/curricula?size=200"), []);
  const courses = useAsync(() => api.get("/api/admin/courses?size=200"), []);
  const [form, setForm] = useState(false);
  const [q, setQ] = useState("");
  const users = useAsync(() => (q ? api.get(`/api/admin/users${qs({ q, size: 10 })}`) : Promise.resolve({ items: [] })), [q]);
  const [sel, setSel] = useState([]);
  const [run] = useAction();
  return (
    <Card actions={<button className="btn primary sm" onClick={() => setForm(true)}>수동 지급</button>}>
      <DataTable rows={list.data?.items} columns={[{ key: "user", label: "사용자" }, { key: "scope", label: "범위", render: (e) => ({ all: "전체", curriculum: `교육과정 #${e.curriculum_id}`, course: `강의 #${e.course_id}` }[e.scope]) },
        { key: "source", label: "경로" }, { key: "ends_at", label: "만료", render: (e) => (e.ends_at ? dt(e.ends_at, false) : "무기한") },
        { key: "s", label: "상태", render: (e) => (e.revoked_at ? <span className="badge">회수: {e.revoke_reason}</span> : <span className="badge good">유효</span>) },
        { key: "act", label: "", render: (e) => !e.revoked_at && <button className="btn sm" onClick={() => { const r = prompt("회수 사유"); if (r) run(async () => { await api.post(`/api/admin/entitlements/${e.id}/revoke`, { reason: r }); list.reload(); }, "회수했습니다."); }}>회수</button> }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {form && <FormModal title="이용권 수동 지급(감사 기록에 남음)" initial={{ scope: "all", days: 30 }} onClose={() => { setForm(false); setSel([]); }}
        onSubmit={async (v) => { await api.post("/api/admin/entitlements", { ...v, user_ids: sel.map((u) => u.id) }); list.reload(); }}
        fields={[{ name: "scope", label: "범위", type: "select", placeholder: false, options: [["all", "전체 강의"], ["curriculum", "교육과정"], ["course", "강의"]] },
          { name: "curriculum_id", label: "교육과정", type: "select", number: true, show: (v) => v.scope === "curriculum", options: (curs.data?.items || []).map((c) => [c.id, c.title]) },
          { name: "course_id", label: "강의", type: "select", number: true, show: (v) => v.scope === "course", options: (courses.data?.items || []).map((c) => [c.id, c.title]) },
          { name: "days", label: "기간(일, 비우면 무기한)", type: "number" }, { name: "note", label: "메모", full: true }]}>
        {() => <div><input className="input" placeholder="받을 사람 검색" value={q} onChange={(e) => setQ(e.target.value)} aria-label="사용자 검색" />
          {(users.data?.items || []).map((u) => <label key={u.id} className="check" style={{ display: "flex" }}><input type="checkbox" checked={sel.some((x) => x.id === u.id)} onChange={(e) => setSel(e.target.checked ? [...sel, u] : sel.filter((x) => x.id !== u.id))} />{u.name}</label>)}
          <p className="small">선택 {sel.length}명</p></div>}
      </FormModal>}
    </Card>
  );
}

export function Integrations() {
  const { data, loading } = useAsync(() => api.get("/api/admin/integrations"), []);
  const keys = useAsync(() => api.get("/api/admin/api-keys"), []);
  const scorm = useAsync(() => api.get("/api/admin/scorm"), []);
  const lti = useAsync(() => api.get("/api/admin/lti/platforms"), []);
  const [newKey, setNewKey] = useState(null);
  const [keyForm, setKeyForm] = useState(false);
  const [ltiForm, setLtiForm] = useState(false);
  const [run, busy] = useAction();
  return (
    <Page title="외부 연동" desc="'연결 대기'인 기능은 플랫폼 운영자가 설정하면 사용할 수 있습니다.">
      <Card title="연동 상태">{loading ? <Loading /> : <DataTable rows={data.items} rowKey="name" columns={[{ key: "name", label: "서비스" }, { key: "status", label: "상태", render: (r) => <Status value={r.status} label={r.status === "connected" ? "연결됨" : "연결 대기"} /> },
        { key: "tested", label: "시험", render: (r) => (r.tested === false ? <span className="badge warn">적합성 시험 안 함</span> : "") }, { key: "requires", label: "필요한 것 / 메모", render: (r) => <span className="small">{r.requires || r.note || ""}</span> }]} />}
        <button className="btn sm" style={{ marginTop: 10 }} onClick={() => run(async () => { const r = await api.post("/api/admin/integrations/email/test"); if (!r.ok) throw new Error(r.message); }, "내 메일로 시험 발송했습니다.")}>이메일 시험 발송</button></Card>
      <Card title="기관 API 키(인사 시스템·xAPI)" actions={<button className="btn sm primary" onClick={() => setKeyForm(true)}>키 발급</button>}>
        {keys.loading ? <Loading /> : <DataTable rows={keys.data.items} columns={[{ key: "name", label: "이름" }, { key: "prefix", label: "앞자리", render: (k) => <span className="mono">{k.prefix}…</span> },
          { key: "scopes", label: "범위", render: (k) => k.scopes.join(", ") }, { key: "last_used_at", label: "최근 사용", render: (k) => rel(k.last_used_at) },
          { key: "act", label: "", render: (k) => (k.revoked_at ? <span className="badge">폐기됨</span> : <button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/api-keys/${k.id}`); keys.reload(); })}>폐기</button>) }]} />}
        <p className="small muted">인사 동기화: <span className="mono">POST /api/integrations/hr/sync</span>(헤더 X-Api-Key, 부서·직원 목록). xAPI: <span className="mono">/api/xapi/statements</span>.</p></Card>
      <Card title="SCORM 패키지">
        <form className="row" onSubmit={(e) => { e.preventDefault(); run(async () => { await api.post("/api/admin/scorm", new FormData(e.target)); e.target.reset(); scorm.reload(); }, "올렸습니다. 강의 차시에서 'SCORM'으로 연결하세요."); }}>
          <input type="file" name="file" accept=".zip" required aria-label="SCORM zip" /><input name="title" className="input" style={{ width: 200 }} placeholder="이름(선택)" aria-label="이름" /><button className="btn" disabled={busy}>올리기</button></form>
        <DataTable rows={scorm.data?.items} columns={[{ key: "title", label: "이름" }, { key: "version", label: "버전", render: (p) => `SCORM ${p.version}` }, { key: "launch_path", label: "시작 파일" }, { key: "created_at", label: "올린 날", render: (p) => dt(p.created_at, false) }]} empty="패키지가 없습니다" />
        <p className="small muted">SCORM 1.2·2004 콘텐츠(zip)를 올리면 학습자가 바로 열어 보고, 완료·점수가 기록됩니다.</p></Card>
      <Card title="LTI 1.3(이 LMS 를 외부 플랫폼의 도구로)" actions={<button className="btn sm" onClick={() => setLtiForm(true)}>플랫폼 등록</button>}>
        {lti.data && <><p className="small">로그인 시작 주소: <span className="mono">{lti.data.tool.login_initiation_url}</span><br />리디렉션 주소: <span className="mono">{lti.data.tool.redirect_uri}</span></p>
          <DataTable rows={lti.data.items} columns={[{ key: "issuer", label: "발급자" }, { key: "client_id", label: "클라이언트 ID" }, { key: "deployment_id", label: "배포 ID" }]} empty="등록된 플랫폼이 없습니다" /></>}
        <p className="small muted">외부 학습 플랫폼(LMS)에서 이 강의를 열 수 있게 연결합니다. 위 두 주소를 외부 플랫폼에 등록하고, 받은 정보를 '플랫폼 등록'에 넣으세요.</p></Card>
      {keyForm && <FormModal title="API 키 발급" initial={{ scopes: ["hr.sync"] }} onClose={() => setKeyForm(false)} onSubmit={async (v) => { setNewKey(await api.post("/api/admin/api-keys", v)); keys.reload(); }}
        fields={[{ name: "name", label: "이름", required: true }, { name: "scopes", label: "허용할 기능", type: "list", full: true, choices: [["hr.sync", "인사 정보 동기화"], ["xapi.read", "학습 기록 읽기(xAPI)"], ["xapi.write", "학습 기록 쓰기(xAPI)"], ["reports.read", "보고서 읽기"]] }]} />}
      {newKey && <Modal title="API 키" onClose={() => setNewKey(null)}><p>{newKey.notice}</p><input className="input mono" readOnly value={newKey.key} onFocus={(e) => e.target.select()} /></Modal>}
      {ltiForm && <FormModal title="LTI 플랫폼 등록" onClose={() => setLtiForm(false)} onSubmit={async (v) => { await api.post("/api/admin/lti/platforms", v); lti.reload(); }}
        fields={[{ name: "issuer", label: "Issuer", required: true, full: true }, { name: "client_id", label: "Client ID", required: true }, { name: "deployment_id", label: "Deployment ID" },
          { name: "auth_login_url", label: "OIDC 인증 주소", required: true, full: true }, { name: "auth_token_url", label: "토큰 주소", full: true }, { name: "jwks_url", label: "JWKS 주소", required: true, full: true }]} />}
    </Page>
  );
}

export function Storage() {
  const { can } = useAuth();
  const st = useAsync(() => (can("storage.manage") ? api.get("/api/admin/storage") : Promise.resolve(null)), []);
  const list = usePagedList((f) => api.get(`/api/admin/jobs${qs({ ...f, size: 30 })}`), { status: "", kind: "" });
  const [run] = useAction();
  const kinds = { video_original: "영상 원본", video_hls: "변환 영상", thumbnail: "썸네일", material: "강의 자료", submission: "과제 제출물", attachment: "첨부", scorm: "SCORM", export: "내보내기" };
  return (
    <Page title="파일·작업">
      {st.data && <Card title="저장 공간">
        {st.data.warning && <div className="alert warn">! 저장 공간이 85% 를 넘었습니다.</div>}
        <div className="row between"><b>{bytes(st.data.total_bytes)}</b><span className="muted">{st.data.quota_bytes ? `한도 ${bytes(st.data.quota_bytes)}` : "한도 없음"}</span></div>
        {st.data.quota_bytes && <Progress value={st.data.usage_ratio} label="저장 공간 사용률" />}
        <DataTable rows={st.data.by_kind} rowKey="kind" columns={[{ key: "kind", label: "종류", render: (r) => kinds[r.kind] || r.kind }, { key: "files", label: "개수", num: true }, { key: "bytes", label: "용량", num: true, render: (r) => bytes(r.bytes) }]} /></Card>}
      <Card title="작업 큐(영상 변환·자막·AI 요약…)" className="mt">
        <div className="toolbar"><select className="input" value={list.filters.status} onChange={(e) => list.setFilters({ ...list.filters, status: e.target.value })} aria-label="상태">
          <option value="">모든 상태</option>{["queued", "running", "done", "failed", "dead", "canceled"].map((s) => <option key={s} value={s}>{s}</option>)}</select>
          <select className="input" value={list.filters.kind} onChange={(e) => list.setFilters({ ...list.filters, kind: e.target.value })} aria-label="종류">
            <option value="">모든 작업</option>{["video.process", "ai.stt", "ai.translate", "ai.summary"].map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
        <DataTable rows={list.data?.items} columns={[{ key: "id", label: "#", num: true }, { key: "kind", label: "작업" }, { key: "status", label: "상태", render: (j) => <Status value={j.status} /> },
          { key: "progress", label: "진행", render: (j) => <Progress value={j.progress} /> }, { key: "attempts", label: "시도", render: (j) => `${j.attempts}/${j.max_attempts}` },
          { key: "error", label: "오류", render: (j) => <span className="small">{j.error?.split("\n")[0]}</span> }, { key: "created_at", label: "생성", render: (j) => rel(j.created_at) },
          { key: "act", label: "", render: (j) => <span className="row">{["failed", "dead", "canceled"].includes(j.status) && <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/jobs/${j.id}/retry`); list.reload(); }, "다시 대기열에 넣었습니다.")}>재시도</button>}
            {["queued", "running"].includes(j.status) && <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/jobs/${j.id}/cancel`); list.reload(); })}>중단</button>}</span> }]} />
        {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      </Card>
    </Page>
  );
}

export function Security() {
  const [status, setStatus] = useState("open");
  const list = usePagedList((f) => api.get(`/api/admin/suspicions${qs({ ...f, status, size: 30 })}`), { kind: "" }, [status]);
  const [run] = useAction();
  const kinds = { too_fast: "실제 시간보다 많은 재생 주장", rate_violation: "허용 배속 초과", tamper: "변조된 요청", parallel_playback: "동시에 여러 영상 재생", multi_device: "짧은 시간 여러 기기 로그인" };
  return (
    <Page title="부정 수강 의심 기록" desc="탐지는 '의심'일 뿐입니다. 학습 기록은 자동으로 지우지 않고, 인정되지 않은 재생 시간만 진행도에서 빠집니다.">
      <div className="toolbar">{[["open", "검토 대기"], ["dismissed", "해당 없음"], ["confirmed", "확인됨"]].map(([k, l]) => <button key={k} className={`btn sm ${status === k ? "primary" : ""}`} onClick={() => setStatus(k)}>{l}</button>)}
        {list.data && Object.entries(list.data.counts).map(([k, n]) => <span key={k} className="badge warn">{kinds[k] || k} {n}</span>)}</div>
      <DataTable rows={list.data?.items} columns={[{ key: "at", label: "시각", render: (s) => dt(s.created_at) }, { key: "user", label: "사용자", render: (s) => `${s.user.name} (${s.user.login_id})` },
        { key: "kind", label: "종류", render: (s) => kinds[s.kind] || s.kind }, { key: "detail", label: "내용", render: (s) => <span className="small mono">{JSON.stringify(s.detail)}</span> },
        { key: "session", label: "세션", render: (s) => s.session ? <span className="small">{s.session.device} · {s.session.ip} · 인정 {Math.round(s.session.played_seconds)}초 / 불인정 {Math.round(s.session.rejected_seconds)}초</span> : "-" },
        { key: "act", label: "", render: (s) => s.status === "open" && <span className="row"><button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/suspicions/${s.id}`, { status: "dismissed" }); list.reload(); })}>해당 없음</button>
          <button className="btn sm danger" onClick={() => run(async () => { await api.post(`/api/admin/suspicions/${s.id}`, { status: "confirmed", note: prompt("메모") || "" }); list.reload(); })}>확인</button></span> }]} empty="의심 기록이 없습니다" />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
    </Page>
  );
}

export function Audit() {
  const [tab, setTab] = useState("audit");
  const audit = usePagedList((f) => api.get(`/api/admin/audit-logs${qs({ ...f, size: 50 })}`), { action: "", q: "" });
  const logs = usePagedList((f) => api.get(`/api/admin/system-logs${qs({ ...f, size: 50 })}`), { level: "", source: "" });
  return (
    <Page title="감사 기록">
      <Tabs value={tab} onChange={setTab} tabs={[["audit", "관리 행위"], ["system", "오류·운영 로그"]]} />
      {tab === "audit" && <>
        <div className="toolbar"><select className="input" value={audit.filters.action} onChange={(e) => audit.setFilters({ ...audit.filters, action: e.target.value })} aria-label="종류">
          <option value="">모든 행위</option>{[["auth", "로그인·로그아웃"], ["user", "사용자"], ["role", "권한"], ["course", "강의"], ["grade", "성적"], ["enrollment", "수강 기록"], ["billing", "결제"], ["tenant", "기관 설정"], ["file", "파일 삭제"], ["export", "내보내기"], ["attendance", "출석"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <input className="input grow" placeholder="내용 검색" value={audit.filters.q} onChange={(e) => audit.setFilters({ ...audit.filters, q: e.target.value })} aria-label="검색" /></div>
        <DataTable rows={audit.data?.items} columns={[{ key: "created_at", label: "시각", render: (a) => dt(a.created_at) }, { key: "actor_name", label: "누가" }, { key: "action", label: "행위", render: (a) => <span className="mono">{a.action}</span> },
          { key: "summary", label: "내용" }, { key: "changes", label: "변경", render: (a) => <span className="small mono">{Object.keys(a.changes || {}).length ? JSON.stringify(a.changes).slice(0, 120) : ""}</span> }, { key: "ip", label: "IP" }]} />
        {audit.data && <Pager page={audit.page} size={50} total={audit.data.total} onPage={audit.setPage} />}</>}
      {tab === "system" && <>
        <div className="toolbar"><select className="input" value={logs.filters.level} onChange={(e) => logs.setFilters({ ...logs.filters, level: e.target.value })} aria-label="수준"><option value="">모든 수준</option><option value="error">오류</option><option value="warning">경고</option><option value="info">정보</option></select>
          <select className="input" value={logs.filters.source} onChange={(e) => logs.setFilters({ ...logs.filters, source: e.target.value })} aria-label="출처"><option value="">모든 출처</option>{["frontend", "player", "job", "ai", "notify", "payment", "auth", "backup", "scheduler"].map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
        <DataTable rows={logs.data?.items} columns={[{ key: "created_at", label: "시각", render: (l) => dt(l.created_at) }, { key: "level", label: "수준", render: (l) => <span className={`badge ${l.level === "error" ? "bad" : l.level === "warning" ? "warn" : ""}`}>{l.level}</span> },
          { key: "source", label: "출처" }, { key: "message", label: "내용" }, { key: "context", label: "상세", render: (l) => <span className="small mono">{JSON.stringify(l.context).slice(0, 120)}</span> }]} />
        {logs.data && <Pager page={logs.page} size={50} total={logs.data.total} onPage={logs.setPage} />}</>}
    </Page>
  );
}

export function Settings() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/tenant"), []);
  const { setTenant, tenant } = useAuth();
  const [run] = useAction();
  if (loading) return <Page title="기관 설정"><Loading /></Page>;
  const t = data.tenant, s = data.settings, b = t.branding || {};
  return (
    <Page title="기관 설정" desc={`${t.name} · ${t.slug} · 계약 ${dt(t.contract_start, false)} ~ ${dt(t.contract_end, false)}`}>
      <div className="grid c2">
        <Card title="브랜딩(기관 홈페이지)">
          <form onSubmit={(e) => { e.preventDefault(); const fd = Object.fromEntries(new FormData(e.target)); run(async () => { const nb = await api.put("/api/admin/tenant/branding", fd); setTenant({ ...tenant, branding: nb });
            document.documentElement.style.setProperty("--brand", nb.primary_color); reload(); }, "저장했습니다."); }}>
            <label className="field"><span>사이트 이름</span><input name="site_title" className="input" defaultValue={b.site_title} /></label>
            <label className="field"><span>대표 색</span><input name="primary_color" type="color" className="input" style={{ width: 80, padding: 2 }} defaultValue={b.primary_color || "#2457d6"} /></label>
            <label className="field"><span>메인 문구</span><input name="hero_title" className="input" defaultValue={b.hero_title} /></label>
            <label className="field"><span>메인 설명</span><input name="hero_text" className="input" defaultValue={b.hero_text} /></label>
            <label className="field"><span>로그인 화면 안내</span><input name="login_message" className="input" defaultValue={b.login_message} /></label>
            <label className="field"><span>테마</span><select name="theme" className="input" defaultValue={b.theme || "auto"}><option value="auto">기기 설정</option><option value="light">밝게</option><option value="dark">어둡게</option></select></label>
            <button className="btn primary">저장</button></form>
          <label className="field" style={{ marginTop: 12 }}><span>로고(PNG·JPG·WEBP, 2MB)</span><input type="file" accept="image/png,image/jpeg,image/webp"
            onChange={(e) => { const fd = new FormData(); fd.append("file", e.target.files[0]); run(async () => { const nb = await api.post("/api/admin/tenant/logo", fd); setTenant({ ...tenant, branding: nb }); }, "로고를 바꿨습니다."); }} /></label>
          <p className="small muted">도메인: {data.domains.map((d) => d.domain).join(", ") || "없음"} · 자체 도메인 연결은 플랫폼 관리자에게 요청하세요.</p>
        </Card>
        <div className="stack">
          <SettingsForm title="가입·보안" section="security" values={{ ...s.security, signup_mode: s.signup.mode }} reload={reload}
            fields={[{ name: "signup_mode", label: "가입 방식", type: "select", placeholder: false, options: [["invite", "초대받은 사람만"], ["open", "누구나"], ["closed", "가입 막기"]] },
              { name: "max_sessions", label: "계정당 동시 로그인(0=제한 없음)", type: "number" }, { name: "max_devices", label: "등록 가능 기기 수(0=제한 없음)", type: "number" },
              { name: "watermark", label: "영상에 사용자 워터마크", type: "checkbox" }]}
            map={(v) => ({ signup: { mode: v.signup_mode }, security: { max_sessions: v.max_sessions, max_devices: v.max_devices, watermark: !!v.watermark } })} />
          <SettingsForm title="학습" section="learning" values={s.learning} reload={reload} fields={[{ name: "inactive_days", label: "학습 중단으로 볼 미접속 일수", type: "number" }]} map={(v) => ({ learning: v })} />
          <SettingsForm title="포인트 기준" section="points" values={s.points} reload={reload}
            fields={[["lesson_complete", "차시 완료"], ["course_complete", "강의 완료"], ["curriculum_complete", "교육과정 완료"], ["attendance", "출석"], ["video_quiz_correct", "영상 퀴즈 정답"], ["exam_pass", "시험 합격"], ["assignment_submit", "과제 제출"], ["qna_answer_accepted", "답변 채택"]].map(([k, l]) => ({ name: k, label: l, type: "number" }))}
            map={(v) => ({ points: v })} />
          <SettingsForm title="개인정보" section="privacy" values={s.privacy} reload={reload} fields={[{ name: "retention_days_after_withdraw", label: "탈퇴 후 학습 기록 보관(일)", type: "number" }]} map={(v) => ({ privacy: v })} />
          <SettingsForm title="이용약관·개인정보 처리방침(기관 안내)" section="legal" values={s.legal} reload={reload}
            fields={[{ name: "privacy_officer", label: "기관 개인정보 담당자(이름·직책)", placeholder: "예: 교육팀장 홍길동" },
              { name: "privacy_contact", label: "담당자 연락처", placeholder: "이메일 또는 전화" },
              { name: "terms_extra", label: "이용약관에 덧붙일 내용", type: "textarea", full: true, rows: 4 },
              { name: "privacy_extra", label: "개인정보 처리방침에 덧붙일 내용", type: "textarea", full: true, rows: 4 }]}
            map={(v) => ({ legal: v })} note={<>학습자는 화면 아래 <a href="/terms" target="_blank" rel="noopener">이용약관</a>·<a href="/privacy" target="_blank" rel="noopener">개인정보 처리방침</a>에서 이 내용을 함께 봅니다.</>} />
          <SettingsForm title="공용 포털" section="portal" values={s.portal} reload={reload}
            fields={[{ name: "listed", label: "공용 포털의 기관 검색에 노출(학습자가 기관 이름으로 찾아 가입)", type: "checkbox" }]}
            map={(v) => ({ portal: { listed: !!v.listed } })} />
          <PrivacyRequests />
        </div>
      </div>
    </Page>
  );
}

function SettingsForm({ title, values, fields, map, reload, note }) {
  const [open, setOpen] = useState(false);
  const shown = (v) => (typeof v === "boolean" ? (v ? "켜짐" : "꺼짐") : (v === "" || v == null ? "-" : String(v)));
  return (
    <Card title={title} actions={<button className="btn sm" onClick={() => setOpen(true)}>수정</button>}>
      {note && <p className="small muted" style={{ marginTop: 0 }}>{note}</p>}
      <dl className="kv">{fields.map((f) => <Fragment key={f.name}><dt>{f.label}</dt><dd style={{ whiteSpace: "pre-wrap" }}>{shown(values?.[f.name])}</dd></Fragment>)}</dl>
      {open && <FormModal title={title} initial={values} fields={fields} onClose={() => setOpen(false)} onSubmit={async (v) => { await api.put("/api/admin/tenant/settings", map(v)); reload(); }} />}
    </Card>
  );
}

function PrivacyRequests() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/privacy-requests"), []);
  const [run] = useAction();
  if (loading) return <Loading />;
  return (
    <Card title="개인정보 삭제 요청">
      <DataTable rows={data.items} columns={[{ key: "user_id", label: "사용자 #" }, { key: "kind", label: "종류" }, { key: "note", label: "메모" }, { key: "created_at", label: "요청", render: (r) => rel(r.created_at) },
        { key: "act", label: "", render: (r) => <span className="row"><button className="btn sm danger" onClick={() => run(async () => { await api.post(`/api/admin/privacy-requests/${r.id}`, { action: "approve" }); reload(); }, "식별 정보를 지웠습니다.")}>승인(익명화)</button>
          <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/privacy-requests/${r.id}`, { action: "reject", note: prompt("거절 사유") || "" }); reload(); })}>거절</button></span> }]} empty="대기 중인 요청이 없습니다" />
    </Card>
  );
}
