// 이용권 구매·결제 내역·환불 요청.
// 결제 확정은 서버가 결제사 승인 API 로 한다. 화면은 결제창을 띄우고 결과 키를 서버에 넘길 뿐이다.
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Card, DataTable, Empty, FormModal, Loading, Modal, Page, Status, Tabs, useAction, useAsync } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { api } from "../../lib/api";
import { dt, won } from "../../lib/format";

const KIND = { course: "강의", curriculum: "교육과정", pass: "전체 이용권", subscription: "구독" };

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

export function Store() {
  const [sp, setSp] = useSearchParams();
  const [tab, setTab] = useState(sp.get("tab") || "products");
  const prods = useAsync(() => api.get("/api/products"), []);
  const [buy, setBuy] = useState(null);
  const [run] = useAction();
  const [result, setResult] = useState(null);
  const [bankOrder, setBankOrder] = useState(null);

  // 토스 결제창에서 돌아왔을 때: 서버가 승인 API 로 확정한다
  useEffect(() => {
    const paymentKey = sp.get("paymentKey"), orderId = sp.get("orderId"), amount = sp.get("amount");
    if (paymentKey && orderId) {
      run(async () => {
        const o = await api.post("/api/orders/confirm", { order_no: orderId, payment_key: paymentKey, amount: Number(amount) });
        setResult({ ok: true, o });
      }).then((r) => r === undefined && setResult({ ok: false }));
      setSp({ tab: "orders" });
      setTab("orders");
    } else if (sp.get("code")) setResult({ ok: false, message: sp.get("message") });
  }, []); // eslint-disable-line

  const course = sp.get("course");
  const items = (prods.data?.items || []).filter((p) => !course || String(p.course_id) === course || p.kind === "pass");
  return (
    <Page title="이용권">
      {result && <div className={`alert ${result.ok ? "good" : "bad"}`}>{result.ok ? `✓ 결제가 완료되었습니다: ${result.o.product_name}` : `결제가 완료되지 않았습니다. ${result.message || ""}`}</div>}
      <Tabs value={tab} onChange={setTab} tabs={[["products", "구매"], ["orders", "결제 내역"], ["mine", "내 이용권"]]} />
      {tab === "products" && (prods.loading ? <Loading /> : items.length ? <div className="grid auto">{items.map((p) => (
        <div key={p.id} className="card"><span className="badge">{KIND[p.kind]}</span><h3 style={{ marginTop: 8 }}>{p.name}</h3>
          <p className="muted small">{p.description}{p.duration_days && ` · ${p.duration_days}일`}{p.billing_cycle && ` · ${p.billing_cycle === "monthly" ? "월" : "연"} 결제`}</p>
          <div className="row between"><b style={{ fontSize: 18 }}>{won(p.price)}</b><button className="btn primary" onClick={() => setBuy(p)}>구매</button></div></div>))}</div>
        : <Empty title="판매 중인 이용권이 없습니다" />)}
      {tab === "orders" && <Orders />}
      {tab === "mine" && <Mine />}
      {prods.data?.seller && <p className="small muted" style={{ marginTop: 16 }}>판매자 {prods.data.seller.name}{prods.data.seller.biz_no && ` · 사업자등록번호 ${prods.data.seller.biz_no}`}{prods.data.seller.mail_order_no && ` · 통신판매업 ${prods.data.seller.mail_order_no}`}
        {(prods.data.seller.phone || prods.data.seller.email) && ` · 문의 ${prods.data.seller.phone || prods.data.seller.email}`} · 결제·환불 문의는 판매자에게 해 주세요.</p>}
      {buy && <Checkout p={buy} pay={prods.data.payment} mock={prods.data.mock_enabled} onClose={() => setBuy(null)}
        onDone={(o) => { setBuy(null); if (o.status === "awaiting_deposit") setBankOrder(o); else setResult({ ok: true, o }); setTab("orders"); }} />}
      {bankOrder && <BankGuide o={bankOrder} onClose={() => setBankOrder(null)} />}
    </Page>
  );
}

