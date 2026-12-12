// 강의별 학습자 의견: 만족도(5점 척도) · 기록지(느낀 점·실천할 내용, 내려받기) · 공개 댓글
import { useEffect, useState } from "react";
import { Card, Empty, Loading, Pager, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, download } from "../../lib/api";
import { dt, rel } from "../../lib/format";

export const SATISFACTION = [[5, "매우 만족"], [4, "만족"], [3, "보통"], [2, "불만족"], [1, "매우 불만족"]];

// 5점 척도 고르기: 매우 만족 5 … 매우 불만족 1
export function ScalePicker({ value, onChange, disabled }) {
  return (
    <div className="scale" role="radiogroup" aria-label="만족도">
      {SATISFACTION.map(([n, label]) => (
        <label key={n} className={`scale-opt ${value === n ? "on" : ""}`}>
          <input type="radio" name="satisfaction" value={n} checked={value === n} disabled={disabled} onChange={() => onChange(n)} />
          <b>{n}</b><span>{label}</span>
        </label>
      ))}
    </div>
  );
}

export function Distribution({ dist, count }) {
  return (
    <div className="dist">
      {SATISFACTION.map(([n, label]) => {
        const v = dist?.[n] || 0;
        return (
          <div key={n} className="dist-row">
            <span className="dist-label">{label} ({n})</span>
            <span className="dist-bar"><i style={{ width: count ? `${(v / count) * 100}%` : 0 }} /></span>
            <span className="dist-n">{v}명</span>
          </div>
        );
      })}
    </div>
  );
}

export function Satisfaction({ courseId, canWrite }) {
  const r = useAsync(() => api.get(`/api/courses/${courseId}/reviews`), [courseId]);
  const mine = r.data?.items.find((x) => x.mine);
  const [score, setScore] = useState(null);
  const [body, setBody] = useState("");
  const [run, busy] = useAction();
  useEffect(() => { if (mine) { setScore(mine.rating); setBody(mine.body || ""); } }, [mine?.id]); // eslint-disable-line
  if (r.loading) return <Loading />;
  const count = r.data.items.length;
  const label = (n) => (SATISFACTION.find(([k]) => k === n) || [])[1];
  return (
    <div className="stack">
      {canWrite && (
        <Card title={mine ? "내 만족도(고칠 수 있습니다)" : "이 강의는 어땠나요?"}>
          <form onSubmit={(e) => { e.preventDefault(); if (!score) return; run(async () => { await api.put(`/api/courses/${courseId}/reviews`, { rating: score, body: body.trim() || null }); r.reload(); }, "만족도를 남겼습니다. 고맙습니다!"); }}>
            <ScalePicker value={score} onChange={setScore} />
            <label className="field" style={{ marginTop: 10 }}><span>한 줄 의견(선택)</span>
              <input className="input" value={body} onChange={(e) => setBody(e.target.value)} maxLength={500} placeholder="좋았던 점이나 아쉬운 점" /></label>
            <button className="btn primary" disabled={!score || busy}>{mine ? "고치기" : "남기기"}</button>
          </form>
        </Card>
      )}
      <Card title={`만족도 ${count}명${r.data.average ? ` · 평균 ${r.data.average}점` : ""}`}>
        {count ? <Distribution dist={r.data.distribution} count={count} /> : <Empty title="아직 응답이 없습니다" />}
        {r.data.items.some((x) => x.body) && (
          <ul className="timeline" style={{ marginTop: 12 }}>
            {r.data.items.filter((x) => x.body).map((x) => <li key={x.id}><time>{label(x.rating)}</time><span>{x.body}</span></li>)}
          </ul>
        )}
      </Card>
    </div>
  );
}

