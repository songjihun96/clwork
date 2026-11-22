// 강사 홈(강사 기관의 관리 첫 화면): 오늘 볼 것 — 이용 상태, 시작 체크리스트, 판매·학습자 숫자, 바로 하기, 최근 일.
// 숫자는 서버(/api/admin/instructor-home)가 실제 기록에서 계산하고, 권한 없는 칸은 오지 않는다.
import { Link } from "react-router-dom";
import { ErrorBox, Loading, Page, useAsync } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dt, num, rel, won } from "../../lib/format";

const STATE = {
  trial: ["무료 체험 중", "info"], active: ["이용 중", "good"], grace: ["기간 끝남 · 유예 중", "warn"],
  locked: ["관리 기능 잠김", "bad"], unpaid: ["결제 필요", "bad"],
};
const ORDER_STATE = { paid: ["결제", "good"], awaiting_deposit: ["입금 대기", "warn"], partial_refunded: ["부분 환불", ""], refunded: ["환불", ""] };

function BillingChip({ b }) {
  if (!b) return null;
  const [label, tone] = STATE[b.state] || [b.state, ""];
  const left = b.state === "trial" || b.state === "active" ? (b.days_left != null ? ` · ${b.days_left}일 남음` : "") : "";
  return <Link to="/admin/plan" className={`ih-chip ${tone}`}>{label}{left}</Link>;
}

function Checklist({ items }) {
  const done = items.filter((x) => x.done).length;
  if (!items.length || done === items.length) return null;
  const next = items.find((x) => !x.done);
  return (
    <section className="card ih-check" aria-label="시작 체크리스트">
      <div className="ih-check-head">
        <div><b>처음 판매까지 {items.length - done}단계 남았어요</b><span className="muted small"> {done}/{items.length} 완료</span></div>
        <div className="ih-bar" aria-hidden="true"><i style={{ width: `${(done / items.length) * 100}%` }} /></div>
      </div>
      <ol className="ih-steps">
        {items.map((x, i) => (
          <li key={x.key} className={x.done ? "done" : x === next ? "next" : ""}>
            <span className="ih-num" aria-hidden="true">{x.done ? "✓" : i + 1}</span>
            <span className="ih-step-t">{x.title}{x.note && <span className="small muted"> · {x.note}</span>}</span>
            {!x.done && <Link className={`btn sm ${x === next ? "primary" : ""}`} to={x.to}>{x === next ? "지금 하기" : "하러 가기"}</Link>}
          </li>))}
      </ol>
    </section>
  );
}

function Kpi({ label, value, sub, to, tone }) {
  const body = <><span className="ih-kpi-l">{label}</span><span className="ih-kpi-v">{value}</span>{sub && <span className="ih-kpi-s">{sub}</span>}</>;
  return to ? <Link to={to} className={`card ih-kpi ${tone || ""}`}>{body}</Link> : <div className={`card ih-kpi ${tone || ""}`}>{body}</div>;
}

const ACTIONS = [
  ["📚", "강의 만들기", "/admin/courses", ["course.manage", "content.manage"]],
  ["🎟️", "이용권 상품", "/admin/billing?tab=products", ["billing.manage"]],
  ["🎨", "사이트 꾸미기", "/admin/site", ["tenant.settings"]],
  ["✉️", "학습자 초대", "/admin/invitations", ["user.manage"]],
  ["📣", "공지 쓰기", "/admin/boards", ["board.moderate"]],
  ["🏦", "판매 설정", "/admin/sales", ["billing.manage"]],
  ["🧑‍🏫", "내 강사 프로필", "/admin/profile", ["course.manage", "content.manage", "tenant.settings"]],
];

