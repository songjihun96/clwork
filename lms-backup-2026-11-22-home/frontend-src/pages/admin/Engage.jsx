// 관리자: 게시판·신고, 1:1 문의, 만족도 조사, 알림(템플릿·자동 규칙·예약 공지·발송 기록).
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BarsChart } from "../../components/charts";
import { Card, DataTable, Empty, FormModal, ListEditor, Loading, Modal, Page, Pager, Status, Tabs, useAction, useAsync, usePagedList } from "../../components/ui";
import { api, download, qs } from "../../lib/api";
import { dt, rel } from "../../lib/format";

export function Boards() {
  const boards = useAsync(() => api.get("/api/boards"), []);
  const reports = useAsync(() => api.get("/api/admin/reports"), []);
  const [form, setForm] = useState(false);
  const [words, setWords] = useState(null);
  const [run] = useAction();
  const mod = (r, action) => run(async () => { await api.post(`/api/admin/moderate/${r.target_type}/${r.target_id}`, { action, reason: r.reason }); reports.reload(); }, "처리했습니다.");
  return (
    <Page title="게시판·신고" actions={<><button className="btn" onClick={() => run(async () => setWords((await api.get("/api/admin/tenant")).settings.community.forbidden_words || []))}>금지어</button>
      <button className="btn primary" onClick={() => setForm(true)}>게시판 추가</button></>}>
      <div className="grid c2">
        <Card title="기관 게시판">{boards.loading ? <Loading /> : <DataTable rows={boards.data.items} columns={[{ key: "name", label: "이름", render: (b) => <Link to={`/boards/${b.id}`}>{b.name}</Link> },
          { key: "kind", label: "종류" }, { key: "write_perm", label: "글쓰기", render: (b) => (b.write_perm ? `권한 ${b.write_perm}` : "모든 회원") }]} />}
          <p className="small muted">강의별 게시판(Q&A·자유)은 강의를 처음 열 때 자동으로 만들어집니다.</p></Card>
        <Card title={`신고 ${reports.data?.items.length || 0}건`}>{reports.loading ? <Loading /> : <DataTable rows={reports.data.items} columns={[
          { key: "t", label: "대상", render: (r) => <span>{r.target_type} · {r.target.text}{r.target.hidden && <span className="badge warn">숨김</span>}</span> },
          { key: "reason", label: "사유" }, { key: "by", label: "신고자", render: (r) => r.reporter.name }, { key: "at", label: "시각", render: (r) => rel(r.created_at) },
          { key: "act", label: "", render: (r) => <span className="row"><button className="btn sm" onClick={() => mod(r, "hide")}>숨김</button><button className="btn sm danger" onClick={() => mod(r, "delete")}>삭제</button>
            <button className="btn sm" onClick={() => mod(r, "dismiss")}>문제없음</button></span> }]} empty="처리할 신고가 없습니다" />}</Card>
      </div>
      {form && <FormModal title="게시판 추가" initial={{ kind: "free", allow_attachments: true }} onClose={() => setForm(false)} onSubmit={async (v) => { await api.post("/api/admin/boards", { ...v, write_perm: v.write_perm || null }); boards.reload(); }}
        fields={[{ name: "key", label: "키(영문)", required: true }, { name: "name", label: "이름", required: true }, { name: "kind", label: "종류", type: "select", placeholder: false, options: [["free", "자유"], ["qna", "질문과 답변"], ["notice", "공지"]] },
          { name: "write_perm", label: "글쓰기 권한(비우면 모든 회원, 예: board.moderate)" }, { name: "allow_attachments", label: "첨부 허용", type: "checkbox" }]} />}
      {words && <FormModal title="금지어" initial={{ words }} onClose={() => setWords(null)} onSubmit={(v) => api.put("/api/admin/tenant/settings", { community: { forbidden_words: v.words || [] } })}
        fields={[{ name: "words", label: "금지어", type: "list", full: true, placeholder: "금지어", addLabel: "금지어 추가" }]} />}
    </Page>
  );
}

