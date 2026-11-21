// 사이트 꾸미기: 테마(색·글꼴), 페이지 목록(첫 화면·소개 등), 템플릿으로 시작, 메뉴, 게시 기록 되돌리기.
import { useEffect, useState } from "react";
import { Card, DataTable, Empty, Loading, Modal, Page, useAction, useAsync } from "../../components/ui";
import { api } from "../../lib/api";
import { dt, rel, won } from "../../lib/format";
import { TEMPLATES } from "../../site/templates";
import { DEFAULT_THEME, themeVars } from "../../site/theme";
import { ThemePanel, ThemeSample } from "../../site/ThemePanel";

function Versions({ page, onClose, onRestored }) {
  const { data, loading } = useAsync(() => api.get(`/api/admin/site/pages/${page.id}/versions`), [page.id]);
  const [run] = useAction();
  return (
    <Modal title={`게시 기록: ${page.title}`} onClose={onClose}>
      {loading ? <Loading /> : <DataTable rows={data.items} columns={[{ key: "created_at", label: "게시", render: (v) => dt(v.created_at) },
        { key: "blocks", label: "블록", num: true }, { key: "note", label: "메모" },
        { key: "act", label: "", render: (v) => <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/site/pages/${page.id}/versions/${v.id}/restore`); onRestored(); onClose(); }, "그 판을 편집 중으로 불러왔습니다. 편집기에서 확인하고 게시하세요.")}>불러오기</button> }]}
        empty="아직 게시한 적이 없습니다" />}
      <p className="small muted">불러오면 '편집 중' 내용만 바뀝니다. 방문자 화면은 다시 게시해야 바뀝니다.</p>
    </Modal>
  );
}

// 새 페이지: 템플릿을 고르고 이름·주소를 정한다
function NewPage({ home, onClose, onMade }) {
  const [tpl, setTpl] = useState(home ? "launch" : "blank");
  const [f, setF] = useState({ title: home ? "홈" : "", slug: home ? "home" : "", in_menu: true });
  const [useTheme, setUseTheme] = useState(true);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const T = TEMPLATES.find((x) => x.key === tpl);
  const go = async () => {
    setBusy(true);
    setErr(null);
    try {
      const body = { ...f, slug: f.slug.trim().toLowerCase(), data: T.data(), theme: useTheme && T.theme ? T.theme : null };
      body.data.root.props.title = f.title;
      const p = await api.post("/api/admin/site/pages", body);
      onMade(p);
    } catch (e) { setErr(e.message); setBusy(false); }
  };
  return (
    <Modal title={home ? "첫 화면 만들기" : "페이지 추가"} wide onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>취소</button><button className="btn primary" disabled={busy || !f.title.trim() || !f.slug.trim()} onClick={go}>{busy ? "만드는 중…" : "만들고 편집"}</button></>}>
      {err && <div className="alert bad" role="alert">{err}</div>}
      <div className="field"><span>템플릿</span>
        <div className="sb-tpls">{TEMPLATES.map((x) => {
          const v = themeVars(x.theme || DEFAULT_THEME);
          return (
            <button key={x.key} type="button" className={`sb-tpl ${tpl === x.key ? "on" : ""}`} onClick={() => setTpl(x.key)} aria-pressed={tpl === x.key}>
              <div className="sb-tpl-art" style={{ background: x.theme ? `linear-gradient(135deg, ${x.theme.primary}, ${x.theme.accent})` : v["--sb-surface"], fontFamily: v["--sb-font-head"] }}>
                {x.theme ? <><i style={{ background: v["--sb-bg"] }} /><i style={{ background: v["--sb-bg"], width: "60%" }} /><i style={{ background: v["--sb-bg"], width: "40%" }} /></> : "+"}
              </div>
              <b>{x.name}</b><span className="small muted">{x.desc}</span>
            </button>
          );
        })}</div>
      </div>
      {T?.theme && <label className="check"><input type="checkbox" checked={useTheme} onChange={(e) => setUseTheme(e.target.checked)} /> 이 템플릿의 색·글꼴도 사이트 테마로 쓰기</label>}
      <div className="form-grid" style={{ marginTop: 10 }}>
        <label className="field"><span>페이지 이름 *</span><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
        <label className="field"><span>주소(영문) *</span><input className="input mono" value={f.slug} disabled={home} onChange={(e) => setF({ ...f, slug: e.target.value })} placeholder="about → /site/about" /></label>
        <label className="check" style={{ alignSelf: "end", paddingBottom: 10 }}><input type="checkbox" checked={f.in_menu} onChange={(e) => setF({ ...f, in_menu: e.target.checked })} /> 메뉴에 보이기</label>
      </div>
    </Modal>
  );
}

const SOCIALS = [["instagram", "인스타그램"], ["youtube", "유튜브"], ["blog", "블로그"], ["kakao", "카카오톡 채널"], ["facebook", "페이스북"], ["threads", "스레드"]];

// 사이트 머리(위쪽 버튼·투명 머리)와 바닥(문구·SNS)
function LayoutCard({ layout, enabled, onSaved }) {
  const [l, setL] = useState(layout);
  const [run, busy] = useAction();
  useEffect(() => setL(layout), [layout]);
  const changed = JSON.stringify(l) !== JSON.stringify(layout);
  const set = (k) => (e) => setL({ ...l, [k]: e.target.value });
  return (
    <Card title="머리·바닥" actions={enabled && <button className="btn sm primary" disabled={busy || !changed} onClick={() => run(async () => { await api.put("/api/admin/site/layout", { layout: l }); onSaved(); }, "저장했습니다. 모든 페이지에 바로 적용됩니다.")}>저장</button>}>
      <fieldset disabled={!enabled} style={{ border: 0, padding: 0, margin: 0 }}>
        <div className="form-grid">
          <div className="field"><span>위쪽 메뉴줄</span>
            <div className="sb-seg">{[["solid", "늘 채우기"], ["transparent", "첫 배너 위에 투명하게"]].map(([v, t]) => (
              <button key={v} type="button" className={l.header_style === v ? "on" : ""} onClick={() => setL({ ...l, header_style: v })}>{t}</button>))}</div>
            <span className="hint">투명하게 하면 첫 블록이 '큰 제목(배너)'일 때 그 위에 겹치고, 내리면 다시 채워집니다.</span></div>
          <div />
          <label className="field"><span>오른쪽 위 버튼 글자</span><input className="input" value={l.cta_text || ""} onChange={set("cta_text")} placeholder="예: 수강 신청 (비우면 '시작하기')" maxLength={30} /></label>
          <label className="field"><span>버튼 주소</span><input className="input" value={l.cta_link || ""} onChange={set("cta_link")} placeholder="/store, #price, https://…" /></label>
          <label className="field full"><span>바닥 소개 문구</span><textarea className="input" rows={2} value={l.footer_text || ""} onChange={set("footer_text")} maxLength={500} /></label>
          {SOCIALS.map(([k, t]) => (
            <label key={k} className="field"><span>{t}</span><input className="input" value={(l.socials || {})[k] || ""} placeholder="https://…"
              onChange={(e) => setL({ ...l, socials: { ...(l.socials || {}), [k]: e.target.value } })} /></label>))}
        </div>
      </fieldset>
    </Card>
  );
}

function ThemeCard({ theme, enabled, onSaved }) {
  const [t, setT] = useState(theme);
  const [run, busy] = useAction();
  useEffect(() => setT(theme), [theme]);
  const changed = JSON.stringify(t) !== JSON.stringify(theme);
  return (
    <Card title="사이트 테마" actions={enabled && <button className="btn sm primary" disabled={busy || !changed} onClick={() => run(async () => { await api.put("/api/admin/site/theme", { theme: t }); onSaved(); }, "테마를 저장했습니다. 모든 페이지에 바로 적용됩니다.")}>테마 저장</button>}>
      <div className="sb-theme-row">
        <ThemeSample theme={t} />
        {enabled ? <ThemePanel value={t} onChange={setT} /> : <p className="small muted">부가 기능을 추가하면 바꿀 수 있습니다.</p>}
      </div>
    </Card>
  );
}

export function Site() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/site"), []);
  const [form, setForm] = useState(null);
  const [hist, setHist] = useState(null);
  const [run] = useAction();
  if (loading || !data) return <Page title="사이트 꾸미기"><Loading /></Page>;
  const edit = (p) => { location.href = `/admin/site/${p.id}/edit`; };
  const hasHome = data.pages.some((p) => p.slug === "home");
  const move = (p, d) => run(async () => { await api.patch(`/api/admin/site/pages/${p.id}`, { sort: Math.max(0, p.sort + d) }); reload(); });
  return (
    <Page title="사이트 꾸미기" desc="템플릿에서 시작해 블록을 끌어다 놓고, 색·글꼴·배경 사진·칸 나누기로 자유롭게 꾸밉니다. 로그인하지 않은 사람도 볼 수 있습니다."
      actions={data.enabled && <button className="btn primary" onClick={() => setForm({ home: !hasHome })}>{hasHome ? "페이지 추가" : "첫 화면 만들기"}</button>}>
      {!data.enabled && (
        <div className="alert warn row between" role="alert" style={{ flexWrap: "wrap" }}>
          <span>사이트 꾸미기는 유료 부가 기능입니다{data.addon && ` (1년 ${won(data.addon.annual_price)}, 연회비 기간 중간에 사면 남은 기간만큼)`}.
            {data.pages.length > 0 && " 만든 페이지는 그대로 남아 있고, 다시 추가하면 바로 이어서 쓸 수 있습니다."}</span>
          <a className="btn sm primary" href="/admin/plan">이용권·연회비</a>
        </div>
      )}
      <Card title="페이지">
        {data.pages.length === 0 ? <Empty title="아직 만든 페이지가 없습니다">{data.enabled && "'첫 화면 만들기'에서 템플릿을 고르면 바로 쓸 수 있는 화면이 만들어집니다."}</Empty> : (
          <DataTable rows={data.pages} columns={[
            { key: "title", label: "페이지", render: (p) => <><b>{p.title}</b> <span className="mono small muted">{p.slug === "home" ? "첫 화면" : `/site/${p.slug}`}</span></> },
            { key: "state", label: "상태", render: (p) => (p.is_published ? <span className="badge good">게시됨</span> : <span className="badge">게시 전</span>) },
            { key: "changes", label: "", render: (p) => (p.is_published && p.has_changes ? <span className="badge warn">게시 안 한 변경</span> : null) },
            { key: "in_menu", label: "메뉴", render: (p) => <label className="check"><input type="checkbox" checked={p.in_menu} disabled={!data.enabled}
              onChange={(e) => run(async () => { await api.patch(`/api/admin/site/pages/${p.id}`, { in_menu: e.target.checked }); reload(); })} /> 보이기</label> },
            { key: "updated_at", label: "고친 때", render: (p) => rel(p.updated_at) },
            { key: "act", label: "", render: (p) => <span className="row">
              {data.enabled && <button className="btn sm primary" onClick={() => edit(p)}>편집</button>}
              <a className="btn sm" href={`/site/${p.slug}?preview=1`} target="_blank" rel="noreferrer" title="게시 전 편집 중인 모습">미리보기</a>
              {p.is_published && <a className="btn sm" href={`/site/${p.slug}`} target="_blank" rel="noreferrer">공개 화면</a>}
              {data.enabled && p.slug !== "home" && <><button className="btn sm" aria-label="위로" onClick={() => move(p, -1)}>↑</button><button className="btn sm" aria-label="아래로" onClick={() => move(p, 1)}>↓</button></>}
              <button className="btn sm" onClick={() => setHist(p)}>기록</button>
              {p.is_published && <button className="btn sm" onClick={() => { if (confirm("방문자에게서 이 페이지를 내릴까요? 편집 내용은 남습니다.")) run(async () => { await api.post(`/api/admin/site/pages/${p.id}/unpublish`); reload(); }, "페이지를 내렸습니다."); }}>내리기</button>}
              {p.slug !== "home" && <button className="btn sm" onClick={() => { if (confirm(`'${p.title}' 페이지와 게시 기록을 지울까요? 되돌릴 수 없습니다.`)) run(async () => { await api.del(`/api/admin/site/pages/${p.id}`); reload(); }, "지웠습니다."); }}>지우기</button>}
            </span> }]} />)}
        <p className="small muted">첫 화면을 게시하면 로그인하지 않은 방문자가 주소로 들어왔을 때 그 화면을 봅니다(로그인한 학습자는 '소개' 메뉴로). 페이지는 {data.max_pages}개까지 만들 수 있습니다.</p>
      </Card>
      <div className="mt"><ThemeCard theme={{ ...DEFAULT_THEME, ...(data.theme || {}) }} enabled={data.enabled} onSaved={reload} /></div>
      <div className="mt"><LayoutCard layout={data.layout || { header_style: "solid", socials: {} }} enabled={data.enabled} onSaved={reload} /></div>
      {form && <NewPage home={form.home} onClose={() => setForm(null)} onMade={edit} />}
      {hist && <Versions page={hist} onClose={() => setHist(null)} onRestored={reload} />}
    </Page>
  );
}