export function InstructorHome() {
  const { user, can } = useAuth();
  const { data: d, loading, error, reload } = useAsync(() => api.get("/api/admin/instructor-home"), []);
  if (loading) return <Page><Loading /></Page>;
  if (error) return <Page><ErrorBox error={error} onRetry={reload} /></Page>;
  const s = d.stats;
  const r = d.recent;
  const acts = ACTIONS.filter(([, , , perms]) => can(...perms));
  return (
    <Page>
      <div className="ih-hero">
        <div>
          <p className="ih-hello">안녕하세요, {user.name}님</p>
          <h1>{d.tenant.name}</h1>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}><BillingChip b={d.billing} /></div>
        </div>
        <div className="ih-hero-act">
          {d.site.home_published ? <a className="btn" href="/site/home" target="_blank" rel="noreferrer">내 사이트 보기 ↗</a>
            : d.site.enabled && <Link className="btn" to="/admin/site">첫 화면 만들기</Link>}
          <Link className="btn ghost" to="/?learner=1">학습자 화면으로 보기</Link>
        </div>
      </div>

      <Checklist items={d.checklist} />

      <div className="ih-kpis">
        {"learners" in s && <Kpi label="학습자" value={`${num(s.learners)}명`} sub={s.new_learners_7d ? `최근 7일 +${s.new_learners_7d}` : "최근 7일 새 가입 없음"} to="/admin/users" />}
        {"courses" in s && <Kpi label="강의" value={`${num(s.courses_published)} / ${num(s.courses)}`} sub="공개 / 전체" to="/admin/courses" />}
        {"sales_month" in s && <Kpi label="이번 달 판매" value={won(s.sales_month)} sub={`${num(s.orders_month)}건 · 환불 뺀 금액`} to="/admin/billing" />}
        {"awaiting_deposit" in s && <Kpi label="입금 확인할 주문" value={`${num(s.awaiting_deposit)}건`} sub={s.awaiting_deposit ? "통장 확인 뒤 '입금 확인'" : "없음"} to="/admin/billing" tone={s.awaiting_deposit ? "warn" : ""} />}
        {"open_inquiries" in s && <Kpi label="답할 문의" value={`${num(s.open_inquiries)}건`} sub={s.open_inquiries ? "1:1 문의" : "모두 답했어요"} to="/admin/inquiries" tone={s.open_inquiries ? "warn" : ""} />}
      </div>

      {acts.length > 0 && (
        <section className="ih-actions" aria-label="바로 하기">
          {acts.map(([icon, label, to]) => <Link key={to} to={to} className="card ih-act"><span aria-hidden="true">{icon}</span>{label}</Link>)}
        </section>)}

      <div className="grid c3 ih-recent">
        {r.orders && <section className="card"><div className="card-head"><h3>최근 주문</h3><Link to="/admin/billing">전체</Link></div>
          {r.orders.length ? <ul className="ih-list">{r.orders.map((o) => {
            const [l, tone] = ORDER_STATE[o.status] || [o.status, ""];
            return <li key={o.id}><span className={`badge ${tone}`}>{l}</span><span className="ih-li-t">{o.product_name}</span><b>{won(o.amount)}</b><time>{rel(o.at)}</time></li>;
          })}</ul> : <p className="muted small">아직 주문이 없어요. 이용권 상품을 만들고 사이트에 알려 보세요.</p>}</section>}
        {r.learners && <section className="card"><div className="card-head"><h3>새 학습자</h3><Link to="/admin/users">전체</Link></div>
          {r.learners.length ? <ul className="ih-list">{r.learners.map((u) => <li key={u.id}><span className="ih-avatar" aria-hidden="true">{u.name.slice(0, 1)}</span><span className="ih-li-t">{u.name}</span><time>{dt(u.at, false)}</time></li>)}</ul>
            : <p className="muted small">아직 학습자가 없어요. 초대 링크나 사이트 주소를 알려 주세요.</p>}</section>}
        {r.inquiries && <section className="card"><div className="card-head"><h3>답할 문의</h3><Link to="/admin/inquiries">전체</Link></div>
          {r.inquiries.length ? <ul className="ih-list">{r.inquiries.map((q) => <li key={q.id}><span className="ih-li-t"><Link to="/admin/inquiries">{q.title}</Link></span><time>{rel(q.at)}</time></li>)}</ul>
            : <p className="muted small">답할 문의가 없어요.</p>}</section>}
      </div>
      {can("analytics.read") && <p className="small" style={{ marginTop: 14 }}><Link to="/admin/analytics">학습 통계 자세히 보기 →</Link></p>}
    </Page>
  );
}
