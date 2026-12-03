// 푸터: 운영사 정보(전자상거래법 표시 항목), 약관, 패밀리 사이트.
// 운영사 정보는 우리동네 직업계고(frontend/src/org.js)와 같은 값을 쓴다 — 바뀌면 둘 다 고친다.
import { useEffect, useRef, useState } from "react";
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
  // 2026-11-18 사용자 결정: 운영사(특성화고신문)가 개인정보 처리자, 우리동네소프트는 개발·운영 수탁사.
  // 보호책임자는 운영사 대표, 송지훈(우리동네소프트 대표)은 실무 담당자. (우리동네 직업계고·기록해는 아직 예전 표기)
  privacyOfficerName: "강승구(대표)",
  privacyOfficerEmail: "news@sinmoon.net",
  privacyOfficerPhone: "070-7867-7970",
  privacyStaffName: "송지훈(우리동네소프트 대표)",
  privacyStaffEmail: "songjihun96@naver.com",
  privacyStaffPhone: "010-5749-9632",
  contractor: "우리동네소프트",
};

const SITES = [
  { name: "우리동네 직업계고", desc: "직업계고 찾기", url: "https://udjschool.ggm.kr" },
  { name: "기록해", desc: "학교생활일지·수업일지·자기소개서", url: "https://diary.ggm.kr" },
  { name: "특성화고신문", desc: "직업계고 전문 언론", url: "https://www.sinmoon.net" },
];

function FamilySites() {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const down = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const key = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [open]);
  return (
    <div className="family" ref={box}>
      <button type="button" className="family-btn" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}>
        <span>패밀리 사이트</span>
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" style={{ transform: open ? "rotate(180deg)" : "none" }}>
          <path d="M2 4.5L6 8.5L10 4.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open ? (
        <div className="family-menu" role="menu">
          {SITES.map((s) => (
            <a key={s.url} href={s.url} target="_blank" rel="noopener noreferrer" role="menuitem" onClick={() => setOpen(false)}>
              <b>{s.name}</b><span>{s.desc}</span>
            </a>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="site-footer-in">
        <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <span className="row" style={{ gap: 10 }}><b className="footer-logo">준비해 <em>ㅈㅂ</em></b><span className="small muted">우리동네 직업계고 부가서비스</span></span>
          <nav className="footer-links" aria-label="약관">
            <Link to="/apply">학교 이용권 신청</Link>
            <Link to="/terms">이용약관</Link>
            <Link to="/privacy"><b>개인정보처리방침</b></Link>
          </nav>
        </div>
        <p className="footer-org">
          운영 {ORG.operator} · 대표 {ORG.representative} · 사업자등록번호 {ORG.businessNumber}
          {ORG.mailOrderNumber ? <> · 통신판매업 신고 {ORG.mailOrderNumber}</> : null}<br />
          {ORG.address}<br />
          문의 {ORG.contactPhone} · <a href={`mailto:${ORG.contactEmail}`}>{ORG.contactEmail}</a> · 호스팅 제공 {ORG.hostingProvider}
        </p>
        <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <FamilySites />
          <span className="small muted">© {new Date().getFullYear()} {ORG.operator}</span>
        </div>
      </div>
    </footer>
  );
}
