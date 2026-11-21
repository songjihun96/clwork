// 이용권·연회비: 강사가 직접 가입한 플랫폼의 연회비·저장공간 추가 결제.
// 돈은 운영자에게 내는 것이고(학습자에게 받는 '결제·이용권'과 다르다), 금액·기간은 서버가 정한다.
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Card, DataTable, Empty, Loading, Modal, Page, Progress, Stat, Status, useAction, useAsync } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { BILLING_STATE } from "../../components/BillingBanner";
import { bytes, dt, won } from "../../lib/format";

function loadToss() {
  return new Promise((ok, fail) => {
    if (window.TossPayments) return ok(window.TossPayments);
    const s = document.createElement("script");
    s.src = "https://js.tosspayments.com/v1/payment";
    s.onload = () => ok(window.TossPayments);
    s.onerror = () => fail(new Error("결제 모듈을 불러오지 못했습니다."));
    document.head.appendChild(s);
  });
}

export function Plan() {
  const { data, loading, reload } = useAsync(() => api.get("/api/saas/billing"), []);
  const { setTenant } = useAuth();
  // 결제 뒤에는 관리 화면 위 안내 띠(기관 정보의 billing)도 새로
  const refresh = () => api.get("/api/auth/tenant").then(setTenant).catch(() => {});
  const [sp, setSp] = useSearchParams();
  const [buy, setBuy] = useState(null);
  const [result, setResult] = useState(null);
  const [guide, setGuide] = useState(null);
  const [run] = useAction();

  // 토스 결제창에서 돌아왔을 때: 서버가 승인 API 로 확정한다
  useEffect(() => {
    const paymentKey = sp.get("paymentKey"), orderId = sp.get("orderId"), amount = sp.get("amount");
    if (paymentKey && orderId) {
      run(async () => {
        const o = await api.post("/api/saas/orders/confirm", { order_no: orderId, payment_key: paymentKey, amount: Number(amount) });
        setResult({ ok: true, title: o.title });
        reload();
        refresh();
      }).then((r) => r === undefined && setResult({ ok: false }));
      setSp({});
    } else if (sp.get("code")) {
      setResult({ ok: false, message: sp.get("message") });
      setSp({});
    }
  }, []); // eslint-disable-line

  if (loading || !data) return <Page title="이용권·연회비"><Loading /></Page>;
  if (data.managed) {
    return (
      <Page title="이용권·연회비">
        <Card><p>이 기관은 운영자와 맺은 계약으로 이용합니다{data.ends_at && ` (${dt(data.ends_at, false)}까지)`}. 연장·변경은 운영자에게 문의하세요.</p></Card>
      </Page>
    );
  }
  const [label, tone] = BILLING_STATE[data.state] || [data.state, ""];
  const L = data.limits;
  const quotaBytes = (L.storage_quota_mb || 0) * 1024 * 1024;
  const plan = data.plan || data.catalog.plans[0];
  const done = () => { setBuy(null); reload(); refresh(); };
  const waiting = data.orders.find((o) => o.status === "awaiting_deposit");
  return (
    <Page title="이용권·연회비" desc="이 플랫폼을 쓰려고 운영자에게 내는 연회비와 저장공간 추가입니다. 학습자에게 받는 강의 결제는 '결제·이용권'에서 관리합니다.">
      {result && <div className={`alert ${result.ok ? "good" : "bad"}`} role="status">{result.ok ? `✓ 결제가 완료되었습니다: ${result.title}` : `결제가 완료되지 않았습니다. ${result.message || ""}`}</div>}
      {waiting && (
        <div className="alert warn" role="status"><div>
          <b>입금을 기다리고 있습니다</b> — {waiting.title} {won(waiting.amount)}을 {dt(waiting.deposit?.due_at, false)}까지 입금해 주세요. 운영자가 확인하면 바로 이용 기간이 열립니다.
          <div style={{ marginTop: 6 }}><button className="btn sm primary" onClick={() => setGuide(waiting)}>입금 계좌 보기</button></div>
        </div></div>)}
      <div className="grid c4" style={{ marginBottom: 14 }}>
        <Stat label="상태" value={<span className={`badge ${tone}`}>{label}</span>} sub={plan?.name} />
        <Stat label={data.state === "trial" ? "체험 끝" : "이용 기간 끝"} value={data.ends_at ? dt(data.ends_at, false) : "-"}
          sub={data.state === "grace" ? `유예 ${dt(data.grace_until, false)}까지` : data.ends_at ? `${data.days_left}일 남음` : "결제 전"} />
        <Stat label="회원" value={`${L.users}${L.max_users ? ` / ${L.max_users}` : ""}명`} sub={L.max_users ? "한도" : "제한 없음"} />
        <Stat label="저장공간" value={`${bytes(L.storage_used_bytes)} / ${L.storage_quota_mb ? bytes(quotaBytes) : "-"}`} />
      </div>
      {L.storage_quota_mb > 0 && <Card><Progress value={quotaBytes ? Math.min(L.storage_used_bytes / quotaBytes, 1) : 0} label="저장공간 사용" /></Card>}

      <div className="grid c2" style={{ marginTop: 14 }}>
        <Card title="연회비">
          {plan && <>
            <p><b>{plan.name}</b> · 1년 {won(plan.annual_price)}</p>
            <p className="small muted">{plan.description}</p>
            <ul className="small">
              <li>저장공간 {bytes(plan.storage_mb * 1024 * 1024)}{plan.max_users ? ` · 회원 ${plan.max_users}명까지` : " · 회원 수 제한 없음"}</li>
              <li>기간이 끝나도 {data.grace_days}일 동안은 그대로 쓸 수 있고, 그 뒤에는 관리 기능과 새 판매가 잠깁니다(학습자는 받은 강의를 계속 봅니다).</li>
              <li>다음 해 연회비는 기간이 {data.renew_window_days}일 남았을 때부터 미리 낼 수 있고, 끝나는 날부터 1년이 이어집니다.</li>
            </ul>
          </>}
          {data.can_renew
            ? <button className="btn primary" disabled={!!waiting} title={waiting ? "입금을 기다리는 주문이 있습니다" : undefined} onClick={() => setBuy({ kind: "plan", plan_key: plan.key })}>{data.billing_mode === "paid" ? "다음 해 연회비 결제" : "연회비 결제하고 시작"}</button>
            : <p className="small muted">다음 해 결제는 {data.renew_window_days}일 전부터 열립니다.</p>}
        </Card>
        <Card title="부가 기능">
          {data.catalog.addons.filter((a) => a.kind === "storage").map((a) => (
            <div key={a.id} className="row between" style={{ marginBottom: 8 }}>
              <span><b>{a.name}</b> <span className="small muted">1년 {won(a.annual_price)} · 남은 기간만큼만 냅니다</span></span>
              <button className="btn" disabled={!data.can_buy_addons} onClick={() => setBuy({ kind: "addon", addon_key: a.key, quantity: 1, addon: a })}>추가</button>
            </div>
          ))}
          {data.catalog.addons.filter((a) => a.kind === "feature").map((a) => {
            const owned = data.addons.some((r) => r.kind === "feature" && r.name === a.name && !r.upcoming);
            return (
              <div key={a.id} className="row between" style={{ marginBottom: 8 }}>
                <span><b>{a.name}</b> <span className="small muted">1년 {won(a.annual_price)} · 남은 기간만큼만 냅니다</span>
                  {a.description && <span className="small muted" style={{ display: "block" }}>{a.description}</span>}</span>
                {owned ? <span className="badge good">쓰는 중</span>
                  : <button className="btn" disabled={!data.can_buy_addons} onClick={() => setBuy({ kind: "addon", addon_key: a.key, quantity: 1, addon: a })}>추가</button>}
              </div>);
          })}
          {!data.can_buy_addons && <p className="small muted">연회비 기간 중에 살 수 있습니다{data.state === "trial" ? " (체험 중에는 먼저 연회비를 결제해 주세요)" : ""}.</p>}
          {data.addons.length > 0 && <DataTable rows={data.addons} columns={[{ key: "name", label: "쓰는 중" }, { key: "quantity", label: "수량", num: true },
            { key: "storage_mb", label: "용량", num: true, render: (r) => (r.storage_mb ? bytes(r.storage_mb * 1024 * 1024) : "-") },
            { key: "ends_at", label: "기간", render: (r) => `${r.upcoming ? `${dt(r.starts_at, false)}부터 ` : ""}${dt(r.ends_at, false)}까지` }]} />}
        </Card>
      </div>

      <Card title="결제 내역" className="mt">
        {data.orders.length ? <DataTable rows={data.orders} columns={[{ key: "created_at", label: "주문일", render: (o) => dt(o.created_at, false) },
          { key: "title", label: "내용" }, { key: "amount", label: "금액", num: true, render: (o) => won(o.amount) },
          { key: "period", label: "기간", render: (o) => (o.period_start ? `${dt(o.period_start, false)} ~ ${dt(o.period_end, false)}` : "-") },
          { key: "status", label: "상태", render: (o) => <Status value={o.status} /> },
          { key: "receipt", label: "", render: (o) => (
            <span className="row">
              {o.receipt_url && <a className="btn sm" href={o.receipt_url} target="_blank" rel="noreferrer">영수증</a>}
              {o.status === "awaiting_deposit" && <>
                <button className="btn sm primary" onClick={() => setGuide(o)}>입금 안내</button>
                <button className="btn sm" onClick={() => confirm("이 무통장입금 신청을 취소할까요?") && run(async () => { await api.post(`/api/saas/orders/${o.id}/cancel`); reload(); }, "신청을 취소했습니다.")}>취소</button>
              </>}
              {o.status === "canceled" && o.failure_reason && <span className="small muted">{o.failure_reason}</span>}
            </span>) }]} />
          : <Empty title="결제 내역이 없습니다" />}
        <p className="small muted">결제 후 7일 안에는 전액, 그 뒤에는 남은 기간 금액에서 10%를 빼고 환불합니다(<a href="/terms/instructor" target="_blank" rel="noreferrer">강사 이용약관</a>). 환불·세금계산서는 운영자에게 문의하세요.</p>
      </Card>
      {buy && <Checkout req={buy} payment={data.payment} onClose={() => setBuy(null)} onDone={done} setResult={setResult}
        onBank={(o) => { setBuy(null); reload(); setGuide(o); }} />}
      {guide && <SaasBankGuide o={guide} onClose={() => setGuide(null)} />}
    </Page>
  );
}

