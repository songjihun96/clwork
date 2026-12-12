// 판매 설정: 학습자에게 강의를 팔 때 돈을 받는 방법과 판매자 정보.
// 강사 기관은 이 돈이 운영자를 거치지 않는다 — 무통장입금은 강사 계좌로, 카드 결제는 강사 본인 토스 상점으로.
import { useEffect, useState } from "react";
import { Card, Loading, Page, useAction, useAsync } from "../../components/ui";
import { api } from "../../lib/api";

const SELLER_FIELDS = [
  ["name", "상호(개인이면 이름) *", "예: 김강사 코딩교실"], ["ceo", "대표자", ""], ["phone", "연락처 *(전화 또는 이메일 중 하나)", "010-…"],
  ["email", "이메일", ""], ["biz_no", "사업자등록번호", "개인이면 비워 둡니다"], ["mail_order_no", "통신판매업 신고번호", "신고했다면"],
  ["address", "주소", ""],
];

function Methods({ m, instructor }) {
  if (!m) return null;
  const list = [m.toss && "카드 결제(토스)", m.bank && "무통장입금"].filter(Boolean);
  return list.length
    ? <div className="alert good" role="status">✓ 학습자가 쓸 수 있는 결제: {list.join(" · ")}</div>
    : <div className="alert warn" role="status">아직 학습자가 돈을 낼 방법이 없습니다.{instructor ? " 아래에서 무통장입금이나 카드 결제를 켜 주세요. 무료 강의는 그대로 열 수 있습니다." : ""}</div>;
}

