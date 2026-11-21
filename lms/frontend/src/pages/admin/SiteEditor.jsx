// 사이트 꾸미기 편집기(전체 화면, 한국어 화면을 직접 짰다 — 편집 엔진은 Puck).
//  왼쪽  '블록' 탭: 끌어다 미리보기에 놓기 / '구조' 탭: 페이지에 놓인 블록 차례(눌러서 고르기·끌어서 순서 바꾸기)
//  가운데 미리보기: 휴대폰·태블릿·PC 폭으로 바꿔 보기. 블록을 누르면 고르고, 위에 뜨는 막대로 복제·삭제
//  오른쪽 고른 블록(또는 페이지)의 글·사진·디자인
// '임시 저장'은 편집 중인 것만, '게시'를 눌러야 방문자에게 보인다. '미리보기'는 게시 전 모습을 새 창으로.
import { createUsePuck, Puck } from "@measured/puck";
import "@measured/puck/puck.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Loading, Modal } from "../../components/ui";
import { api } from "../../lib/api";
import { EditCtx, Themed } from "../../site/blocks";
import { config as baseConfig } from "../../site/editorConfig";
import { ThemePanel, ThemeSample } from "../../site/ThemePanel";
import { DEFAULT_THEME } from "../../site/theme";

const usePuckS = createUsePuck();
const ROOT_ZONE = "root:default-zone";

// 왼쪽 블록 목록의 한 줄: 끌어다 놓아도 되고, 누르면 고른 블록 바로 뒤(없으면 맨 끝)에 들어간다(터치 화면·끌기 어려울 때)
function DrawerItem({ children, name }) {
  const dispatch = usePuckS((s) => s.dispatch);
  const sel = usePuckS((s) => s.appState.ui.itemSelector);
  const rootCount = usePuckS((s) => (s.appState.data.content || []).length);
  const zoneCount = usePuckS((s) => (sel?.zone && sel.zone !== ROOT_ZONE ? (s.appState.data.zones?.[sel.zone] || []).length : null));
  const add = () => {
    const zone = sel?.zone || ROOT_ZONE;
    const index = sel ? sel.index + 1 : (zone === ROOT_ZONE ? rootCount : zoneCount ?? 0);
    dispatch({ type: "insert", componentType: name, destinationIndex: index, destinationZone: zone });
    dispatch({ type: "setUi", ui: { itemSelector: { index, zone } } });
  };
  return (
    <div className="se-drawer-item" role="button" tabIndex={0} title="누르면 추가, 끌면 원하는 곳에 놓기" onClick={add}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); add(); } }}>{children}</div>
  );
}
// 오른쪽 설정 칸: 글·사진 같은 '내용'을 먼저, 배경·여백·효과 같은 '디자인'은 접어 둔다
function ObjectField({ children, name, field }) {
  if (name !== "style") return children;
  return (
    <details className="se-design">
      <summary>{field?.label || "디자인"} <span>배경·글자색·여백·너비·정렬·효과·숨기기</span></summary>
      {children}
    </details>
  );
}
const OVERRIDES = { drawerItem: DrawerItem, fieldTypes: { object: ObjectField } };

// a.b.0.c 경로에 값 넣기(원본은 그대로 두고 새 객체)
function setIn(obj, path, val) {
  const [k, ...rest] = path.split(".");
  const key = /^\d+$/.test(k) ? Number(k) : k;
  const cur = obj?.[key];
  const next = rest.length ? setIn(cur ?? (/^\d+$/.test(rest[0]) ? [] : {}), rest.join("."), val) : val;
  if (Array.isArray(obj)) { const c = [...obj]; c[key] = next; return c; }
  return { ...(obj || {}), [key]: next };
}

// Puck 안쪽에서 편집 API 를 바깥(EditCtx)으로 건네준다
function PuckBridge({ apiRef }) {
  const getItemById = usePuckS((s) => s.getItemById);
  const getSelectorForId = usePuckS((s) => s.getSelectorForId);
  const dispatch = usePuckS((s) => s.dispatch);
  apiRef.current = { getItemById, getSelectorForId, dispatch };
  return null;
}
const DEVICES = [["mobile", "휴대폰", 390], ["tablet", "태블릿", 820], ["desktop", "PC", null]];