// 운영자 계좌 입금 안내(신청 직후와 '결제 내역'의 '입금 안내')
function SaasBankGuide({ o, onClose }) {
  const d = o.deposit || {};
  return (
    <Modal title="입금을 기다리고 있습니다" onClose={onClose} footer={<button className="btn primary" onClick={onClose}>확인</button>}>
      <p><b>{o.title}</b></p>
      <dl className="kv">
        <dt>입금 금액</dt><dd><b>{won(o.amount)}</b></dd>
        <dt>입금 계좌</dt><dd>{d.bank_name} <span className="mono">{d.account_no}</span> (예금주 {d.holder})</dd>
        <dt>입금자명</dt><dd>{d.depositor}</dd>
        <dt>입금 기한</dt><dd>{dt(d.due_at)}</dd>
      </dl>
      <p className="small muted">입금자명과 금액이 같아야 빨리 확인됩니다. 운영자가 입금을 확인하면 이용 기간이 열리고 알림을 보내 드립니다. 기한이 지나면 신청이 취소됩니다(늦게 입금했다면 운영자에게 알려 주세요).</p>
    </Modal>
  );
}

function Checkout({ req, payment, onClose, onDone, setResult, onBank }) {
  const { user } = useAuth();
  const [method, setMethod] = useState(payment.default === "toss" ? "toss" : payment.bank ? "bank" : null);
  const [depositor, setDepositor] = useState(user?.name || "");
  const [qty, setQty] = useState(req.quantity || 1);
  const [q, setQ] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const body = { kind: req.kind, plan_key: req.plan_key, addon_key: req.addon_key, quantity: qty };
  useEffect(() => {
    setErr(null);
    api.post("/api/saas/quote", body).then(setQ).catch((e) => { setQ(null); setErr(e.message); });
  }, [qty]); // eslint-disable-line

  const go = async (provider) => {
    setBusy(true);
    setErr(null);
    try {
      const o = await api.post("/api/saas/orders", { ...body, provider, depositor_name: provider === "bank" ? depositor : null });
      if (o.provider === "bank") return onBank(o);
      if (o.provider === "mock") {
        const r = await api.post("/api/saas/orders/confirm", { order_no: o.order_no, payment_key: o.mock_payment_key, amount: o.amount });
        setResult({ ok: true, title: r.title });
        return onDone();
      }
      const Toss = await loadToss();
      const back = `${location.origin}/admin/plan`;
      await Toss(o.toss.client_key).requestPayment("카드", { amount: o.amount, orderId: o.order_no, orderName: o.toss.order_name,
        customerName: o.toss.customer_name, successUrl: back, failUrl: back });
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="결제" onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>취소</button>
      {payment.mock && <button className="btn" disabled={busy || !q} onClick={() => go("mock")} title="개발·테스트 전용. 실제 돈이 오가지 않습니다.">모의 결제(테스트)</button>}
      {method === "toss" && <button className="btn primary" disabled={busy || !q} onClick={() => go("toss")}>카드 결제</button>}
      {method === "bank" && <button className="btn primary" disabled={busy || !q || !depositor.trim()} onClick={() => go("bank")}>무통장입금 신청</button>}</>}>
      {req.kind === "addon" && req.addon?.kind !== "feature" && (
        <label className="field"><span>수량</span>
          <input className="input" type="number" min={1} max={req.addon?.max_quantity || 10} value={qty} onChange={(e) => setQty(Math.max(1, Number(e.target.value) || 1))} /></label>
      )}
      {q ? <>
        <DataTable rows={q.lines.map((l, i) => ({ id: i, ...l }))} columns={[{ key: "label", label: "항목" }, { key: "amount", label: "금액", num: true, render: (l) => won(l.amount) }]} />
        <p className="row between" style={{ marginTop: 8 }}><b>합계</b><b style={{ fontSize: 18 }}>{won(q.amount)}</b></p>
        <p className="small muted">이용 기간: {dt(q.period_start, false)} ~ {dt(q.period_end, false)}. 금액은 서버가 계산합니다.</p>
      </> : !err && <Loading />}
      {payment.default === "toss" && payment.bank && (
        <fieldset style={{ border: 0, padding: 0, margin: "12px 0 0", display: "grid", gap: 6 }}><legend style={{ fontWeight: 600, marginBottom: 6 }}>결제 방법</legend>
          <label className="check"><input type="radio" name="spm" checked={method === "toss"} onChange={() => setMethod("toss")} /> 카드 결제</label>
          <label className="check"><input type="radio" name="spm" checked={method === "bank"} onChange={() => setMethod("bank")} /> 무통장입금</label>
        </fieldset>)}
      {method === "bank" && payment.bank && (
        <div className="alert info" style={{ display: "block", marginTop: 12 }}>
          <b>무통장입금</b> · {payment.bank.bank_name} <span className="mono">{payment.bank.account_no}</span> (예금주 {payment.bank.holder})<br />
          <span className="small">신청 후 {payment.bank.deposit_days}일 안에 입금하면 운영자가 확인한 뒤 이용 기간이 열립니다. 이용 기간은 입금 확인일부터 셉니다.</span>
          <label className="field" style={{ marginTop: 8 }}><span>입금자명</span><input className="input" value={depositor} onChange={(e) => setDepositor(e.target.value)} maxLength={50} /></label>
        </div>)}
      {!payment.default && !payment.bank && <p className="small muted">결제가 아직 연결되지 않았습니다. 운영자에게 문의하세요.</p>}
      {err && <div className="alert bad" role="alert">{err}</div>}
    </Modal>
  );
}
