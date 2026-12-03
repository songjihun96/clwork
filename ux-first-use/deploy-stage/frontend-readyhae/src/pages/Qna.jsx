// 학교에 질문하기(학생) + 질문 카드(학생·선생님 공용)
import { useState } from "react";
import { api, fmtDate } from "../api";
import { useAuth } from "../App";
import { can, NeedLicense } from "./Connect";
import { Chip, Empty, Icon, Loading, PageHead, Tabs, Text, useLoad, useToast } from "../ui";
import { HELP } from "../guide/content";

export function QaCard({ q, admin, onAnswer, onDelete }) {
  const [ans, setAns] = useState(q.answer || "");
  const where = q.kind === "school" ? "학교 질문" : `${q.major} 질문`;
  return (
    <article className="qa">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span className="row"><Chip>{where}</Chip>{q.answer ? <Chip tone="good">답변 완료</Chip> : <Chip tone="warn">답변 대기</Chip>}</span>
        <span className="small muted">{admin && q.student ? `${q.student.name} · ${q.student.major} · ` : ""}{fmtDate(q.created_at)}</span>
      </div>
      <div className="q-title">{q.title}</div>
      <Text className="q-body">{q.body}</Text>
      {q.answer ? <div className="answer"><b>학교 답변 · {fmtDate(q.answered_at)}{q.answered_by ? ` · ${q.answered_by} 선생님` : ""}</b><Text>{q.answer}</Text></div> : null}
      {admin ? (
        <form className="form" onSubmit={(e) => { e.preventDefault(); onAnswer(q, ans); }}>
          <label className="field" htmlFor={`ans-${q.id}`}>{q.answer ? "답변 고치기" : "답변 쓰기"}
            <textarea id={`ans-${q.id}`} required placeholder="학생에게 보낼 답변" value={ans} onChange={(e) => setAns(e.target.value)} />
          </label>
          <div className="row"><button className="btn primary sm" type="submit">{q.answer ? "답변 수정" : "답변 등록"}</button></div>
        </form>
      ) : !q.answer && onDelete ? (
        <div className="row"><button className="btn sm ghost" type="button" onClick={() => onDelete(q)}>질문 지우기</button></div>
      ) : null}
    </article>
  );
}

export default function Qna() {
  const { user } = useAuth();
  const toast = useToast();
  const [kind, setKind] = useState("school");
  const [f, setF] = useState({ title: "", body: "" });
  const st = useLoad(() => api.get("/questions"), []);
  const closed = !!user.school && !user.school.open;

  async function ask(e) {
    e.preventDefault();
    if (!f.title.trim() || !f.body.trim()) return toast("제목과 내용을 적어 주세요.");
    try {
      st.setData(await api.post("/questions", { kind, major_id: user.major?.id, ...f }));
      setF({ title: "", body: "" });
      toast("질문을 올렸어요. 답변이 달리면 여기에서 볼 수 있어요.");
    } catch (ex) { toast(ex.message); }
  }
  async function del(q) {
    if (!window.confirm("이 질문을 지울까요?")) return;
    try { st.setData(await api.del(`/questions/${q.id}`)); } catch (ex) { toast(ex.message); }
  }

  return (
    <>
      <PageHead title="학교에 질문하기" lead="궁금한 점을 학교나 학과 선생님께 물어보세요." help={HELP.qna} />
      {!user.connected || !can(user, "qna") ? <NeedLicense what="학교에 질문하기" /> : <section className="panel">
        <Tabs value={kind} onChange={setKind} items={[["school", "학교에 질문"], ["major", `${user.major?.name || "학과"}에 질문`]]} />
        <form className="form" onSubmit={ask}>
          <label className="field" htmlFor="qTitle">제목
            <input type="text" id="qTitle" required maxLength={60} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })}
              placeholder={kind === "school" ? "예: 통학버스가 있나요?" : "예: 실습복은 따로 사야 하나요?"} disabled={closed} />
          </label>
          <label className="field" htmlFor="qBody">내용
            <textarea id="qBody" required value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} placeholder="자세히 적어 주면 더 정확하게 답할 수 있어요" disabled={closed} />
          </label>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="private"><Icon name="lock" size={14} />내 질문과 답변은 나와 학교 선생님만 볼 수 있어요.</span>
            <button className="btn primary" type="submit" disabled={closed}>질문 올리기</button>
          </div>
        </form>
      </section>}
      {can(user, "qna") && user.connected ? <Loading state={st}>{(d) => {
        const mine = d.questions.filter((q) => q.kind === kind);
        return (
          <section className="panel">
            <div className="panel-head"><h2>내 질문</h2><Chip>{mine.length}건</Chip></div>
            {mine.length ? <div className="form">{mine.map((q) => <QaCard key={q.id + (q.answered_at || "")} q={q} onDelete={del} />)}</div> : <Empty>아직 올린 질문이 없어요.</Empty>}
          </section>
        );
      }}</Loading> : null}
    </>
  );
}