function Checkout({ p, pay, mock, onClose, onDone }) {
  const { user } = useAuth();
  const [coupon, setCoupon] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [method, setMethod] = useState(pay?.toss ? "toss" : pay?.bank ? "bank" : null);
  const [depositor, setDepositor] = useState(user?.name || "");
  const go = async (provider) => {
    setBusy(true);
    setErr(null);
    try {
      const o = await api.post("/api/orders", { product_id: p.id, coupon: coupon || null, provider, depositor_name: provider === "bank" ? depositor : null });
      if (o.status === "paid" || o.status === "awaiting_deposit") return onDone(o);
      if (o.provider === "mock") {
        const r = await api.post("/api/orders/confirm", { order_no: o.order_no, payment_key: o.mock_payment_key, amount: o.amount });
        return onDone(r);
      }
      const Toss = await loadToss();
      const toss = Toss(o.toss.client_key);
      const back = `${location.origin}/store`;
      await toss.requestPayment("카드", { amount: o.amount, orderId: o.order_no, orderName: o.toss.order_name, customerName: o.toss.customer_name,
        successUrl: back, failUrl: back });
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="결제" onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>취소</button>
      {mock && p.price > 0 && <button className="btn" disabled={busy} onClick={() => go("mock")} title="개발·테스트 전용. 실제 돈이 오가지 않습니다.">모의 결제(테스트)</button>}
      {p.price > 0 && method === "toss" && <button className="btn primary" disabled={busy} onClick={() => go("toss")}>카드 결제</button>}
      {p.price > 0 && method === "bank" && <button className="btn primary" disabled={busy || !depositor.trim()} onClick={() => go("bank")}>입금 계좌 받기</button>}
      {p.price === 0 && <button className="btn primary" disabled={busy} onClick={() => go(null)}>무료로 받기</button>}</>}>
      <p><b>{p.name}</b> · {won(p.price)}</p>
      {p.price > 0 && pay?.toss && pay?.bank && (
        <fieldset style={{ border: 0, padding: 0, margin: "0 0 10px", display: "grid", gap: 6 }}><legend style={{ fontWeight: 600, marginBottom: 6 }}>결제 방법</legend>
          <label className="check"><input type="radio" name="pm" checked={method === "toss"} onChange={() => setMethod("toss")} /> 카드 결제</label>
          <label className="check"><input type="radio" name="pm" checked={method === "bank"} onChange={() => setMethod("bank")} /> 무통장입금</label>
        </fieldset>)}
      {p.price > 0 && method === "bank" && (
        <div className="alert info" style={{ display: "block" }}>
          <b>{pay.bank.bank_name} {pay.bank.account}</b> (예금주 {pay.bank.holder})<br />
          <span className="small">주문 후 {pay.bank.deposit_days}일 안에 입금하면 판매자가 확인한 뒤 수강이 열립니다. 기한이 지나면 주문이 취소됩니다.</span>
          <label className="field" style={{ marginTop: 8 }}><span>입금자명</span><input className="input" value={depositor} onChange={(e) => setDepositor(e.target.value)} maxLength={60} /></label>
        </div>)}
      <label className="field"><span>할인 쿠폰</span><input className="input" value={coupon} onChange={(e) => setCoupon(e.target.value)} placeholder="쿠폰 코드(선택)" /></label>
      <p className="small muted">최종 금액은 서버가 쿠폰을 확인해 정합니다.{p.price > 0 && !pay?.toss && !pay?.bank && " 아직 결제 방법이 연결되지 않아 지금은 결제할 수 없습니다."}
        {pay?.toss_test_mode && " (카드 결제가 테스트 키로 연결되어 실제 돈이 오가지 않습니다)"}</p>
      {err && <div className="alert bad" role="alert">{err}</div>}
    </Modal>
  );
}

function BankGuide({ o, onClose }) {
  const b = o.bank_info || {};
  return (
    <Modal title="입금을 기다리고 있습니다" onClose={onClose} footer={<button className="btn primary" onClick={onClose}>확인</button>}>
      <p><b>{o.product_name}</b></p>
      <dl className="kv">
        <dt>입금 금액</dt><dd><b>{won(o.amount)}</b></dd>
        <dt>입금 계좌</dt><dd>{b.bank_name} <span className="mono">{b.account}</span> (예금주 {b.holder})</dd>
        <dt>입금자명</dt><dd>{o.depositor_name}</dd>
        <dt>입금 기한</dt><dd>{dt(o.deposit_due_at)}</dd>
      </dl>
      <p className="small muted">판매자가 입금을 확인하면 바로 수강할 수 있고 알림을 보내 드립니다. 이 안내는 '결제 내역'에서 다시 볼 수 있습니다.</p>
    </Modal>
  );
}

