import { useEffect, useState } from "react";
import { pv, shareLink, whoLabel } from "../../previewApi";
import { toast } from "../../toast";

/** 선배 이야기 카드. 작성자 이름은 서버가 아예 보내지 않는다(중학생 화면 비공개). */
export function StoryCard({ s, schoolShort, open: forceOpen, onToggle, actions = true, go, reported, onReport }) {
  const open = forceOpen;
  return (
    <article className="pv-story" id={`story-${s.id}`}>
      <div className="who">
        <span className={`badge ${s.grade === "grad" ? "badge-cat" : "badge-done"}`}>{s.grade === "grad" ? "졸업생" : "재학생"}</span>
        <span>{whoLabel(s)}</span>
      </div>
      <div className="pv-ba">
        <div className="b"><span className="label">중학교 때 나는</span><b>{s.before}</b></div>
        <div className="arrow" aria-hidden="true">→</div>
        <div className="a"><span className="label">{schoolShort}에 와서 지금 나는</span><b>{s.after}</b></div>
      </div>
      <blockquote>“{s.title}”</blockquote>
      {open && <div className="body">{s.body}</div>}
      {actions && (
        <>
          <div className="pv-row">
            <button className="btn btn-signal btn-sm" onClick={onToggle}>{open ? "접기" : "이야기 전체 읽기"}</button>
            {go && <button className="btn btn-ghost btn-sm" onClick={() => go("qa", { dept: s.department })}>{s.department}에 문의</button>}
          </div>
          <div className="pv-row" style={{ justifyContent: "space-between" }}>
            <button className="pv-link" onClick={async () => {
              const m = await shareLink(`${window.location.origin}${window.location.pathname}?tab=story&from=share#story-${s.id}`, `${schoolShort} 선배 이야기`);
              if (m) toast(m);
            }}>카카오톡으로 공유</button>
            <button className="pv-link muted" disabled={reported} onClick={onReport}>{reported ? "신고했어요" : "신고"}</button>
          </div>
        </>
      )}
    </article>
  );
}

export default function PublicStories({ school, b, go, focus }) {
  const [filter, setFilter] = useState(focus.dept || "all");
  const [opened, setOpened] = useState(() => new Set(focus.story ? [focus.story] : []));
  const [reported, setReported] = useState(() => new Set());
  const short = school.short_name || school.name;

  useEffect(() => {
    const id = focus.story || Number((window.location.hash.match(/story-(\d+)/) || [])[1]);
    if (id) { setOpened((o) => new Set([...o, id])); setTimeout(() => document.getElementById(`story-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 80); }
  }, [focus.story]);

  const depts = b.depts.filter((d) => b.stories.some((s) => s.department === d.name));
  const list = b.stories.filter((s) => filter === "all" || s.department === filter
    || (filter === "grad" && s.grade === "grad") || (filter === "cur" && s.grade !== "grad"));
  const toggle = (id) => setOpened((o) => { const n = new Set(o); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const report = async (id) => {
    try { const r = await pv.report(id); toast(r.message); setReported((x) => new Set([...x, id])); }
    catch (e) { toast.error(e.message); }
  };

  return (
    <>
      <div className="pv-sec-title"><h2>선배 이야기</h2><span className="pv-sub">중학교 땐 성적이 낮았지만, 여기 와서 달라진 재학생·졸업생이 직접 쓴 글</span></div>
      <div className="notice">중학교 성적표가 끝이 아니래요. 선배들이 직접 쓰고, 학교 선생님이 사실을 확인한 글만 올라와요.</div>
      <div className="iv-regions pv-filter">
        {[["all", "전체"], ["cur", "재학생"], ["grad", "졸업생"], ...depts.map((d) => [d.name, d.name])].map(([v, n]) => (
          <button key={v} className={`iv-region ${filter === v ? "on" : ""}`} onClick={() => setFilter(v)}>{n}</button>
        ))}
      </div>
      <div className="pv-grid2" style={{ alignItems: "start" }}>
        {list.map((s) => (
          <StoryCard key={s.id} s={s} schoolShort={short} open={opened.has(s.id)} onToggle={() => { if (!opened.has(s.id)) pv.view(school.id, `story:${s.id}`); toggle(s.id); }} go={go}
            reported={reported.has(s.id)} onReport={() => report(s.id)} />
        ))}
      </div>
      {list.length === 0 && <div className="empty" style={{ padding: 28 }}><p>이 조건의 선배 글이 아직 없어요.</p></div>}
    </>
  );
}
