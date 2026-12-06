// 출근해 영상(출근해 시안 video 조각). 영상은 시청해에서 보고, 여기서는 '보러 간 것'만 서버에 남긴다(교사 통계용).
import { useState } from "react";
import { api } from "../api.js";
import { Head, Loading, useLoad, useToast } from "../ui.jsx";

const GRAD = { newcomer: "#2453D4,#5B7FE6", cyber_univ: "#0F7A6B,#3FA796", work_then_study: "#A3470C,#D9792E" };

export default function Videos() {
  const toast = useToast();
  const [d, err, , setD] = useLoad(() => api.get("/s/videos"));
  const [busy, setBusy] = useState("");
  if (!d) return <Loading error={err} />;
  const open = async (v) => {
    // 팝업 차단을 피하려고 누른 순간 새 창을 먼저 열고, 주소를 받은 뒤 옮긴다.
    const w = window.open("", "_blank");
    setBusy(v.key);
    try {
      const r = await api.post(`/s/videos/${encodeURIComponent(v.key)}/open`);
      if (w) { w.opener = null; w.location.href = r.url; } else window.location.href = r.url;
      setD({ ...d, items: d.items.map((x) => (x.key === v.key ? { ...x, watched: true } : x)) });
    } catch (x) {
      if (w) w.close();
      toast(x.message);
    } finally { setBusy(""); }
  };
  return (
    <>
      <Head title="출근해 영상" sub="현장실습생과 신입 직장인을 위한 영상이에요. 보기를 누르면 시청해에서 열려요." />
      <div className="grid g340">
        {d.items.map((v) => (
          <article key={v.key} className="video">
            <div className="thumb" style={{ background: `linear-gradient(135deg,${GRAD[v.key] || "#2453D4,#5B7FE6"})` }}>
              <svg width="56" height="56" viewBox="0 0 24 24" fill="#fff" aria-hidden="true"><path d="M8 5v14l11-7z" /></svg>
            </div>
            <div className="col" style={{ padding: "20px 22px", gap: 8 }}>
              <h2 style={{ fontSize: 17 }}>{v.title}</h2>
              <p className="sub">{v.desc}</p>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                {v.ready ? (
                  <button className="btn line" style={{ height: 42 }} disabled={busy === v.key} onClick={() => open(v)}>
                    시청해에서 보기<span aria-hidden="true">↗</span>
                  </button>
                ) : <button className="btn ghost" style={{ height: 42, opacity: 0.6, cursor: "not-allowed" }} disabled>준비 중</button>}
                {v.watched && <span className="stat s-green">보러 간 적 있어요</span>}
              </div>
            </div>
          </article>
        ))}
      </div>
      {d.note && <p className="small" style={{ lineHeight: 1.6 }}>{d.note}</p>}
    </>
  );
}