function Orders() {
  const { data, loading, reload } = useAsync(() => api.get("/api/orders"), []);
  const [refund, setRefund] = useState(null);
  const [guide, setGuide] = useState(null);
  const [run] = useAction();
  if (loading) return <Loading />;
  return (
    <>
      <DataTable rows={data.items} columns={[{ key: "order_no", label: "주문 번호", render: (r) => <span className="mono">{r.order_no}</span> },
        { key: "product_name", label: "상품" }, { key: "amount", label: "금액", num: true, render: (r) => won(r.amount) },
        { key: "discount", label: "할인", num: true, render: (r) => (r.discount ? won(r.discount) : "-") },
        { key: "status", label: "상태", render: (r) => <Status value={r.status} /> }, { key: "paid_at", label: "결제일", render: (r) => dt(r.paid_at) },
        { key: "act", label: "", render: (r) => <span className="row">{r.receipt_url && <a className="btn sm" href={r.receipt_url} target="_blank" rel="noreferrer">영수증</a>}
          {["paid", "partial_refunded"].includes(r.status) && <button className="btn sm" onClick={() => setRefund(r)}>환불 요청</button>}
          {r.status === "awaiting_deposit" && <><button className="btn sm primary" onClick={() => setGuide(r)}>입금 안내</button>
            <button className="btn sm" onClick={() => { if (confirm("이 주문을 취소할까요?")) run(async () => { await api.post(`/api/orders/${r.id}/cancel`); reload(); }, "주문을 취소했습니다."); }}>주문 취소</button></>}</span> }]}
        empty="결제 내역이 없습니다" />
      {guide && <BankGuide o={guide} onClose={() => setGuide(null)} />}
      {refund && <FormModal title="환불 요청" onClose={() => setRefund(null)} onSubmit={async (v) => { await api.post(`/api/orders/${refund.id}/refund-request`, v); reload(); }}
        fields={[{ name: "reason", label: "환불 사유", required: true, full: true }, { name: "amount", label: "금액(비우면 전액)", type: "number" }]} submitLabel="요청" />}
    </>
  );
}

function Mine() {
  const { data, loading, reload } = useAsync(() => api.get("/api/entitlements"), []);
  const [run] = useAction();
  if (loading) return <Loading />;
  return (
    <div className="stack">
      <DataTable rows={data.items} columns={[{ key: "title", label: "이용권" }, { key: "source", label: "받은 경로", render: (r) => ({ order: "구매", grant: "관리자 지급", subscription: "구독", contract: "기관 계약" }[r.source]) },
        { key: "starts_at", label: "시작", render: (r) => dt(r.starts_at, false) }, { key: "ends_at", label: "만료", render: (r) => (r.ends_at ? dt(r.ends_at, false) : "무기한") },
        { key: "active", label: "상태", render: (r) => (r.active ? <span className="badge good">✓ 사용 중</span> : <span className="badge">{r.revoked_at ? "회수/환불" : "만료"}</span>) }]} empty="이용권이 없습니다" />
      {data.subscriptions.length > 0 && <Card title="구독">{data.subscriptions.map((s) => (
        <div key={s.id} className="row between"><span>{dt(s.current_period_end, false)}까지 <Status value={s.status} />{s.cancel_at_period_end && " · 기간 끝나면 해지"}</span>
          {!s.cancel_at_period_end && s.status === "active" && <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/subscriptions/${s.id}/cancel`); reload(); }, "해지 예약했습니다.")}>해지 예약</button>}</div>))}
        <p className="small muted">자동 결제(정기 결제)는 결제사 빌링 계약이 필요해 아직 제공하지 않습니다. 기간이 끝나면 다시 구매해 주세요.</p></Card>}
    </div>
  );
}