function Shell({ page, dirty, busy, onExit, onSave, onTheme, onPreview, apiRef }) {
  const [tab, setTab] = useState("blocks");
  const [device, setDevice] = useState("desktop");
  const history = usePuckS((s) => s.history);
  const dispatch = usePuckS((s) => s.dispatch);
  const selected = usePuckS((s) => s.selectedItem);
  const cfg = usePuckS((s) => s.config);
  const count = usePuckS((s) => (s.appState.data.content || []).length);
  const width = DEVICES.find((d) => d[0] === device)[2];
  const label = selected ? (cfg.components[selected.type]?.label || selected.type) : null;

  // Ctrl/⌘+S 로 임시 저장
  useEffect(() => {
    const k = (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); onSave(false); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onSave]);

  return (
    <div className="se">
      <PuckBridge apiRef={apiRef} />
      <header className="se-top">
        <button type="button" className="se-ghost" onClick={onExit} title="사이트 꾸미기 목록으로">← 나가기</button>
        <div className="se-title"><b>{page.title}</b><span>{page.slug === "home" ? "첫 화면" : `/site/${page.slug}`}{dirty ? " · 저장 안 됨" : " · 저장됨"}</span></div>
        <div className="se-dev" role="radiogroup" aria-label="미리보기 크기">
          {DEVICES.map(([k, l]) => <button key={k} type="button" role="radio" aria-checked={device === k} className={device === k ? "on" : ""} onClick={() => setDevice(k)}>{l}</button>)}
        </div>
        <div className="se-hist">
          <button type="button" className="se-ghost" disabled={!history.hasPast} onClick={history.back} title="되돌리기 (Ctrl+Z)">↶</button>
          <button type="button" className="se-ghost" disabled={!history.hasFuture} onClick={history.forward} title="다시 하기 (Ctrl+Shift+Z)">↷</button>
        </div>
        <div className="se-actions">
          <button type="button" className="btn sm" onClick={onTheme}>🎨 테마</button>
          <button type="button" className="btn sm" onClick={onPreview}>미리보기</button>
          <button type="button" className="btn sm" disabled={busy} onClick={() => onSave(false)} title="Ctrl+S">임시 저장</button>
          <button type="button" className="btn sm primary" disabled={busy} onClick={() => onSave(true)}>게시</button>
        </div>
      </header>
      <aside className="se-left">
        <div className="se-tabs" role="tablist">
          <button type="button" role="tab" aria-selected={tab === "blocks"} className={tab === "blocks" ? "on" : ""} onClick={() => setTab("blocks")}>블록</button>
          <button type="button" role="tab" aria-selected={tab === "outline"} className={tab === "outline" ? "on" : ""} onClick={() => setTab("outline")}>구조</button>
        </div>
        <p className="se-hint">{tab === "blocks" ? "블록을 누르면 고른 블록 뒤(없으면 맨 끝)에 들어갑니다. 끌어서 원하는 곳에 놓아도 되고, '칸 나누기'·'상자' 안에도 놓을 수 있어요." : "놓인 블록 차례입니다. 눌러서 고르고, 끌어서 순서를 바꿉니다."}</p>
        <div className="se-scroll">{tab === "blocks" ? <Puck.Components /> : <Puck.Outline />}</div>
      </aside>
      <main className="se-center">
        <div className="se-canvas" style={{ width: width ? `${width}px` : "100%" }}>
          {count === 0 && <div className="se-empty">왼쪽 '블록'에서 마음에 드는 블록을 누르거나 여기로 끌어 놓아 보세요.</div>}
          <Puck.Preview />
        </div>
      </main>
      <aside className="se-right">
        <div className="se-right-head">
          <b>{label ? `${label}` : "페이지 설정"}</b>
          {selected && <button type="button" className="se-ghost" onClick={() => dispatch({ type: "setUi", ui: { itemSelector: null } })}>페이지 설정으로</button>}
        </div>
        {!selected && <p className="se-hint">미리보기에서 블록을 누르면 여기서 글·사진·디자인을 고칩니다. 글자는 미리보기에서 <b>두 번 눌러</b> 바로 고칠 수도 있어요.</p>}
        <div className="se-scroll"><Puck.Fields /></div>
      </aside>
    </div>
  );
}

