// 사이트 꾸미기 블록. 편집기(Puck)와 공개 페이지가 같은 컴포넌트를 쓴다.
// 이 파일은 편집기 라이브러리를 불러오지 않는다(방문자 화면을 가볍게). 편집기 설정은 editorConfig.jsx.
// 글은 모두 React 가 이스케이프해서 그리고, 주소는 서버가 저장할 때 http(s)·사이트 안 경로만 받는다.
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api, withTenant } from "../lib/api";
import { won } from "../lib/format";
import { themeClass, themeVars } from "./theme";

// 공개 화면에서만 켜는 것(등장 효과·숫자 올라가기). 편집기에서는 꺼서 블록이 늘 보이게 한다.
export const LiveCtx = createContext(false);
// 편집기에서만: 화면의 글을 두 번 눌러 바로 고친다. EditCtx = (블록 id, 값 경로, 새 값) => void, IdCtx = 지금 블록 id
export const EditCtx = createContext(null);
export const IdCtx = createContext(null);

// 고칠 수 있는 글. 평소에는 서식을 입힌 모습(children), 두 번 누르면 원래 글(v)을 그 자리에서 고친다.
// multiline 이면 Enter 로 줄을 바꾸고, 아니면 Enter 가 끝내기. Esc 는 취소.
export function E({ p, v, as: Tag = "span", className = "", multiline = false, children }) {
  const edit = useContext(EditCtx);
  const id = useContext(IdCtx);
  const [on, setOn] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!on || !el) return;
    el.focus();
    const sel = el.ownerDocument.getSelection();
    const r = el.ownerDocument.createRange();
    r.selectNodeContents(el);
    r.collapse(false);
    sel.removeAllRanges();
    sel.addRange(r);
  }, [on]);
  if (!edit || !id || !p) return children !== undefined ? <>{children}</> : <>{v}</>;
  const stop = (e) => e.stopPropagation();
  if (on) {
    return (
      <Tag ref={ref} className={`${className} sb-editing`} contentEditable="plaintext-only" suppressContentEditableWarning spellCheck={false}
        onPointerDown={stop} onMouseDown={stop} onClick={(e) => { e.preventDefault(); e.stopPropagation(); }}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Escape") { e.currentTarget.innerText = v || ""; e.currentTarget.blur(); }
          else if (e.key === "Enter" && !multiline) { e.preventDefault(); e.currentTarget.blur(); }
        }}
        onBlur={(e) => {
          let nv = e.currentTarget.innerText.replace(/\u00a0/g, " ");
          if (!multiline) nv = nv.replace(/\s*\n\s*/g, " ").trim();
          setOn(false);
          if (nv !== (v || "")) edit(id, p, nv);
        }}>{v || ""}</Tag>
    );
  }
  return (
    <Tag className={`${className} sb-editable`} title="두 번 누르면 바로 고칩니다"
      onDoubleClick={(e) => { e.preventDefault(); e.stopPropagation(); setOn(true); }}>{children !== undefined ? children : v}</Tag>
  );
}