export function Inquiries() {
  const nav = useNavigate();
  const list = usePagedList((f) => api.get(`/api/admin/inquiries${qs({ ...f, size: 30 })}`), { status: "", category: "" });
  const [assign, setAssign] = useState(null);
  return (
    <Page title="1:1 문의">
      <div className="toolbar">
        <select className="input" value={list.filters.status} onChange={(e) => list.setFilters({ ...list.filters, status: e.target.value })} aria-label="상태">
          <option value="">모든 상태</option><option value="open">접수</option><option value="assigned">담당 배정</option><option value="answered">답변 완료</option><option value="closed">종료</option></select>
        <select className="input" value={list.filters.category} onChange={(e) => list.setFilters({ ...list.filters, category: e.target.value })} aria-label="유형">
          <option value="">모든 유형</option>{[["general", "일반"], ["course", "강의"], ["technical", "기술"], ["payment", "결제"], ["account", "계정"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
      <DataTable rows={list.data?.items} columns={[{ key: "title", label: "제목", render: (q) => <Link to={`/inquiries/${q.id}`}>{q.title}</Link> }, { key: "category", label: "유형" },
        { key: "user", label: "문의자", render: (q) => q.user.name }, { key: "assignee", label: "담당", render: (q) => q.assignee.id ? q.assignee.name : "-" },
        { key: "status", label: "상태", render: (q) => <Status value={q.status} /> }, { key: "created_at", label: "접수", render: (q) => rel(q.created_at) },
        { key: "act", label: "", render: (q) => <button className="btn sm" onClick={() => setAssign(q)}>담당 지정</button> }]} />
      {list.data && <Pager page={list.page} size={30} total={list.data.total} onPage={list.setPage} />}
      {assign && <AssignInquiry q={assign} onClose={() => { setAssign(null); list.reload(); }} />}
    </Page>
  );
}

function AssignInquiry({ q, onClose }) {
  const [s, setS] = useState("");
  const users = useAsync(() => (s ? api.get(`/api/admin/users${qs({ q: s, size: 10 })}`) : Promise.resolve({ items: [] })), [s]);
  const [run] = useAction();
  return (
    <Modal title="담당자 지정" onClose={onClose}>
      <input className="input" placeholder="이름 검색" value={s} onChange={(e) => setS(e.target.value)} aria-label="담당자 검색" />
      {(users.data?.items || []).map((u) => <div key={u.id} className="row between" style={{ marginTop: 6 }}>{u.name}<button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/inquiries/${q.id}/assign`, { assignee_id: u.id }); onClose(); }, "지정했습니다.")}>지정</button></div>)}
    </Modal>
  );
}

export function Surveys() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/surveys"), []);
  const [form, setForm] = useState(null);
  const [res, setRes] = useState(null);
  const [run] = useAction();
  return (
    <Page title="만족도 조사" actions={<button className="btn primary" onClick={() => setForm({ status: "draft", anonymous: true, questions: [{ id: "q1", type: "scale", text: "전반적으로 만족하셨나요?", scale: 5, required: true }] })}>설문 만들기</button>}>
      {loading ? <Loading /> : <DataTable rows={data.items} columns={[{ key: "title", label: "설문" }, { key: "status", label: "상태", render: (s) => <Status value={s.status} /> },
        { key: "anonymous", label: "익명", render: (s) => (s.anonymous ? "익명" : "실명") }, { key: "responses", label: "응답", num: true },
        { key: "period", label: "기간", render: (s) => `${dt(s.open_at, false)} ~ ${dt(s.close_at, false)}` },
        { key: "act", label: "", render: (s) => <span className="row"><button className="btn sm" onClick={() => setForm(s)}>수정</button>
          <button className="btn sm" onClick={() => run(async () => setRes(await api.get(`/api/admin/surveys/${s.id}/results`)))}>결과</button>
          <button className="btn sm" onClick={() => run(() => download(`/api/admin/surveys/${s.id}/export?fmt=xlsx`, "설문.xlsx"))}>내보내기</button></span> }]} />}
      {form && <SurveyBuilder initial={form} onClose={() => { setForm(null); reload(); }} />}
      {res && <Modal title={`결과 · ${res.survey.title} (응답 ${res.responses})`} wide onClose={() => setRes(null)}>
        {res.questions.map((q) => <div key={q.id} style={{ marginBottom: 16 }}><b>{q.text}</b> <span className="muted small">응답 {q.count}</span>
          {q.options && <BarsChart height={160} data={Object.entries(q.options).map(([k, n]) => ({ k, n }))} x="k" series={[{ key: "n", label: "응답 수" }]} />}
          {q.average != null && <p>평균 {q.average} / {Object.keys(q.distribution).length}</p>}
          {q.texts && <ul>{q.texts.slice(0, 50).map((t, i) => <li key={i}>{t}</li>)}</ul>}</div>)}
      </Modal>}
    </Page>
  );
}

function SurveyBuilder({ initial, onClose }) {
  const [v, setV] = useState(initial);
  const [run, busy] = useAction();
  const qsList = v.questions || [];
  const setQ = (i, patch) => setV({ ...v, questions: qsList.map((q, j) => (j === i ? { ...q, ...patch } : q)) });
  const save = () => run(async () => {
    const body = { ...v, questions: qsList.map((q, i) => ({ ...q, id: q.id || `q${i + 1}` })) };
    if (initial.id) await api.patch(`/api/admin/surveys/${initial.id}`, body); else await api.post("/api/admin/surveys", body);
    onClose();
  }, "저장했습니다.");
  return (
    <Modal title="설문" wide onClose={onClose} footer={<><button className="btn" onClick={onClose}>취소</button><button className="btn primary" disabled={busy} onClick={save}>저장</button></>}>
      <div className="form-grid">
        <label className="field"><span>제목</span><input className="input" value={v.title || ""} onChange={(e) => setV({ ...v, title: e.target.value })} /></label>
        <label className="field"><span>상태</span><select className="input" value={v.status} onChange={(e) => setV({ ...v, status: e.target.value })}><option value="draft">초안</option><option value="open">진행</option><option value="closed">종료</option></select></label>
        <label className="field"><span>시작</span><input className="input" type="date" value={(v.open_at || "").slice(0, 10)} onChange={(e) => setV({ ...v, open_at: e.target.value ? new Date(e.target.value).toISOString() : null })} /></label>
        <label className="field"><span>끝</span><input className="input" type="date" value={(v.close_at || "").slice(0, 10)} onChange={(e) => setV({ ...v, close_at: e.target.value ? new Date(e.target.value + "T23:59").toISOString() : null })} /></label>
        <label className="check full"><input type="checkbox" checked={!!v.anonymous} onChange={(e) => setV({ ...v, anonymous: e.target.checked })} />익명(응답자와 답을 연결하지 않음)</label>
      </div>
      {qsList.map((q, i) => (
        <div key={i} className="card" style={{ padding: 10, marginBottom: 8 }}>
          <div className="row"><select className="input" style={{ width: 120 }} value={q.type} onChange={(e) => setQ(i, { type: e.target.value })} aria-label="유형">
            <option value="scale">척도</option><option value="single">단일 선택</option><option value="multi">복수 선택</option><option value="text">주관식</option></select>
            <input className="input" style={{ flex: 1 }} value={q.text} onChange={(e) => setQ(i, { text: e.target.value })} aria-label="문항" />
            <label className="check small"><input type="checkbox" checked={q.required !== false} onChange={(e) => setQ(i, { required: e.target.checked })} />필수</label>
            <button className="btn ghost sm" onClick={() => setV({ ...v, questions: qsList.filter((_, j) => j !== i) })} aria-label="문항 삭제">✕</button></div>
          {["single", "multi"].includes(q.type) && <div style={{ marginTop: 6 }}><ListEditor value={q.options} onChange={(o) => setQ(i, { options: o })} placeholder="보기" addLabel="보기 추가" label="보기" /></div>}
        </div>))}
      <button className="btn sm" onClick={() => setV({ ...v, questions: [...qsList, { id: `q${qsList.length + 1}`, type: "single", text: "", options: [], required: true }] })}>문항 추가</button>
    </Modal>
  );
}

const TRIGGERS = { due_before: "마감 n일 전(미완료자)", not_started: "배정 후 n일째 미시작", inactive_days: "n일 이상 학습 없음", completed: "수강 완료", entitlement_expiring: "이용권 만료 n일 전" };

export function Notifications() {
  const [tab, setTab] = useState("rules");
  return (
    <Page title="알림">
      <Tabs value={tab} onChange={setTab} tabs={[["rules", "자동 알림"], ["announce", "공지 발송"], ["templates", "템플릿"], ["log", "발송 기록"], ["channels", "채널 상태"]]} />
      {tab === "rules" && <Rules />}
      {tab === "announce" && <Announcements />}
      {tab === "templates" && <Templates />}
      {tab === "log" && <Deliveries />}
      {tab === "channels" && <Channels />}
    </Page>
  );
}

function Rules() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/notification-rules"), []);
  const curs = useAsync(() => api.get("/api/admin/curricula?size=200"), []);
  const [form, setForm] = useState(null);
  const [run] = useAction();
  if (loading) return <Loading />;
  return (
    <Card title="자동 알림 규칙" actions={<button className="btn primary sm" onClick={() => setForm({ trigger: "due_before", days: 7, channels: ["inapp", "email"], enabled: true })}>규칙 추가</button>}>
      <DataTable rows={data.items} columns={[{ key: "name", label: "이름" }, { key: "trigger", label: "조건", render: (r) => TRIGGERS[r.trigger].replace("n", r.days) },
        { key: "channels", label: "채널", render: (r) => r.channels.join(", ") }, { key: "enabled", label: "사용", render: (r) => (r.enabled ? "켬" : "끔") },
        { key: "last_run_at", label: "마지막 실행", render: (r) => rel(r.last_run_at) },
        { key: "act", label: "", render: (r) => <span className="row"><button className="btn sm" onClick={() => run(async () => { const x = await api.post(`/api/admin/notification-rules/${r.id}/run`); reload(); return x; }, "지금 실행했습니다. 같은 안내는 다시 보내지 않습니다.")}>지금 실행</button>
          <button className="btn sm" onClick={() => setForm(r)}>수정</button><button className="btn sm danger" onClick={() => run(async () => { await api.del(`/api/admin/notification-rules/${r.id}`); reload(); })}>삭제</button></span> }]} empty="규칙이 없습니다" />
      <p className="small muted">스케줄러가 15분마다 조건을 확인합니다. 같은 수강·같은 기준일의 안내는 한 번만 보냅니다(중복 발송 방지).</p>
      {form && <FormModal title="자동 알림 규칙" initial={form} onClose={() => setForm(null)}
        onSubmit={async (v) => { const body = { name: v.name, trigger: v.trigger, days: v.days, curriculum_id: v.curriculum_id || null, channels: v.channels, template_key: v.template_key || null, enabled: !!v.enabled };
          if (form.id) await api.patch(`/api/admin/notification-rules/${form.id}`, body); else await api.post("/api/admin/notification-rules", body); reload(); }}
        fields={[{ name: "name", label: "이름", required: true }, { name: "trigger", label: "조건", type: "select", placeholder: false, options: Object.entries(TRIGGERS) },
          { name: "days", label: "n(일)", type: "number" }, { name: "curriculum_id", label: "대상 교육과정(비우면 전체)", type: "select", number: true, options: (curs.data?.items || []).map((c) => [c.id, c.title]) },
          { name: "channels", label: "보낼 곳", type: "list", full: true, choices: [["inapp", "앱 안 알림"], ["email", "이메일"], ["sms", "문자"], ["kakao", "알림톡"], ["push", "푸시"]] }, { name: "template_key", label: "템플릿 키(비우면 기본)" }, { name: "enabled", label: "사용", type: "checkbox" }]} />}
    </Card>
  );
}

function Announcements() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/announcements"), []);
  const depts = useAsync(() => api.get("/api/admin/departments"), []);
  const curs = useAsync(() => api.get("/api/admin/curricula?size=200"), []);
  const [form, setForm] = useState(null);
  const [run] = useAction();
  if (loading) return <Loading />;
  return (
    <Card title="공지 발송(예약·반복)" actions={<button className="btn primary sm" onClick={() => setForm({ channels: ["inapp"], target: "all" })}>새 공지</button>}>
      <DataTable rows={data.items} columns={[{ key: "title", label: "제목" }, { key: "channels", label: "채널", render: (a) => a.channels.join(", ") },
        { key: "send_at", label: "다음 발송", render: (a) => dt(a.send_at) }, { key: "repeat_days", label: "반복", render: (a) => (a.repeat_days ? `${a.repeat_days}일마다` : "-") },
        { key: "runs", label: "보낸 횟수", num: true }, { key: "status", label: "상태", render: (a) => <Status value={a.status} /> },
        { key: "act", label: "", render: (a) => a.status === "scheduled" && <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/announcements/${a.id}/cancel`); reload(); })}>취소</button> }]} empty="보낸 공지가 없습니다" />
      {form && <FormModal title="공지 발송" initial={form} onClose={() => setForm(null)}
        onSubmit={async (v) => { const audience = v.target === "all" ? { all: true } : v.target === "dept" ? { department_ids: [v.department_id] } : { curriculum_id: v.curriculum_id };
          await api.post("/api/admin/announcements", { title: v.title, body: v.body, channels: v.channels, audience, send_at: v.send_at || null, repeat_days: v.repeat_days || null, repeat_until: v.repeat_until || null }); reload(); }}
        fields={[{ name: "title", label: "제목", required: true, full: true }, { name: "body", label: "내용", type: "textarea", required: true, full: true },
          { name: "target", label: "대상", type: "select", placeholder: false, options: [["all", "기관 전체"], ["dept", "부서"], ["cur", "교육과정 수강자"]] },
          { name: "department_id", label: "부서", type: "select", number: true, show: (v) => v.target === "dept", options: (depts.data?.items || []).map((d) => [d.id, d.name]) },
          { name: "curriculum_id", label: "교육과정", type: "select", number: true, show: (v) => v.target === "cur", options: (curs.data?.items || []).map((c) => [c.id, c.title]) },
          { name: "channels", label: "보낼 곳", type: "list", full: true, choices: [["inapp", "앱 안 알림"], ["email", "이메일"], ["sms", "문자"], ["kakao", "알림톡"], ["push", "푸시"]] }, { name: "send_at", label: "예약 시각(비우면 지금)", type: "datetime" },
          { name: "repeat_days", label: "반복(일마다)", type: "number" }, { name: "repeat_until", label: "반복 끝", type: "datetime" }]} />}
    </Card>
  );
}