export function Reflection({ courseId, courseTitle }) {
  const r = useAsync(() => api.get(`/api/courses/${courseId}/reflection`), [courseId]);
  const [f, setF] = useState({ impressions: "", action_plan: "" });
  const [run, busy] = useAction();
  useEffect(() => {
    const x = r.data?.reflection;
    if (x) setF({ impressions: x.impressions || "", action_plan: x.action_plan || "" });
  }, [r.data]);
  if (r.loading) return <Loading />;
  const saved = r.data.reflection;
  const can = r.data.can_write;
  return (
    <Card title="학습 기록지" actions={saved && <span className="row">
      <button className="btn sm" onClick={() => run(() => download(`/api/courses/${courseId}/reflection/download?format=pdf`, `학습기록지_${courseTitle}.pdf`))}>PDF로 받기</button>
      <button className="btn sm" onClick={() => run(() => download(`/api/courses/${courseId}/reflection/download?format=txt`, `학습기록지_${courseTitle}.txt`))}>글 파일로 받기</button></span>}>
      <p className="small muted" style={{ marginTop: 0 }}>이 강의를 듣고 느낀 점과 앞으로 실천할 내용을 남기세요. 나와 강의 담당자만 봅니다.
        {saved && ` 마지막 저장 ${dt(saved.updated_at)}`}</p>
      {!can && !saved ? <p className="muted">수강을 시작하면 기록지를 쓸 수 있습니다.</p> : (
        <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api.put(`/api/courses/${courseId}/reflection`, f); r.reload(); }, "기록지를 저장했습니다."); }}>
          <label className="field"><span>느낀 점</span>
            <textarea className="input" rows={5} value={f.impressions} disabled={!can} onChange={(e) => setF({ ...f, impressions: e.target.value })}
              placeholder="새로 알게 된 것, 인상 깊었던 내용" /></label>
          <label className="field"><span>앞으로 실천할 내용</span>
            <textarea className="input" rows={5} value={f.action_plan} disabled={!can} onChange={(e) => setF({ ...f, action_plan: e.target.value })}
              placeholder="업무·생활에서 바로 해 볼 것" /></label>
          {can && <button className="btn primary" disabled={busy || (!f.impressions.trim() && !f.action_plan.trim())}>{saved ? "고쳐서 저장" : "저장"}</button>}
        </form>
      )}
    </Card>
  );
}

export function Comments({ courseId }) {
  const list = usePagedList((q) => api.get(`/api/courses/${courseId}/comments?page=${q.page || 1}&size=20`), {}, [courseId]);
  const [body, setBody] = useState("");
  const [run, busy] = useAction();
  const data = list.data;
  return (
    <Card title={`댓글${data ? ` ${data.total}개` : ""}`}>
      {data?.can_write && (
        <form className="comment-form" onSubmit={(e) => { e.preventDefault(); run(async () => { await api.post(`/api/courses/${courseId}/comments`, { body }); setBody(""); list.reload(); }); }}>
          <textarea className="input" rows={2} value={body} onChange={(e) => setBody(e.target.value)} maxLength={2000} placeholder="강의에 대한 생각을 나눠 보세요(같은 기관 사람에게 공개)" aria-label="댓글" />
          <button className="btn primary" disabled={busy || !body.trim()}>올리기</button>
        </form>
      )}
      {!data ? <Loading /> : data.items.length === 0 ? <Empty title="첫 댓글을 남겨 보세요" /> : (
        <ul className="comment-list">
          {data.items.map((c) => (
            <li key={c.id} className={c.hidden ? "hidden-comment" : ""}>
              <div className="row between"><b>{c.author.name}</b><span className="small muted">{rel(c.created_at)}</span></div>
              <p style={{ whiteSpace: "pre-wrap", margin: "4px 0" }}>{c.body}</p>
              {c.can_delete && <button className="btn ghost sm" onClick={() => run(async () => { await api.del(`/api/course-comments/${c.id}`); list.reload(); }, "지웠습니다.")}>지우기</button>}
            </li>
          ))}
        </ul>
      )}
      {data && <Pager page={list.page} size={20} total={data.total} onPage={list.setPage} />}
    </Card>
  );
}