export function Sales() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/sales-settings"), []);
  const [seller, setSeller] = useState({});
  const [bank, setBank] = useState({});
  const [toss, setToss] = useState({});
  const [run, busy] = useAction();
  useEffect(() => {
    if (!data) return;
    setSeller(data.seller || {});
    setBank(data.bank);
    setToss({ enabled: data.toss.enabled, client_key: data.toss.client_key || "", secret_key: "" });
  }, [data]);
  if (loading || !data) return <Page title="판매 설정"><Loading /></Page>;

  const save = (part, body, msg) => run(async () => { await api.put("/api/admin/sales-settings", { [part]: body }); reload(); }, msg);
  const inp = (obj, set, k) => ({ className: "input", value: obj[k] ?? "", onChange: (e) => set({ ...obj, [k]: e.target.value }) });
  return (
    <Page title="판매 설정" desc={data.instructor
      ? "학습자가 강의를 살 때 돈을 받는 방법입니다. 돈은 운영자를 거치지 않고 강사 계좌로 바로 들어갑니다."
      : "학습자에게 직접 돈을 받을 때 씁니다. 비워 두면 지금처럼 운영자 결제 연결을 씁니다."}>
      <Methods m={data.methods} instructor={data.instructor} />

      <Card title="판매자 정보" className="mt">
        <p className="small muted">결제 화면과 사이트 아래에 판매자로 표시됩니다(전자상거래법 표시 항목).{data.instructor && " 유료 판매를 하려면 상호와 연락처가 꼭 필요합니다."}
          {" "}계속해서 강의를 판다면 사업자등록·통신판매업 신고가 필요할 수 있습니다.</p>
        {data.instructor && !data.seller_ready && <div className="alert warn" role="alert">판매자 정보를 넣기 전에는 유료 결제가 열리지 않습니다.</div>}
        <form className="form-grid" onSubmit={(e) => { e.preventDefault(); save("seller", seller, "판매자 정보를 저장했습니다."); }}>
          {SELLER_FIELDS.map(([k, label, ph]) => (
            <label key={k} className={`field ${k === "address" ? "full" : ""}`}><span>{label}</span><input {...inp(seller, setSeller, k)} placeholder={ph} /></label>
          ))}
          <div className="full"><button className="btn primary" disabled={busy}>저장</button></div>
        </form>
      </Card>

      <div className="grid c2 mt">
        <Card title="무통장입금">
          <p className="small muted">학습자가 주문하면 이 계좌와 입금 기한을 안내합니다. 통장에서 입금을 확인한 뒤 '결제·이용권 → 주문'에서 <b>입금 확인</b>을 누르면 수강이 열립니다. 기한이 지나면 주문은 자동으로 취소됩니다.</p>
          <form onSubmit={(e) => { e.preventDefault(); save("bank", { ...bank, deposit_days: Number(bank.deposit_days) || 3 }, "무통장입금 설정을 저장했습니다."); }}>
            <label className="check"><input type="checkbox" checked={!!bank.enabled} onChange={(e) => setBank({ ...bank, enabled: e.target.checked })} /> 무통장입금 받기</label>
            <div className="form-grid" style={{ marginTop: 8 }}>
              <label className="field"><span>은행</span><input {...inp(bank, setBank, "bank_name")} placeholder="예: 국민은행" /></label>
              <label className="field"><span>예금주</span><input {...inp(bank, setBank, "holder")} /></label>
              <label className="field"><span>계좌번호</span><input {...inp(bank, setBank, "account")} inputMode="numeric" placeholder="숫자와 - 만" /></label>
              <label className="field"><span>입금 기한(일)</span><input {...inp(bank, setBank, "deposit_days")} type="number" min={1} max={14} /></label>
            </div>
            <button className="btn primary" disabled={busy}>저장</button>
          </form>
        </Card>

        <Card title="카드 결제(토스페이먼츠)">
          {data.operator_toss && !data.toss.enabled && <p className="small">지금은 운영자 결제 연결로 카드 결제를 받고 있습니다. 내 상점 키를 넣으면 그 키로 받습니다.</p>}
          <p className="small muted">토스페이먼츠와 직접 계약한 내 상점 키를 넣으면, 카드 결제 대금이 내 정산 계좌로 들어갑니다.
            개발자센터 → API 키 → <b>API 개별 연동 키</b>의 클라이언트 키·시크릿 키를 넣어 주세요.</p>
          {data.toss.secret_unreadable && <div className="alert bad" role="alert">저장된 시크릿 키를 읽을 수 없습니다(서버 키가 바뀜). 시크릿 키를 다시 넣어 주세요.</div>}
          <form onSubmit={(e) => { e.preventDefault(); save("toss", { enabled: !!toss.enabled, client_key: toss.client_key || null, secret_key: toss.secret_key || null }, "카드 결제 설정을 저장했습니다."); }}>
            <label className="check"><input type="checkbox" checked={!!toss.enabled} onChange={(e) => setToss({ ...toss, enabled: e.target.checked })} /> 내 상점 키로 카드 결제 받기</label>
            <label className="field" style={{ marginTop: 8 }}><span>클라이언트 키</span><input {...inp(toss, setToss, "client_key")} className="input mono" placeholder="test_ck_… 또는 live_ck_…" autoComplete="off" /></label>
            <label className="field"><span>시크릿 키</span><input {...inp(toss, setToss, "secret_key")} className="input mono" type="password" autoComplete="new-password"
              placeholder={data.toss.secret_saved ? `저장됨 (${data.toss.secret_masked || "읽을 수 없음"}) — 바꿀 때만 입력` : "test_sk_… 또는 live_sk_…"} />
              <span className="hint">서버에 암호화해 저장하고, 화면에는 다시 보여 주지 않습니다.</span></label>
            {data.toss.secret_saved && <p className="small">{data.toss.test_mode ? <span className="badge warn">테스트 키 — 실제 돈이 오가지 않습니다</span> : <span className="badge good">운영 키</span>}</p>}
            <p className="small muted">토스 상점 관리자 → 웹훅에 이 주소를 등록하면 결제 취소 같은 변경이 자동으로 반영됩니다:<br /><span className="mono">{data.webhook_url}</span></p>
            <div className="row">
              <button className="btn primary" disabled={busy}>저장</button>
              {(data.toss.secret_saved || data.toss.client_key) && <button type="button" className="btn" disabled={busy}
                onClick={() => { if (confirm("저장된 토스 키를 지울까요? 카드 결제가 꺼집니다.")) save("toss", { clear: true }, "토스 키를 지웠습니다."); }}>키 지우기</button>}
            </div>
          </form>
        </Card>
      </div>
    </Page>
  );
}
