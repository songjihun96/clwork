// 푸터: 운영사 정보(전자상거래법 표시 항목). 준비해(frontend-readyhae/src/Footer.jsx)와 같은 값 — 바뀌면 같이 고친다.
import { Link } from "react-router-dom";

export const ORG = {
  operator: "특성화고신문",
  representative: "강승구",
  businessNumber: "214-13-75982",
  address: "경기도 양주시 고암동 128-2 대영빌딩 4층 4-1호",
  contactPhone: "070-7867-7970",
  contactEmail: "news@sinmoon.net",
  hostingProvider: "네이버클라우드 주식회사",
  mailOrderNumber: "제2026-경기양주-3388호",
  privacyOfficerName: "강승구(대표)",
  privacyOfficerEmail: "news@sinmoon.net",
  privacyOfficerPhone: "070-7867-7970",
  privacyStaffName: "송지훈(우리동네소프트 대표)",
  privacyStaffEmail: "songjihun96@naver.com",
  privacyStaffPhone: "010-5749-9632",
  contractor: "우리동네소프트",
};

export default function Footer() {
  return (
    <footer style={{ borderTop: "1px solid #E6E9F1", background: "#fff" }}>
      <div style={{ maxWidth: 1200, margin: "0 auto", padding: "24px", display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <span style={{ display: "flex", gap: 10, alignItems: "baseline" }}><b style={{ fontSize: 17, fontWeight: 900, color: "#2453D4" }}>출근해</b><span className="small">우리동네 직업계고 부가서비스</span></span>
          <nav style={{ display: "flex", gap: 14, fontSize: 13 }} aria-label="약관">
            <Link to="/terms" style={{ color: "#5B6478" }}>이용약관</Link>
            <Link to="/privacy" style={{ color: "#1A2238", fontWeight: 700 }}>개인정보처리방침</Link>
          </nav>
        </div>
        <p className="small" style={{ lineHeight: 1.7 }}>
          운영 {ORG.operator} · 대표 {ORG.representative} · 사업자등록번호 {ORG.businessNumber} · 통신판매업 신고 {ORG.mailOrderNumber}<br />
          {ORG.address}<br />
          문의 {ORG.contactPhone} · <a href={`mailto:${ORG.contactEmail}`}>{ORG.contactEmail}</a> · 호스팅 제공 {ORG.hostingProvider}
        </p>
        <span className="small">© {new Date().getFullYear()} {ORG.operator}</span>
      </div>
    </footer>
  );
}