function Templates() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/notification-templates"), []);
  const [form, setForm] = useState(null);
  if (loading) return <Loading />;
  return (
    <Card title="알림 문구" actions={<button className="btn primary sm" onClick={() => setForm({ channel: "inapp" })}>템플릿 추가</button>}>
      <p className="small muted">치환: {"{{name}} {{title}} {{due}} {{days}} {{progress}} {{site}}"}. 기관 템플릿이 없으면 기본 문구를 씁니다. 알림톡은 카카오 승인 템플릿 코드가 필요합니다.</p>
      <DataTable rows={data.items} columns={[{ key: "key", label: "키" }, { key: "channel", label: "채널" }, { key: "subject", label: "제목" }, { key: "act", label: "", render: (t) => <button className="btn sm" onClick={() => setForm(t)}>수정</button> }]} empty="기관 템플릿이 없습니다(기본 문구 사용 중)" />
      <details style={{ marginTop: 10 }}><summary>기본 문구 보기</summary><ul className="small">{Object.entries(data.defaults).map(([k, v]) => <li key={k}><b>{k}</b>: {v.subject} — {v.body}</li>)}</ul></details>
      {form && <FormModal title="템플릿" initial={form} onClose={() => setForm(null)} onSubmit={async (v) => { await api.put("/api/admin/notification-templates", v); reload(); }}
        fields={[{ name: "key", label: "키", type: "select", options: Object.keys(data.defaults), required: true }, { name: "channel", label: "채널", type: "select", placeholder: false, options: ["inapp", "email", "sms", "kakao", "push"] },
          { name: "subject", label: "제목", full: true }, { name: "body", label: "내용", type: "textarea", required: true, full: true }, { name: "kakao_template_code", label: "알림톡 템플릿 코드" }]} />}
    </Card>
  );
}

