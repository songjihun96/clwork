// 사이트 테마 고르기: 묶음(프리셋)으로 한 번에, 또는 색·배경·글꼴·모서리·버튼·여백을 하나씩.
import { BACKGROUNDS, FONTS, HEADING_FONTS, PRESETS, themeVars } from "./theme";

const Seg = ({ label, value, options, onChange }) => (
  <div className="field"><span>{label}</span>
    <div className="sb-seg" role="radiogroup" aria-label={label}>
      {options.map(([v, l]) => <button key={v} type="button" role="radio" aria-checked={value === v} className={value === v ? "on" : ""} onClick={() => onChange(v)}>{l}</button>)}
    </div>
  </div>
);

export function ThemePanel({ value, onChange }) {
  const t = value;
  const set = (k) => (v) => onChange({ ...t, [k]: v });
  return (
    <div className="sb-theme-panel">
      <div className="sb-presets">
        {PRESETS.map((p) => {
          const v = themeVars(p.theme);
          const on = Object.keys(p.theme).every((k) => t[k] === p.theme[k]);
          return (
            <button key={p.key} type="button" className={`sb-preset ${on ? "on" : ""}`} onClick={() => onChange({ ...p.theme })} aria-pressed={on}
              style={{ background: v["--sb-bg"], color: v["--sb-text"], fontFamily: v["--sb-font-head"], borderRadius: v["--sb-radius"] }}>
              <span className="sw" style={{ background: p.theme.primary }} /><span className="sw" style={{ background: p.theme.accent }} />
              <b>{p.label}</b>
            </button>
          );
        })}
      </div>
      <div className="form-grid" style={{ marginTop: 12 }}>
        <label className="field"><span>기본 색</span><input type="color" value={t.primary} onChange={(e) => set("primary")(e.target.value)} /></label>
        <label className="field"><span>강조 색</span><input type="color" value={t.accent} onChange={(e) => set("accent")(e.target.value)} /></label>
        <Seg label="배경" value={t.background} onChange={set("background")} options={Object.entries(BACKGROUNDS).map(([k, x]) => [k, x.label])} />
        <Seg label="모서리" value={t.radius} onChange={set("radius")} options={[["sharp", "각지게"], ["soft", "살짝 둥글게"], ["round", "둥글게"]]} />
        <label className="field"><span>본문 글꼴</span><select className="input" value={t.font} onChange={(e) => set("font")(e.target.value)}>
          {Object.entries(FONTS).map(([k, f]) => <option key={k} value={k}>{f.label}</option>)}</select></label>
        <label className="field"><span>제목 글꼴</span><select className="input" value={t.heading_font} onChange={(e) => set("heading_font")(e.target.value)}>
          {Object.entries(HEADING_FONTS).map(([k, f]) => <option key={k} value={k}>{f.label}</option>)}</select></label>
        <Seg label="버튼" value={t.button} onChange={set("button")} options={[["solid", "채움"], ["pill", "알약"], ["outline", "테두리"]]} />
        <Seg label="여백" value={t.density} onChange={set("density")} options={[["compact", "촘촘"], ["normal", "보통"], ["airy", "넉넉"]]} />
      </div>
    </div>
  );
}

// 테마 미리보기(작은 견본)
export function ThemeSample({ theme }) {
  const v = themeVars(theme);
  return (
    <div className="sb-sample" style={{ ...v, background: v["--sb-bg"], color: v["--sb-text"] }}>
      <div className="sb-sample-hero" style={{ background: `linear-gradient(120deg, ${theme.primary}, ${theme.accent})` }}>
        <div style={{ fontFamily: v["--sb-font-head"], fontSize: 22, fontWeight: 800 }}>제목은 이렇게 보여요</div>
        <div style={{ fontFamily: v["--sb-font"], opacity: 0.9 }}>본문 글은 이런 느낌이에요.</div>
      </div>
      <div style={{ display: "flex", gap: 8, padding: 14, flexWrap: "wrap" }}>
        <span className={`sb-btn primary btn-${theme.button}`} style={{ borderRadius: v["--sb-btn-radius"], ...(theme.button === "outline" ? { background: "transparent", color: theme.primary } : {}) }}>수강 신청</span>
        <span className="sb-btn ghost" style={{ borderRadius: v["--sb-btn-radius"] }}>더 알아보기</span>
        <span style={{ padding: "8px 12px", background: v["--sb-surface"], borderRadius: v["--sb-radius"], border: `1px solid ${v["--sb-border"]}`, fontFamily: v["--sb-font"] }}>카드 모서리</span>
      </div>
    </div>
  );
}