const clean = (t) => (t || "").trim();
const safeHref = (u) => (/^(https?:\/\/|\/(?!\/)|#|mailto:|tel:)/.test(u || "") ? u : null);
const img = (src) => (src && src.startsWith("/api/") ? withTenant(src) : src);

function Go({ href, className, children }) {
  const h = safeHref(href);
  if (!h) return <span className={className}>{children}</span>;
  const ext = /^https?:\/\//.test(h);
  return <a className={className} href={h} {...(ext ? { target: "_blank", rel: "noopener noreferrer" } : {})}>{children}</a>;
}

// ── 글 서식(간단한 표시만): ## 소제목, - 목록, 1. 번호, > 인용, **굵게**, ==강조==, [글자](주소)
function inline(text, k = 0) {
  const out = [];
  const re = /\*\*(.+?)\*\*|==(.+?)==|\[([^\]]+)\]\(([^)\s]+)\)/g;
  let last = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1]) out.push(<strong key={`${k}-${m.index}`}>{m[1]}</strong>);
    else if (m[2]) out.push(<mark key={`${k}-${m.index}`} className="sb-mark">{m[2]}</mark>);
    else out.push(<Go key={`${k}-${m.index}`} href={m[4]} className="sb-link">{m[3]}</Go>);
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Rich({ text, className = "" }) {
  const lines = clean(text).split("\n");
  const blocks = [];
  let list = null;
  let para = [];
  const flushPara = () => { if (para.length) { blocks.push({ t: "p", lines: para }); para = []; } };
  const flushList = () => { if (list) { blocks.push(list); list = null; } };
  for (const raw of lines) {
    const l = raw.trimEnd();
    let m;
    if (!l.trim()) { flushPara(); flushList(); continue; }
    if ((m = l.match(/^(#{2,3})\s+(.*)/))) { flushPara(); flushList(); blocks.push({ t: m[1].length === 2 ? "h3" : "h4", text: m[2] }); continue; }
    if ((m = l.match(/^[-*]\s+(.*)/))) { flushPara(); if (!list || list.t !== "ul") { flushList(); list = { t: "ul", items: [] }; } list.items.push(m[1]); continue; }
    if ((m = l.match(/^\d+[.)]\s+(.*)/))) { flushPara(); if (!list || list.t !== "ol") { flushList(); list = { t: "ol", items: [] }; } list.items.push(m[1]); continue; }
    if ((m = l.match(/^>\s?(.*)/))) { flushPara(); flushList(); blocks.push({ t: "quote", text: m[1] }); continue; }
    flushList();
    para.push(l);
  }
  flushPara();
  flushList();
  return (
    <div className={`sb-rich ${className}`}>
      {blocks.map((b, i) => {
        if (b.t === "p") return <p key={i}>{b.lines.map((x, j) => <span key={j}>{j > 0 && <br />}{inline(x, `${i}-${j}`)}</span>)}</p>;
        if (b.t === "h3") return <h3 key={i}>{inline(b.text, i)}</h3>;
        if (b.t === "h4") return <h4 key={i}>{inline(b.text, i)}</h4>;
        if (b.t === "quote") return <blockquote key={i}>{inline(b.text, i)}</blockquote>;
        const L = b.t;
        return <L key={i}>{b.items.map((x, j) => <li key={j}>{inline(x, `${i}-${j}`)}</li>)}</L>;
      })}
    </div>
  );
}

// ── 모든 블록 공통: 배경·여백·너비·정렬·등장 효과·앵커 ───────────────
const DARK_BG = new Set(["primary", "dark", "gradient", "image", "accent"]);
export const STYLE_DEFAULT = { bg: "none", pad: "m", width: "normal", align: "left", anim: "up", overlay: "m", anchor: "", text: "auto", hide: "none" };
const HEX = /^#[0-9a-f]{6}$/i;
// 밝은 색이면 false(검은 글자), 어두운 색이면 true(흰 글자)
function isDarkColor(hex) {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  return (0.299 * r + 0.587 * g + 0.114 * b) < 150;
}

function useReveal(enabled) {
  const ref = useRef(null);
  const [seen, setSeen] = useState(!enabled);
  useEffect(() => {
    if (!enabled || !ref.current) return undefined;
    if (typeof IntersectionObserver === "undefined" || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setSeen(true); return undefined; }
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { setSeen(true); io.disconnect(); } }, { threshold: 0.12 });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [enabled]);
  return [ref, seen];
}

export function Sec({ style, className = "", children, defaults }) {
  const live = useContext(LiveCtx);
  const s = { ...STYLE_DEFAULT, ...(defaults || {}), ...(style || {}) };
  const anim = live && s.anim !== "none" ? s.anim : null;
  const [ref, seen] = useReveal(!!anim);
  const custom = s.bg === "custom" && HEX.test(s.bgColor || "") ? s.bgColor : null;
  const css = {};
  if (s.bg === "image" && s.bgImage) css.backgroundImage = `url("${img(s.bgImage).replace(/"/g, "")}")`;
  if (custom) css.backgroundColor = custom;
  const dark = s.text === "light" || (s.text !== "dark" && (DARK_BG.has(s.bg) || (custom && isDarkColor(custom))));
  const anchor = (s.anchor || "").replace(/[^a-z0-9-]/gi, "").toLowerCase() || undefined;
  // 편집기에서는 숨긴 블록을 흐리게만(어디 있는지 보이게), 공개 화면에서는 정말 숨긴다
  const hide = s.hide && s.hide !== "none" ? (live ? `hide-${s.hide}` : `dim-${s.hide}`) : "";
  return (
    <section ref={ref} id={anchor} style={css}
      className={`sb-sec bg-${s.bg} pad-${s.pad} align-${s.align} ov-${s.overlay} ${dark ? "on-dark" : ""} ${s.text === "dark" ? "on-light" : ""} ${hide} ${anim ? `anim anim-${anim} ${seen ? "in" : ""}` : ""} ${className}`}>
      <div className={`sb-inner w-${s.width}`}>{children}</div>
    </section>
  );
}

function Head({ eyebrow, title, sub }) {
  if (!eyebrow && !title && !sub) return null;
  return (
    <div className="sb-head">
      {eyebrow && <div className="sb-eyebrow"><E p="eyebrow" v={eyebrow} /></div>}
      {title && <h2><E p="title" v={title}>{inline(title, "t")}</E></h2>}
      {sub && <p className="sb-sub">{sub}</p>}
    </div>
  );
}

function Buttons({ a, al, b, bl, size = "lg", ap, bp }) {
  if (!a && !b) return null;
  return (
    <div className="sb-btns">
      {a && <Go className={`sb-btn primary ${size}`} href={al || "#"}><E p={ap} v={a} /></Go>}
      {b && <Go className={`sb-btn ghost ${size}`} href={bl || "#"}><E p={bp} v={b} /></Go>}
    </div>
  );
}

// 편집기에서는 slot 이 컴포넌트로, 공개 화면에서는 블록 목록으로 온다
function Slot({ value, className }) {
  if (typeof value === "function") { const V = value; return <V className={className} />; }
  return <div className={className}><Blocks items={value || []} /></div>;
}

// ── 블록 ───────────────────────────────────────────────────
export function Hero({ variant = "center", eyebrow, title, subtitle, buttonText, buttonLink, button2Text, button2Link, image, height = "tall", style }) {
  const cover = variant === "cover" && image;
  const st = { ...(style || {}) };
  if (cover) { st.bg = "image"; st.bgImage = image; }
  const defaults = { bg: variant === "minimal" ? "none" : "gradient", pad: "xl", align: variant === "split" ? "left" : "center", width: "wide" };
  return (
    <Sec style={st} defaults={defaults} className={`sb-hero v-${variant} h-${height}`}>
      <div className={`sb-hero-grid ${variant === "split" && image ? "two" : ""}`}>
        <div className="sb-hero-text">
          {eyebrow && <div className="sb-eyebrow"><E p="eyebrow" v={eyebrow} /></div>}
          {title && <h1><E p="title" v={title}>{inline(title, "h")}</E></h1>}
          {subtitle && <p className="sb-lead"><E p="subtitle" v={subtitle} multiline>{clean(subtitle)}</E></p>}
          <Buttons a={buttonText} al={buttonLink} b={button2Text} bl={button2Link} ap="buttonText" bp="button2Text" />
        </div>
        {image && !cover && <img className={`sb-hero-img ${variant === "center" ? "below" : ""}`} src={img(image)} alt="" />}
      </div>
    </Sec>
  );
}

export function Text({ eyebrow, title, body, size = "normal", style, align }) {
  return (
    <Sec style={{ ...(align ? { align } : {}), ...(style || {}) }} defaults={{ width: "narrow" }}>
      <Head eyebrow={eyebrow} title={title} />
      {body && <E p="body" v={body} as="div" multiline><Rich text={body} className={size === "large" ? "large" : ""} /></E>}
    </Sec>
  );
}

export function Image({ src, alt, caption, frame = "rounded", link, style, width }) {
  const pic = src ? <img src={img(src)} alt={alt || ""} loading="lazy" /> : <div className="sb-empty">이미지를 넣어 주세요</div>;
  return (
    <Sec style={{ ...(width ? { width: width === "full" ? "full" : width === "narrow" ? "narrow" : "wide" } : {}), ...(style || {}) }} defaults={{ width: "wide", align: "center" }}>
      <figure className={`sb-figure f-${frame}`}>
        {frame === "browser" && <div className="sb-browser-bar" aria-hidden="true"><i /><i /><i /></div>}
        {link && src ? <Go href={link}>{pic}</Go> : pic}
        {caption && <figcaption><E p="caption" v={caption} /></figcaption>}
      </figure>
    </Sec>
  );
}

export function embedUrl(url) {
  if (!url) return null;
  try {
    const u = new URL(url);
    const h = u.hostname.replace(/^www\.|^m\./, "");
    if (h === "youtu.be") return `https://www.youtube.com/embed/${u.pathname.slice(1)}`;
    if (h === "youtube.com") {
      if (u.pathname.startsWith("/embed/")) return url;
      const v = u.searchParams.get("v");
      return v ? `https://www.youtube.com/embed/${encodeURIComponent(v)}` : null;
    }
    if (h === "vimeo.com") return `https://player.vimeo.com/video/${u.pathname.split("/").filter(Boolean)[0]}`;
    if (h === "player.vimeo.com") return url;
  } catch { /* */ }
  return null;
}

export function Video({ url, caption, title, style }) {
  const src = embedUrl(url);
  return (
    <Sec style={style} defaults={{ width: "normal", align: "center" }}>
      <Head title={title} />
      {src ? <div className="sb-video"><iframe src={src} title={caption || title || "영상"} allow="encrypted-media; picture-in-picture; fullscreen" allowFullScreen loading="lazy" /></div>
        : <div className="sb-empty">유튜브·비메오 주소를 넣어 주세요</div>}
      {caption && <p className="sb-caption"><E p="caption" v={caption} /></p>}
    </Sec>
  );
}

export function Button({ text, link, text2, button2Link, style, align }) {
  return (
    <Sec style={{ pad: "s", align: align || "center", ...(style || {}) }}>
      <Buttons a={text || "버튼"} al={link} b={text2} bl={button2Link} ap="text" bp="text2" />
    </Sec>
  );
}

const LAYOUTS = { "1-1": "1fr 1fr", "2-1": "2fr 1fr", "1-2": "1fr 2fr", "1-1-1": "1fr 1fr 1fr", "1-1-1-1": "1fr 1fr 1fr 1fr", "3-2": "3fr 2fr" };
export function Columns({ layout = "1-1", gap = "m", valign = "top", col1, col2, col3, col4, style }) {
  const n = layout.split("-").length;
  const cols = [col1, col2, col3, col4].slice(0, n);
  return (
    <Sec style={style} defaults={{ width: "wide", anim: "none" }}>
      <div className={`sb-cols gap-${gap} va-${valign}`} style={{ "--cols": LAYOUTS[layout] || "1fr 1fr" }}>
        {cols.map((c, i) => <Slot key={i} value={c} className="sb-col" />)}
      </div>
    </Sec>
  );
}

export function Box({ look = "card", content, style }) {
  return (
    <Sec style={style} defaults={{ pad: "s", anim: "none" }}>
      <Slot value={content} className={`sb-box look-${look}`} />
    </Sec>
  );
}

export function CourseList({ eyebrow, title, courseIds, limit = 6, look = "cards", style }) {
  const [items, setItems] = useState(null);
  useEffect(() => {
    let alive = true;
    api.get(`/api/site/courses?ids=${encodeURIComponent(courseIds || "")}&limit=${Number(limit) || 6}`)
      .then((r) => alive && setItems(r.items)).catch(() => alive && setItems([]));
    return () => { alive = false; };
  }, [courseIds, limit]);
  return (
    <Sec style={style} defaults={{ width: "wide" }}>
      <Head eyebrow={eyebrow} title={title} />
      {items === null ? <div className="sb-empty">불러오는 중</div> : items.length === 0
        ? <div className="sb-empty">공개된 강의가 아직 없습니다</div>
        : <div className={look === "list" ? "sb-list" : "sb-cards"}>{items.map((c) => (
          <a key={c.id} className={`sb-card course ${look}`} href={`/courses/${c.id}`}>
            {c.thumbnail_url ? <img src={withTenant(c.thumbnail_url)} alt="" loading="lazy" /> : <div className="sb-thumb" aria-hidden="true">{c.title.slice(0, 1)}</div>}
            <div className="sb-card-body"><b>{c.title}</b>{c.summary && <span className="sb-muted">{c.summary}</span>}
              <span className="sb-price">{c.price ? won(c.price) : "무료"}</span></div>
          </a>))}</div>}
    </Sec>
  );
}

export function PriceTable({ eyebrow, title, items = [], style }) {
  return (
    <Sec style={style} defaults={{ width: "wide", align: "center" }}>
      <Head eyebrow={eyebrow} title={title} />
      <div className="sb-cards price-row">{items.map((p, i) => (
        <div key={i} className={`sb-card price ${p.highlight === "yes" ? "hl" : ""}`}>
          {p.highlight === "yes" && <span className="sb-ribbon">추천</span>}
          <b className="sb-price-name"><E p={`items.${i}.name`} v={p.name} /></b>
          <div className="sb-price big"><E p={`items.${i}.price`} v={p.price} /><span className="sb-muted"> <E p={`items.${i}.period`} v={p.period} /></span></div>
          <E p={`items.${i}.features`} v={p.features} as="div" multiline><ul className="sb-checks">{clean(p.features).split("\n").filter(Boolean).map((f, j) => <li key={j}>{f}</li>)}</ul></E>
          {p.buttonText && <Go className={`sb-btn ${p.highlight === "yes" ? "primary" : "ghost"}`} href={p.buttonLink || "#"}><E p={`items.${i}.buttonText`} v={p.buttonText} /></Go>}
        </div>))}</div>
    </Sec>
  );
}

export function Features({ eyebrow, title, items = [], cols = "3", look = "cards", style }) {
  return (
    <Sec style={style} defaults={{ width: "wide" }}>
      <Head eyebrow={eyebrow} title={title} />
      <div className={`sb-grid c${cols} look-${look}`}>{items.map((f, i) => (
        <div key={i} className="sb-feature">
          {f.icon && <div className="sb-icon" aria-hidden="true">{f.icon}</div>}
          <b><E p={`items.${i}.title`} v={f.title} /></b>
          {f.body && <p className="sb-muted"><E p={`items.${i}.body`} v={f.body} multiline>{clean(f.body)}</E></p>}
        </div>))}</div>
    </Sec>
  );
}

function CountUp({ value }) {
  const live = useContext(LiveCtx);
  const m = String(value || "").match(/^([^\d]*)([\d,.]+)(.*)$/);
  const [ref, seen] = useReveal(live && !!m);
  const [n, setN] = useState(null);
  useEffect(() => {
    if (!m || !seen || !live) return undefined;
    const target = parseFloat(m[2].replace(/,/g, ""));
    const dec = (m[2].split(".")[1] || "").length;
    const t0 = performance.now();
    let raf;
    const step = (t) => {
      const p = Math.min(1, (t - t0) / 1200);
      setN((target * (1 - Math.pow(1 - p, 3))).toLocaleString("ko-KR", { minimumFractionDigits: dec, maximumFractionDigits: dec }));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [seen]); // eslint-disable-line
  return <span ref={ref}>{m && n !== null ? `${m[1]}${n}${m[3]}` : value}</span>;
}

export function Stats({ eyebrow, title, items = [], look = "big", style }) {
  return (
    <Sec style={style} defaults={{ width: "wide", align: "center" }}>
      <Head eyebrow={eyebrow} title={title} />
      <div className={`sb-stats look-${look}`}>{items.map((s, i) => (
        <div key={i} className="sb-stat"><div className="sb-stat-v"><E p={`items.${i}.value`} v={s.value}><CountUp value={s.value} /></E></div><div className="sb-muted"><E p={`items.${i}.label`} v={s.label} /></div></div>))}</div>
    </Sec>
  );
}

export function Steps({ eyebrow, title, items = [], look = "timeline", style }) {
  return (
    <Sec style={style} defaults={{ width: "wide" }}>
      <Head eyebrow={eyebrow} title={title} />
      <ol className={`sb-steps look-${look}`}>{items.map((s, i) => (
        <li key={i}><span className="sb-step-n">{String(i + 1).padStart(2, "0")}</span><div><b><E p={`items.${i}.title`} v={s.title} /></b>{s.body && <p className="sb-muted"><E p={`items.${i}.body`} v={s.body} multiline>{clean(s.body)}</E></p>}</div></li>))}</ol>
    </Sec>
  );
}

const stars = (n) => { const k = Math.max(0, Math.min(5, Number(n) || 0)); return k ? "★".repeat(k) + "☆".repeat(5 - k) : null; };
export function Testimonials({ eyebrow, title, items = [], look = "grid", style }) {
  if (look === "spotlight" && items[0]) {
    const t = items[0];
    return (
      <Sec style={style} defaults={{ width: "narrow", align: "center", bg: "surface" }}>
        <Head eyebrow={eyebrow} title={title} />
        <figure className="sb-spot">
          <blockquote>“<E p="items.0.quote" v={t.quote} multiline>{clean(t.quote)}</E>”</blockquote>
          <figcaption>{t.photo && <img src={img(t.photo)} alt="" />}<b><E p="items.0.name" v={t.name} /></b>{t.role && <span className="sb-muted"> · <E p="items.0.role" v={t.role} /></span>}{stars(t.rating) && <span className="sb-stars"> {stars(t.rating)}</span>}</figcaption>
        </figure>
      </Sec>
    );
  }
  return (
    <Sec style={style} defaults={{ width: "wide", bg: "surface" }}>
      <Head eyebrow={eyebrow} title={title} />
      <div className="sb-cards">{items.map((t, i) => (
        <blockquote key={i} className="sb-card quote">
          {stars(t.rating) && <div className="sb-stars">{stars(t.rating)}</div>}
          <p>“<E p={`items.${i}.quote`} v={t.quote} multiline>{clean(t.quote)}</E>”</p>
          <footer>{t.photo && <img src={img(t.photo)} alt="" />}<span><b><E p={`items.${i}.name`} v={t.name} /></b>{t.role && <span className="sb-muted"><br /><E p={`items.${i}.role`} v={t.role} /></span>}</span></footer>
        </blockquote>))}</div>
    </Sec>
  );
}

export function Profile({ photo, name, role, bio, career, layout = "side", style }) {
  return (
    <Sec style={style} defaults={{ width: "normal" }}>
      <div className={`sb-profile l-${layout}`}>
        {photo ? <img src={img(photo)} alt="" /> : <div className="sb-avatar" aria-hidden="true">{(name || "?").slice(0, 1)}</div>}
        <div>
          {role && <div className="sb-eyebrow"><E p="role" v={role} /></div>}
          <h2><E p="name" v={name} /></h2>
          {bio && <E p="bio" v={bio} as="div" multiline><Rich text={bio} /></E>}
          {career && <E p="career" v={career} as="div" multiline><ul className="sb-career">{clean(career).split("\n").filter(Boolean).map((c, i) => <li key={i}>{c}</li>)}</ul></E>}
        </div>
      </div>
    </Sec>
  );
}

export function FAQ({ eyebrow, title, items = [], style }) {
  return (
    <Sec style={style} defaults={{ width: "narrow" }}>
      <Head eyebrow={eyebrow} title={title} />
      <div className="sb-faqs">{items.map((f, i) => <details key={i} className="sb-faq"><summary><E p={`items.${i}.q`} v={f.q} /></summary><E p={`items.${i}.a`} v={f.a} as="div" multiline><Rich text={f.a} /></E></details>)}</div>
    </Sec>
  );
}

export function CTA({ title, body, buttonText, buttonLink, button2Text, button2Link, look = "band", style }) {
  return (
    <Sec style={style} defaults={{ bg: look === "band" ? "primary" : "none", align: "center", width: look === "card" ? "normal" : "wide", pad: "l" }}>
      <div className={`sb-cta look-${look}`}>
        {title && <h2><E p="title" v={title}>{inline(title, "c")}</E></h2>}
        {body && <p className="sb-lead"><E p="body" v={body} multiline>{clean(body)}</E></p>}
        <Buttons a={buttonText} al={buttonLink} b={button2Text} bl={button2Link} ap="buttonText" bp="button2Text" />
      </div>
    </Sec>
  );
}

export function Gallery({ eyebrow, title, items = [], cols = "3", ratio = "square", style }) {
  return (
    <Sec style={style} defaults={{ width: "wide" }}>
      <Head eyebrow={eyebrow} title={title} />
      {items.length === 0 ? <div className="sb-empty">사진을 추가해 주세요</div> : (
        <div className={`sb-gallery c${cols} r-${ratio}`}>{items.map((g, i) => (
          <figure key={i}>{g.src ? <img src={img(g.src)} alt={g.caption || ""} loading="lazy" /> : <div className="sb-empty">사진</div>}{g.caption && <figcaption><E p={`items.${i}.caption`} v={g.caption} /></figcaption>}</figure>))}</div>)}
    </Sec>
  );
}

export function Logos({ title, items = [], gray = "yes", style }) {
  return (
    <Sec style={style} defaults={{ width: "wide", align: "center", pad: "s" }}>
      {title && <div className="sb-eyebrow"><E p="title" v={title} /></div>}
      <div className={`sb-logos ${gray === "yes" ? "gray" : ""}`}>{items.map((l, i) => (l.src ? <img key={i} src={img(l.src)} alt={l.alt || ""} loading="lazy" /> : <span key={i} className="sb-logo-txt">{l.alt || "로고"}</span>))}</div>
    </Sec>
  );
}

function left(target) {
  const t = new Date(String(target || "").replace(" ", "T")).getTime();
  if (!Number.isFinite(t)) return null;
  const d = Math.max(0, t - Date.now());
  return { d: Math.floor(d / 864e5), h: Math.floor(d / 36e5) % 24, m: Math.floor(d / 6e4) % 60, s: Math.floor(d / 1e3) % 60, done: d === 0 };
}
export function Countdown({ title, body, target, endedText, buttonText, buttonLink, style }) {
  const [v, setV] = useState(() => left(target));
  useEffect(() => { setV(left(target)); const i = setInterval(() => setV(left(target)), 1000); return () => clearInterval(i); }, [target]);
  return (
    <Sec style={style} defaults={{ align: "center", bg: "dark", pad: "l" }}>
      {title && <h2><E p="title" v={title}>{inline(title, "cd")}</E></h2>}
      {!v ? <div className="sb-empty">마감 날짜를 2027-01-31 18:00 모양으로 넣어 주세요</div>
        : v.done ? <p className="sb-lead">{endedText || "마감되었습니다"}</p>
          : <div className="sb-count">{[["d", "일"], ["h", "시간"], ["m", "분"], ["s", "초"]].map(([k, l]) => <div key={k}><b>{String(v[k]).padStart(2, "0")}</b><span>{l}</span></div>)}</div>}
      {body && <p className="sb-lead"><E p="body" v={body} multiline>{clean(body)}</E></p>}
      {!v?.done && <Buttons a={buttonText} al={buttonLink} ap="buttonText" />}
    </Sec>
  );
}

export function Contact({ title, body, phone, email, kakao, address, style }) {
  return (
    <Sec style={style} defaults={{ width: "narrow", bg: "surface" }}>
      <Head title={title} />
      {body && <E p="body" v={body} as="div" multiline><Rich text={body} /></E>}
      <ul className="sb-contact">
        {phone && <li><span>전화</span><a href={`tel:${phone.replace(/[^0-9+]/g, "")}`}>{phone}</a></li>}
        {email && <li><span>이메일</span><a href={`mailto:${email}`}>{email}</a></li>}
        {kakao && <li><span>카카오톡</span><Go href={kakao}>채널로 문의하기</Go></li>}
        {address && <li><span>주소</span>{address}</li>}
      </ul>
    </Sec>
  );
}

export function Spacer({ size = "m", line = "none" }) {
  return <div className={`sb-spacer s-${size} line-${line}`} aria-hidden="true"><div className="sb-inner w-normal" /></div>;
}

export const BLOCKS = { Hero, Text, Image, Video, Button, Columns, Box, CourseList, PriceTable, Features, Stats, Steps,
  Testimonials, Profile, FAQ, CTA, Gallery, Logos, Countdown, Contact, Spacer };

export function Blocks({ items }) {
  return (items || []).map((b, i) => {
    const C = BLOCKS[b.type];
    return C ? <C key={b.props?.id || i} {...b.props} /> : null;
  });
}

// 테마를 입힌 바깥 틀(편집기 미리보기·공개 화면 공통)
export function Themed({ theme, children, live = false }) {
  return (
    <LiveCtx.Provider value={live}>
      <div className={`${themeClass(theme)} sb-page`} style={themeVars(theme)}>{children}</div>
    </LiveCtx.Provider>
  );
}

export function SiteContent({ data, theme }) {
  return <Themed theme={theme} live><Blocks items={data?.content} /></Themed>;
}
