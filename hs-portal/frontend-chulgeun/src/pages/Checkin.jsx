import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import { Head, Loading, longDate, useLoad, useToast } from "../ui.jsx";

const ETC = 5;

export default function Checkin() {
  const [d, err, reload] = useLoad(() => api.get("/s/check"));
  const toast = useToast();
  const [edit, setEdit] = useState(false);
  const [wx, setWx] = useState(null);
  const [score, setScore] = useState(null);
  const [items, setItems] = useState(new Set());
  const [etc, setEtc] = useState("");
  const [help, setHelp] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { setEdit(false); }, [d]);
  if (!d) return <Loading error={err} />;

  const reset = (keep) => {
    const m = keep && d.mine;
    setWx(m ? m.weather : null);
    setScore(m ? m.score : null);
    setItems(new Set(m ? m.items : []));
    setEtc(m ? m.etc_text : "");
    setHelp(m ? m.help : null);
  };

  const done = d.mine && !edit;
  // 결과 화면(시안 그대로)
  if (done || (!d.open && !edit)) {
    const m = d.mine || (!d.open ? d.last : null);
    if (!m) {
      return (
        <>
          <Head title="한 주 체크하기" />
          <section className="card col" style={{ maxWidth: 760, gap: 16 }}>
            <span className="stat s-blue" style={{ alignSelf: "flex-start" }}>{longDate(d.opens_at.slice(0, 10))}에 열려요</span>
            <h2 style={{ fontSize: 22 }}>한 주 체크하기는 금요일에 열려요</h2>
            <p className="sub" style={{ fontSize: 15 }}>매주 금요일, 한 주 동안의 회사 생활을 돌아봐요. 다음 주 월요일 낮 12시까지 할 수 있어요.</p>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}><Link className="btn ghost" to="/">홈으로</Link></div>
          </section>
        </>
      );
    }
    const sun = m.weather === "s";
    const alert = d.mine ? d.alerted : false;
    const board = !sun && m.help === 1;
    return (
      <>
        <Head title="한 주 체크하기" />
        {!d.mine && <span className="stat s-blue" style={{ alignSelf: "flex-start" }}>지난 결과 · 다음 한 주 체크하기는 {longDate(d.opens_at.slice(0, 10))}</span>}
        <section className="card col" style={{ maxWidth: 760, gap: 16 }}>
          <span className={"stat " + (sun ? "s-green" : alert ? "s-warm" : "s-blue")} style={{ alignSelf: "flex-start" }}>
            {sun ? "☀ 맑음 " + m.score + "점" : alert ? "담당 선생님께 알렸어요" : "☁ 흐림 " + m.score + "점"}
          </span>
          <h2 style={{ fontSize: 22 }}>{sun ? "좋은 한 주였네요!" : alert ? "선생님이 곧 연락할 거예요" : "이번 주도 잘 버텨 줬어요"}</h2>
          <p className="sub" style={{ fontSize: 15 }}>
            {sun ? "고른 내용은 담당 선생님도 봐요. 잘 지내는 소식도 선생님께는 큰 힘이 돼요."
              : alert ? "고른 내용은 담당 선생님만 봐요. 급하면 고용노동부 상담센터 1350에 바로 전화해도 돼요."
                : board ? "고민 게시판에 글을 쓰면 전문 강사님들이 답해 줘요. 담당 선생님도 글을 볼 수 있어요."
                  : "고른 내용은 담당 선생님이 봐요. 다음 한 주 체크하기는 다음 주 금요일이에요."}
          </p>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {board && <Link className="btn" to="/board?write=1">고민 쓰러 가기</Link>}
            {alert && <a className="btn line" href="tel:1350">1350 전화하기</a>}
            <Link className="btn ghost" to="/">홈으로</Link>
            {d.open && <button className="btn ghost" onClick={() => { reset(true); setEdit(true); }}>다시 하기</button>}
          </div>
        </section>
      </>
    );
  }

  const sun = wx === "s", cloud = wx === "c";
  const list = sun ? d.goods : d.risks;
  const ready = wx && score !== null && (sun || help !== null);
  const pickWx = (k) => { if (wx !== k) { setWx(k); setScore(null); setItems(new Set()); setEtc(""); setHelp(null); } };
  const toggle = (i) => { const s = new Set(items); s.has(i) ? s.delete(i) : s.add(i); setItems(s); };
  const submit = async () => {
    if (!ready) return;
    setBusy(true);
    try {
      await api.post("/s/check", { weather: wx, score, items: [...items], etc_text: items.has(ETC) ? etc : "", help: cloud ? help : null });
      toast("보냈어요");
      reload();
    } catch (x) {
      toast(x.message);
    } finally {
      setBusy(false);
    }
  };
  const wxBtn = (k, icon, label, desc, color) => (
    <button onClick={() => pickWx(k)} aria-pressed={wx === k} style={{ flex: "1 1 220px", minHeight: 120, borderRadius: 20, border: `2px solid ${wx === k ? color : "#E6E9F1"}`, background: wx === k ? (k === "s" ? "#F0FAF7" : "#F4F5F8") : "#fff", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 6, padding: 16 }}>
      <span style={{ fontSize: 40, lineHeight: 1 }} aria-hidden="true">{icon}</span>
      <span style={{ fontSize: 19, fontWeight: 900, color: wx === k ? color : "#1A2238" }}>{label}</span>
      <span className="small">{desc}</span>
    </button>
  );

  return (
    <>
      <Head title="한 주 체크하기" sub={<b style={{ color: "#1A2238", fontSize: 16 }}>매주 금요일, 한 주 동안의 회사 생활을 돌아봐요. 일주일에 한 번, 30초면 끝나요. 고른 내용은 담당 선생님이 봐요.</b>} />
      <span className="stat s-blue" style={{ alignSelf: "flex-start" }}>{d.label}</span>
      <div className="col" style={{ maxWidth: 760, gap: 16 }}>
        <section className="card col"><h2>이번 주 날씨는 어땠어요?</h2>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            {wxBtn("s", "☀️", "맑음", "좋은 일이 더 많았어요", "#0F7A6B")}
            {wxBtn("c", "☁️", "흐림", "힘든 일이 더 많았어요", "#5B6478")}
          </div>
        </section>
        {wx && <>
          <section className="card col"><h2>1. 이번 주 회사 생활, {sun ? "얼마나 좋았어요?" : "얼마나 힘들었어요?"}</h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} className={"pill" + (score === n ? " on" : "")} style={{ minWidth: 56, fontSize: 17 }} aria-pressed={score === n} aria-label={`${sun ? "좋음" : "나쁨"} ${n}점`} onClick={() => setScore(n)}>{n}</button>
              ))}
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", maxWidth: 320 }} className="small">
              <span>1 {sun ? "조금 좋음" : "조금 나쁨"}</span><span>5 {sun ? "아주 좋음" : "아주 나쁨"}</span>
            </div>
          </section>
          <section className="card col"><h2>2. 이번 주에 이런 일이 있었어요</h2>
            <p className="small">{sun ? "좋았던 일을" : "해당하는 것을"} 모두 골라요. 없으면 넘어가도 돼요.</p>
            {list.map((r, i) => (
              <button key={i} className={"chk" + (items.has(i) ? " on" : "")} aria-pressed={items.has(i)} onClick={() => toggle(i)}>
                <span className="box">{items.has(i) ? "✓" : ""}</span>{r}
              </button>
            ))}
            {items.has(ETC) && (
              <label className="field"><span className="sr">기타 내용</span>
                <textarea rows={3} value={etc} maxLength={500} onChange={(e) => setEtc(e.target.value)} placeholder={sun ? "어떤 좋은 일이 있었는지 적어 주세요" : "어떤 일이 있었는지 적어 주세요. 담당 선생님만 봐요."} />
              </label>
            )}
          </section>
          {cloud && (
            <section className="card col"><h2>3. 도움이 필요해요?</h2>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {d.helps.map((h, i) => (
                  <button key={i} className={"pill" + (help === i ? " on" : "")} aria-pressed={help === i} onClick={() => setHelp(i)}>{h}</button>
                ))}
              </div>
            </section>
          )}
          <button className="btn" style={{ height: 54, fontSize: 16, ...(ready ? {} : { background: "#B8C3DE", cursor: "not-allowed" }) }} disabled={!ready || busy} onClick={submit}>
            {ready ? (busy ? "보내는 중…" : "보내기") : sun ? "1번 점수를 골라 주세요" : "1번 점수와 3번을 골라 주세요"}
          </button>
        </>}
      </div>
    </>
  );
}
