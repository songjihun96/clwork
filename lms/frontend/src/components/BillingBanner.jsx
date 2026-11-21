// 연회비로 쓰는 기관(강사 셀프 가입)의 관리 화면 위쪽 안내 띠와 상태 이름.
import { Link } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { dt } from "../lib/format";

export const BILLING_STATE = {
  managed: ["운영자 계약", ""], trial: ["무료 체험 중", "info"], active: ["이용 중", "good"],
  grace: ["기간 끝남 · 유예 중", "warn"], locked: ["잠김", "bad"], unpaid: ["결제 필요", "bad"],
};

// 관리 화면 위쪽 안내 띠: 체험·만료 임박·유예·잠김일 때만
export function BillingBanner() {
  const { tenant, can } = useAuth();
  const b = tenant?.billing;
  if (!b || !can("tenant.settings", "billing.manage")) return null;
  const go = <Link className="btn sm" to="/admin/plan">이용권·연회비</Link>;
  if (b.state === "trial") {
    return <div className="alert info row between" role="status"><span>무료 체험 {b.days_left}일 남았습니다({dt(b.ends_at, false)}까지). 연회비를 결제하면 만든 강의와 회원을 그대로 이어 씁니다.</span>{go}</div>;
  }
  if (b.state === "active" && b.days_left <= 30) {
    return <div className="alert warn row between" role="status"><span>이용 기간이 {b.days_left}일 남았습니다({dt(b.ends_at, false)}까지).</span>{go}</div>;
  }
  if (b.state === "grace") {
    return <div className="alert warn row between" role="alert"><span>이용 기간이 끝났습니다. {dt(b.grace_until, false)}까지 결제하지 않으면 관리 기능과 새 판매가 잠깁니다.</span>{go}</div>;
  }
  if (b.state === "locked" || b.state === "unpaid") {
    return <div className="alert bad row between" role="alert"><span>{b.state === "unpaid" ? "연회비를 결제해야 강의를 만들고 팔 수 있습니다." : "이용 기간이 끝나 관리 기능과 새 판매가 잠겼습니다. 학습자는 이미 받은 강의를 계속 볼 수 있습니다."}</span>{go}</div>;
  }
  return null;
}
