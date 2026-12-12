// 꾸민 공개 페이지(로그인 없이 보임): 머리(로고·메뉴·버튼) + 블록 + 바닥(문구·SNS·사업자 정보). 사이트 테마를 전체에 입힌다.
// ?preview=1 이고 관리자가 보고 있으면 게시 전(편집 중) 내용을 보여 준다.
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { SiteFooter } from "../components/LegalLinks";
import { Loading } from "../components/ui";
import { api, withTenant } from "../lib/api";
import { useAuth } from "../lib/auth";
import { SiteContent } from "../site/blocks";
import { themeClass, themeVars } from "../site/theme";

const SOCIAL = { instagram: "인스타그램", youtube: "유튜브", blog: "블로그", kakao: "카카오톡", facebook: "페이스북", threads: "스레드" };

function useScrolled(px = 40) {
  const [y, setY] = useState(false);
  useEffect(() => {
    const f = () => setY(window.scrollY > px);
    f();
    window.addEventListener("scroll", f, { passive: true });
    return () => window.removeEventListener("scroll", f);
  }, [px]);
  return y;
}

export function SitePublic({ slug: fixed }) {
  const params = useParams();
  const [sp] = useSearchParams();
  const slug = fixed || params.slug || "home";
  const { tenant, user, can } = useAuth();
  const previewing = sp.get("preview") === "1" && user && can("tenant.settings");
  const [page, setPage] = useState(null);
  const [err, setErr] = useState(null);
  const [open, setOpen] = useState(false);
  const scrolled = useScrolled();
  useEffect(() => {
    setPage(null);
    setErr(null);
    setOpen(false);
    const url = previewing ? `/api/admin/site/preview/${encodeURIComponent(slug)}` : `/api/site/pages/${encodeURIComponent(slug)}`;
    api.get(url).then(setPage).catch((e) => setErr(e));
  }, [slug, previewing]);
  useEffect(() => {
    const t = page?.data?.root?.props?.title || page?.title;
    document.title = (previewing ? "[미리보기] " : "") + (t ? `${t} · ${tenant?.name || ""}` : tenant?.name || "");
  }, [page, tenant, previewing]);
  const theme = page?.theme || tenant?.site?.theme;
  const lay = page?.layout || tenant?.site?.layout || {};
  const b = tenant?.branding || {};
  const menu = tenant?.site?.menu || [];
  const homeTo = user ? "/site/home" : "/";
  // 투명 머리: 첫 블록이 큰 제목 배너일 때만 그 위에 겹친다. 내리면 다시 채워진다.
  const overHero = lay.header_style === "transparent" && page?.data?.content?.[0]?.type === "Hero" && !scrolled && !open;
  const socials = Object.entries(lay.socials || {});
  return (
    <div className={`sb-site ${themeClass(theme)} ${lay.header_style === "transparent" ? "head-over" : ""}`} style={themeVars(theme)}>
      <a href="#main" className="skip-link">본문 바로가기</a>
      {previewing && <div className="sb-preview-bar" role="status">미리보기 — 아직 게시하지 않은 편집 중 내용입니다. 방문자에게는 보이지 않습니다.</div>}
      <header className={`sb-top ${overHero ? "over" : ""}`}><div className="sb-inner w-wide sb-top-row">
        <Link to={tenant?.site?.home ? homeTo : "/"} className="sb-brand">
          {b.logo_url ? <img src={withTenant(b.logo_url)} alt="" /> : <span className="dot" aria-hidden="true">{(tenant?.name || "?").slice(0, 1)}</span>}
          {b.site_title || tenant?.name}
        </Link>
        <button type="button" className="sb-burger" aria-label="메뉴" aria-expanded={open} onClick={() => setOpen((o) => !o)}>☰</button>
        <nav className={`sb-menu ${open ? "open" : ""}`} aria-label="사이트 메뉴">
          {menu.map((m) => <Link key={m.slug} to={m.slug === "home" ? homeTo : `/site/${m.slug}`} aria-current={m.slug === slug ? "page" : undefined}>{m.title}</Link>)}
          <Link to="/catalog">강의</Link>
        </nav>
        <div className="sb-top-actions">
          {user ? <Link className="sb-btn ghost sm" to="/">학습 화면</Link> : <Link className="sb-btn ghost sm" to="/login">로그인</Link>}
          {lay.cta_text ? <a className="sb-btn primary sm" href={lay.cta_link || "/signup"}>{lay.cta_text}</a>
            : !user && tenant?.signup_mode === "open" && <Link className="sb-btn primary sm" to="/signup">시작하기</Link>}
        </div>
      </div></header>
      <main id="main">
        {err ? <div className="sb-inner w-narrow" style={{ padding: "80px 16px" }}><h1>페이지를 찾을 수 없습니다</h1><p className="sb-muted">게시되지 않았거나 주소가 바뀐 페이지입니다.</p><Link className="sb-btn ghost" to="/">처음으로</Link></div>
          : !page ? <Loading /> : <SiteContent data={page.data} theme={theme} />}
      </main>
      <div className="sb-foot">
        {(lay.footer_text || socials.length > 0) && (
          <div className="sb-inner w-wide sb-foot-top">
            <div className="sb-foot-brand"><b>{b.site_title || tenant?.name}</b>{lay.footer_text && <p className="sb-muted">{lay.footer_text}</p>}</div>
            {socials.length > 0 && <nav className="sb-socials" aria-label="SNS">{socials.map(([k, u]) => <a key={k} href={u} target="_blank" rel="noopener noreferrer">{SOCIAL[k] || k}</a>)}</nav>}
          </div>
        )}
        <SiteFooter className="app-foot" />
      </div>
    </div>
  );
}
