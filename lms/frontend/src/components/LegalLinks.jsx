import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";

// 운영자(사업자) 정보는 화면을 옮겨 다녀도 같으니 한 번만 받아 둔다
let legalOnce = null;
function useOperator() {
  const [d, setD] = useState(null);
  useEffect(() => {
    let alive = true;
    legalOnce = legalOnce || api.get("/api/legal").catch(() => { legalOnce = null; return null; });
    legalOnce.then((x) => { if (alive) setD(x); });
    return () => { alive = false; };
  }, []);
  return d;
}

// 화면 아래 '이용약관 · 개인정보 처리방침' 링크(처리방침은 눈에 띄게 굵게 — 법에서 요구하는 표시 방식)
export function LegalLinks({ className = "" }) {
  return (
    <p className={`legal-links small muted ${className}`}>
      <Link to="/terms">이용약관</Link>
      <span aria-hidden="true"> · </span>
      <Link to="/privacy"><b>개인정보 처리방침</b></Link>
    </p>
  );
}

// 사이트 푸터: 약관 링크 + 사업자 정보(전자상거래법 표시 항목: 상호·대표·사업자등록번호·주소·연락처·호스팅 제공자)
// 값이 없는 줄은 빠진다(서버 .env 또는 deploy/site.env).
export function SiteFooter({ className = "" }) {
  const d = useOperator();
  const o = d?.operator || {};
  const join = (...xs) => xs.filter(Boolean).join(" · ");
  const line1 = join(o.name && `상호 ${o.name}`, o.ceo && `대표 ${o.ceo}`, o.biz_no && `사업자등록번호 ${o.biz_no}`);
  const line3 = join(o.contact, d?.officer?.name && `개인정보 보호책임자 ${d.officer.name}`);
  const s = d?.tenant?.seller;
  const sellerLine = s && join(`판매자 ${s.name}`, s.ceo && `대표 ${s.ceo}`, s.biz_no && `사업자등록번호 ${s.biz_no}`,
    s.mail_order_no && `통신판매업 ${s.mail_order_no}`, s.phone, s.email, s.address);
  return (
    <footer className={`site-foot ${className}`}>
      <LegalLinks />
      {d && (
        <div className="site-foot-info">
          {sellerLine && <p className="site-foot-seller"><b>{sellerLine}</b><br />강의 판매·환불의 책임은 판매자에게 있으며, 아래 운영자는 플랫폼을 제공합니다.</p>}
          {line1 && <p>{line1}</p>}
          {o.address && <p>{o.address}</p>}
          {line3 && <p>{line3}</p>}
          {d.hosting && <p>호스팅 제공 {d.hosting}</p>}
          <p className="site-foot-copy">© {new Date().getFullYear()} {o.name || d.site}. All rights reserved.</p>
        </div>
      )}
    </footer>
  );
}

// 가입 동의 체크 옆의 '보기' 링크(새 창 — 쓰던 가입 양식이 사라지지 않게)
export function ViewLink({ to }) {
  return <a href={to} target="_blank" rel="noopener" className="small" style={{ marginLeft: 6 }}>보기</a>;
}

// 가입 화면의 '수집·이용 동의' 요약(법에서 알리라고 한 네 가지: 항목·목적·보유 기간·거부할 권리)
export function ConsentSummary() {
  return (
    <div className="small muted consent-summary">
      <div><b>수집 항목</b> 아이디·이름·비밀번호(필수), 이메일·휴대폰(선택), 학습 기록, 접속 기록</div>
      <div><b>목적</b> 회원 관리, 교육 제공·이수 관리, 알림 발송, 부정 이용 방지</div>
      <div><b>보유 기간</b> 탈퇴할 때까지(탈퇴 즉시 이름·연락처 삭제, 학습 기록은 정해진 기간 뒤 익명 통계로만 남김)</div>
      <div>동의하지 않을 수 있지만, 그러면 가입할 수 없습니다.</div>
    </div>
  );
}