export function SiteEditor() {
  const { id } = useParams();
  const nav = useNavigate();
  const [page, setPage] = useState(null);
  const [theme, setTheme] = useState(DEFAULT_THEME);
  const [draftTheme, setDraftTheme] = useState(null);
  const [err, setErr] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const latest = useRef(null);
  const apiRef = useRef(null);
  // 미리보기에서 글을 두 번 눌러 고친 값을 그 블록에 넣는다(되돌리기 기록에도 남는다)
  const editText = useCallback((id, path, value) => {
    const a = apiRef.current;
    const item = a?.getItemById(id);
    const sel = a?.getSelectorForId(id);
    if (!item || !sel) return;
    a.dispatch({ type: "replace", destinationIndex: sel.index, destinationZone: sel.zone, data: { ...item, props: setIn(item.props, path, value) } });
  }, []);

  useEffect(() => {
    api.get(`/api/admin/site/pages/${id}`).then((p) => {
      setPage(p);
      setTheme({ ...DEFAULT_THEME, ...(p.theme || {}) });
      latest.current = p.draft;
      document.title = `편집: ${p.title}`;
    }).catch((e) => setErr(e.message));
  }, [id]);

  useEffect(() => {
    const warn = (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const config = useMemo(() => ({ ...baseConfig, root: { ...baseConfig.root, render: ({ children }) => <Themed theme={draftTheme || theme}>{children}</Themed> } }), [theme, draftTheme]);

  const say = (text, bad) => { setMsg({ text, bad }); setTimeout(() => setMsg(null), 4000); };
  const save = async (publish) => {
    setBusy(true);
    try {
      if (publish) await api.post(`/api/admin/site/pages/${id}/publish`, { data: latest.current });
      else await api.put(`/api/admin/site/pages/${id}/draft`, { data: latest.current });
      setDirty(false);
      say(publish ? "게시했습니다. 방문자에게 바로 보입니다." : "임시 저장했습니다(아직 방문자에게는 안 보임).");
      return true;
    } catch (e) {
      say(e.message, true);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const preview = async () => {
    const w = window.open("about:blank", "_blank");  // 팝업 차단을 피하려고 먼저 연다
    if (await save(false)) { if (w) w.location.href = `/site/${page.slug}?preview=1`; } else if (w) w.close();
  };
  const saveTheme = async () => {
    try {
      const th = await api.put("/api/admin/site/theme", { theme: draftTheme });
      setTheme(th);
      setDraftTheme(null);
      say("테마를 저장했습니다. 게시된 모든 페이지에 바로 적용됩니다.");
    } catch (e) { say(e.message, true); }
  };

  if (err) return <main className="page"><div className="alert bad" role="alert">{err}</div><a className="btn" href="/admin/site">돌아가기</a></main>;
  if (!page) return <Loading />;
  if (!page.enabled) {
    return <main className="page"><div className="alert warn" role="alert">사이트 꾸미기 부가 기능이 없어 편집할 수 없습니다. 만든 페이지는 그대로 남아 있습니다.</div>
      <a className="btn primary" href="/admin/plan">이용권·연회비</a> <a className="btn" href="/admin/site">돌아가기</a></main>;
  }
  return (
    <div className="sb-editor">
      {msg && <div className={`sb-editor-msg ${msg.bad ? "bad" : ""}`} role="status">{msg.text}</div>}
      <EditCtx.Provider value={editText}>
      <Puck config={config} data={page.draft} overrides={OVERRIDES} onChange={(d) => { latest.current = d; setDirty(true); }} onPublish={() => save(true)}>
        <Shell page={page} dirty={dirty} busy={busy} onSave={save} onPreview={preview} apiRef={apiRef}
          onTheme={() => setDraftTheme({ ...theme })}
          onExit={() => { if (!dirty || confirm("저장하지 않은 변경이 있습니다. 나갈까요?")) nav("/admin/site"); }} />
      </Puck>
      </EditCtx.Provider>
      {draftTheme && (
        <Modal title="사이트 테마" wide onClose={() => setDraftTheme(null)}
          footer={<><button className="btn" onClick={() => setDraftTheme(null)}>취소</button><button className="btn primary" onClick={saveTheme}>테마 저장</button></>}>
          <p className="small muted">사이트 전체(모든 페이지)에 적용됩니다. 바꾸는 동안 뒤쪽 미리보기에 바로 보입니다.</p>
          <ThemeSample theme={draftTheme} />
          <ThemePanel value={draftTheme} onChange={setDraftTheme} />
        </Modal>
      )}
    </div>
  );
}