function Deliveries() {
  const list = usePagedList((f) => api.get(`/api/admin/notification-deliveries${qs({ ...f, size: 50 })}`), { status: "", channel: "" });
  const [run] = useAction();
  return (
    <Card title="발송 기록" actions={list.data && <span className="small muted">{Object.entries(list.data.summary).map(([k, n]) => `${k} ${n}`).join(" · ")}</span>}>
      <div className="toolbar">
        <select className="input" value={list.filters.status} onChange={(e) => list.setFilters({ ...list.filters, status: e.target.value })} aria-label="상태"><option value="">모든 상태</option>{["queued", "sent", "failed", "skipped"].map((s) => <option key={s} value={s}>{s}</option>)}</select>
        <select className="input" value={list.filters.channel} onChange={(e) => list.setFilters({ ...list.filters, channel: e.target.value })} aria-label="채널"><option value="">모든 채널</option>{["inapp", "email", "sms", "kakao", "push"].map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
      <DataTable rows={list.data?.items} columns={[{ key: "created_at", label: "생성", render: (d) => dt(d.created_at) }, { key: "channel", label: "채널" }, { key: "template_key", label: "종류" },
        { key: "to_address", label: "받는 곳", render: (d) => d.to_address || "-" }, { key: "status", label: "상태", render: (d) => <Status value={d.status} /> }, { key: "attempts", label: "시도", num: true },
        { key: "error", label: "실패 사유", render: (d) => <span className="small">{d.error}</span> },
        { key: "act", label: "", render: (d) => d.status !== "sent" && <button className="btn sm" onClick={() => run(async () => { await api.post(`/api/admin/notification-deliveries/${d.id}/resend`); list.reload(); }, "다시 보냅니다.")}>재발송</button> }]} />
      {list.data && <Pager page={list.page} size={50} total={list.data.total} onPage={list.setPage} />}
    </Card>
  );
}

function Channels() {
  const { data, loading } = useAsync(() => api.get("/api/admin/notifications/channels"), []);
  if (loading) return <Loading />;
  const names = { inapp: "웹 알림함", email: "이메일", sms: "문자", kakao: "카카오 알림톡", push: "웹 푸시" };
  return <Card><DataTable rows={Object.entries(data).map(([k, v]) => ({ id: k, ...v }))} columns={[{ key: "id", label: "채널", render: (r) => names[r.id] },
    { key: "ready", label: "상태", render: (r) => (r.ready ? <span className="badge good">✓ 연결됨</span> : <span className="badge warn">! 연결 대기</span>) }, { key: "reason", label: "필요한 것", render: (r) => r.reason || "-" }]} /></Card>;
}
