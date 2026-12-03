// 설명회 관리 = 우동직 「학교일정등록」의 학교 설명회와 같은 데이터(AdmissionEvent kind=briefing).
// 여기서 등록·고치기·마감·삭제하면 우동직 학교 일정에도 그대로 보인다.
import { useEffect, useRef, useState } from "react";
import { dot, pv, SESSION_STATE } from "../../previewApi";
import Modal from "../Modal";
import { errMsg, okMsg } from "../../toast";
import { absUrl, InlineConfirm, Loading, Msg, toLines } from "./AdminCommon";

const IMAGE_MAX = 5 * 1024 * 1024;
const TARGETS = ["중학생·학부모", "중학생", "학부모", "중학교 교사"];
const EMPTY = {
  title: "", date: "", start: "", end: "", close: "", mode: "offline", target: TARGETS[0], capacity: "",
  place: "", link: "", button_label: "", image: "", image_consent: false, description: "", program: "", exp_depts: [],
};

const formOf = (s) => ({
  title: s.title, date: s.date, start: s.start || "", end: s.end || "", close: s.close || "",
  mode: s.mode || "offline", target: s.target || "", capacity: s.capacity ? String(s.capacity) : "",
  place: s.place || "", link: s.link || "", button_label: s.button_label || "", image: s.image || "",
  image_consent: !!s.image_consent, description: s.description || "", program: (s.program || []).join("\n"),
  exp_depts: [...(s.exp_depts || [])],
});

const when = (s) => `${dot(s.date)}${s.start ? ` ${s.start}${s.end ? `~${s.end}` : ""}` : ""}`;

function StateBadge({ state }) {
  const st = SESSION_STATE[state];
  return st ? <span className={`badge ${st.cls}`}>{st.label}</span> : null;
}

/** 우동직 학교 일정에 어떻게 보이는지 보여 주는 작은 미리보기. */
function UdjSync({ sessions, school }) {
  const up = sessions.filter((s) => s.state !== "past").sort((a, b) => a.date.localeCompare(b.date)).slice(0, 4);
  return (
    <div className="panel">
      <div className="pv-head">
        <h3>우동직 학교 일정 자동 동기화</h3>
        <span className="badge badge-done">연결됨</span>
      </div>
      <ul className="pv-guide">
        <li>여기 설명회는 우동직 「학교일정등록」의 <b>학교 설명회</b>와 같은 데이터예요. 우동직에 따로 올리지 않아도 돼요.</li>
        <li>여기서 <b>등록·고치기·마감·삭제</b>하면 우동직 첫 화면 「학교 일정」과 우리 학교 페이지에 바로 똑같이 바뀌어요.</li>
        <li>우동직 일정을 누른 학생도 이 설명회 신청서로 와요. 신청자 명단은 여기 한곳에 모여요.</li>
        <li>정원이 차거나 마감일이 지나면 우동직 일정에도 마감으로 보여요.</li>
      </ul>
      <span className="label" style={{ display: "block", margin: "12px 0 6px" }}>우동직 「학교 일정」에 이렇게 보여요 (미리보기)</span>
      <div className="pva-udj">
        {up.length === 0 ? (
          <div><span className="pva-small">다가오는 설명회가 없어요.</span></div>
        ) : up.map((s) => (
          <div key={s.id}>
            <span className="d">{s.date.slice(5).replace("-", ".")}</span>
            <div className="grow">
              <b>{school.short_name || school.name}</b> · {s.title}
              <div className="pva-small">
                {s.start || "시간 미정"} · {s.mode === "online" ? "온라인" : s.place || "장소 미정"}
              </div>
            </div>
            {s.capacity ? <StateBadge state={s.state} /> : null}
          </div>
        ))}
      </div>
      <p className="pva-small" style={{ marginTop: 8 }}>우동직 일정에는 다른 학교 일정과 함께 날짜순으로 섞여 보여요.</p>
    </div>
  );
}

function AppsModal({ session, onClose }) {
  const [rows, setRows] = useState(null);
  const [msg, setMsg] = useState(null);
  useEffect(() => {
    pv.sessionApps(session.id).then(setRows).catch((e) => setMsg(errMsg(e.message)));
  }, [session.id]);
  const csv = async () => {
    try { await pv.sessionCsv(session.id); } catch (e) { setMsg(errMsg(e.message)); }
  };
  return (
    <Modal title={`신청자 명단 · ${session.title}`} onClose={onClose} maxWidth={960}>
      <div className="pva-row between" style={{ marginBottom: 10 }}>
        <span className="pva-small">
          {when(session)} · 신청 {session.applicants}건 · {session.people}명{session.capacity ? ` / 정원 ${session.capacity}명` : ""}
        </span>
        <button type="button" className="btn btn-ghost btn-sm" onClick={csv}>엑셀 내려받기</button>
      </div>
      <Msg msg={msg} />
      {!rows ? <Loading /> : rows.length === 0 ? (
        <p className="pva-muted">아직 신청한 사람이 없어요.</p>
      ) : (
        <div className="pva-scroll">
          <table className="table" style={{ minWidth: 820 }}>
            <thead>
              <tr><th>#</th><th>이름</th><th>구분</th><th>학년</th><th>인원</th><th>관심 학과</th><th>이메일</th><th>연락처</th><th>궁금한 점</th><th>신청일</th><th>상태</th></tr>
            </thead>
            <tbody>
              {rows.map((a, i) => (
                <tr key={a.id} style={a.cancelled ? { color: "var(--steel-light)" } : undefined}>
                  <td>{i + 1}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{a.name || (a.purged ? "(지움)" : "-")}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{a.who}{a.guest && <> <span className="badge">비회원</span></>}</td>
                  <td>{a.grade || "-"}</td>
                  <td>{a.people}</td>
                  <td>{a.interest_dept || "-"}</td>
                  <td className="pva-mono">{a.email || "-"}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{a.guest ? (a.phone || "-") : <span className="pva-muted" title="계정 신청자의 휴대폰은 학교에 넘기지 않아요">이메일로 연락</span>}{a.guardian_verified && <> <span className="badge badge-done" title="만 14세 미만 — 보호자가 휴대폰 인증을 마쳤어요">보호자 인증</span></>}</td>
                  <td style={{ maxWidth: 220 }}>{a.question || "-"}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{a.date}</td>
                  <td>{a.cancelled ? <span className="badge">취소</span> : <span className="badge badge-done">신청</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="pva-small" style={{ marginTop: 10 }}>신청자 이름·연락처는 설명회 후 30일 안에 저절로 지워져요.</p>
    </Modal>
  );
}

export default function AdminSessions({ summary, refresh }) {
  const depts = summary.school.depts || [];
  const [list, setList] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [editingId, setEditingId] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [listMsg, setListMsg] = useState(null);
  const [apps, setApps] = useState(null);
  const [confirmDel, setConfirmDel] = useState(null);
  const formRef = useRef(null);

  const load = () => pv.sessions().then(setList).catch((e) => setListMsg(errMsg(e.message)));
  useEffect(() => { load(); }, []);

  if (!list) return <><Msg msg={listMsg} /><Loading /></>;

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const toggleDept = (d) => setForm({
    ...form, exp_depts: form.exp_depts.includes(d) ? form.exp_depts.filter((x) => x !== d) : [...form.exp_depts, d],
  });
  const online = form.mode === "online";

  const pickImage = async (e) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    if (!form.image_consent) return setMsg(errMsg("먼저 촬영·게시 동의를 확인하고 체크해 주세요."));
    if (f.size > IMAGE_MAX) return setMsg(errMsg("이미지는 5MB 이하만 올릴 수 있어요."));
    setUploading(true); setMsg(null);
    try {
      const r = await pv.sessionImage(f, true);
      setForm((x) => ({ ...x, image: r.url }));
    } catch (err) { setMsg(errMsg(err.message)); }
    finally { setUploading(false); }
  };

  const startEdit = (s) => {
    setEditingId(s.id);
    setForm(formOf(s));
    setMsg(null);
    formRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const cancelEdit = () => { setEditingId(null); setForm(EMPTY); setMsg(null); };

  const submit = async () => {
    if (form.title.trim().length < 2) return setMsg(errMsg("설명회 이름을 적어 주세요."));
    if (!form.date) return setMsg(errMsg("날짜를 골라 주세요."));
    const body = {
      title: form.title.trim(), date: form.date, start: form.start, end: form.end, close: form.close || null,
      mode: form.mode, target: form.target, capacity: form.capacity ? parseInt(form.capacity, 10) : null,
      place: online ? "" : form.place, link: form.link.trim(), button_label: form.button_label.trim(),
      image: form.image, image_consent: !!(form.image && form.image_consent),
      description: form.description, program: toLines(form.program), exp_depts: form.exp_depts,
    };
    setBusy(true); setMsg(null);
    try {
      if (editingId) await pv.editSession(editingId, body);
      else await pv.addSession(body);
      setMsg(okMsg(editingId ? "고친 내용을 저장했어요. 우동직 학교 일정에도 바로 바뀌었어요."
        : "설명회를 등록했어요. 중학생 화면과 우동직 학교 일정에 함께 올라갔어요."));
      setEditingId(null);
      setForm(EMPTY);
      load();
      refresh();
    } catch (e) { setMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  const toggleClose = async (s) => {
    setListMsg(null);
    try {
      await pv.closeSession(s.id, !s.is_closed);
      setListMsg(okMsg(s.is_closed ? "신청을 다시 받아요." : "신청을 마감했어요. 우동직 일정에도 마감으로 보여요."));
      load();
      refresh();
    } catch (e) { setListMsg(errMsg(e.message)); }
  };

  const remove = async (s) => {
    setBusy(true); setListMsg(null);
    try {
      const r = await pv.deleteSession(s.id);
      setConfirmDel(null);
      if (editingId === s.id) cancelEdit();
      setListMsg(okMsg(r.notified ? `설명회를 지웠어요. 신청자 ${r.notified}명에게 취소 안내 이메일을 보내요.` : "설명회를 지웠어요."));
      load();
      refresh();
    } catch (e) { setListMsg(errMsg(e.message)); }
    finally { setBusy(false); }
  };

  return (
    <>
      <UdjSync sessions={list} school={summary.school} />

      <div className="panel" ref={formRef}>
        <h3>{editingId ? "설명회 고치기" : "새 설명회 등록"}</h3>
        {editingId && (
          <div className="notice notice-info" style={{ marginBottom: 12 }}>
            날짜·시간·장소·방식·접속 링크를 바꾸면 신청한 분들에게 바뀐 안내 이메일이 가요.
          </div>
        )}
        <div className="pv-form">
          <div className="field">
            <label className="label" htmlFor="pvs-title">설명회 이름</label>
            <input id="pvs-title" className="input" value={form.title} onChange={set("title")} maxLength={120}
              placeholder="예: 2028학년도 2차 입학 설명회" />
          </div>
          <div className="two">
            <div className="field">
              <label className="label" htmlFor="pvs-date">날짜</label>
              <input id="pvs-date" type="date" className="input" value={form.date} onChange={set("date")} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pvs-close">신청 마감일 (선택)</label>
              <input id="pvs-close" type="date" className="input" value={form.close} onChange={set("close")} max={form.date || undefined} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pvs-start">시작 시간</label>
              <input id="pvs-start" type="time" className="input" value={form.start} onChange={set("start")} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pvs-end">끝 시간</label>
              <input id="pvs-end" type="time" className="input" value={form.end} onChange={set("end")} />
            </div>
          </div>
          <div className="three">
            <div className="field">
              <label className="label" htmlFor="pvs-mode">방식</label>
              <select id="pvs-mode" className="select" value={form.mode} onChange={set("mode")}>
                <option value="offline">학교 방문(오프라인)</option>
                <option value="online">온라인</option>
              </select>
            </div>
            <div className="field">
              <label className="label" htmlFor="pvs-target">대상</label>
              <select id="pvs-target" className="select" value={form.target} onChange={set("target")}>
                {(TARGETS.includes(form.target) || !form.target ? TARGETS : [form.target, ...TARGETS]).map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </div>
            <div className="field">
              <label className="label" htmlFor="pvs-cap">정원 (명)</label>
              <input id="pvs-cap" className="input" inputMode="numeric" value={form.capacity} placeholder="비우면 신청 안 받음"
                onChange={(e) => setForm({ ...form, capacity: e.target.value.replace(/[^0-9]/g, "") })} />
            </div>
          </div>
          <p className="pva-small" style={{ marginTop: -4 }}>
            정원을 넣으면 학교 미리보기에서 바로 신청을 받아요. 비워 두면 신청은 받지 않고 일정만 보여요(다른 곳에서 신청받는 경우 아래 링크를 넣어 주세요).
          </p>
          {!online && (
            <div className="field">
              <label className="label" htmlFor="pvs-place">장소</label>
              <input id="pvs-place" className="input" value={form.place} onChange={set("place")} maxLength={200} placeholder="예: 본관 3층 대강당" />
            </div>
          )}
          <div className="two">
            <div className="field">
              <label className="label" htmlFor="pvs-link">{online ? "접속 링크" : "링크 (선택)"}</label>
              <input id="pvs-link" type="url" className="input" value={form.link} onChange={set("link")} maxLength={500}
                placeholder={online ? "https:// (줌·유튜브 라이브 등)" : "https:// (학교 안내문, 신청 페이지 등)"} />
            </div>
            <div className="field">
              <label className="label" htmlFor="pvs-btn">링크 버튼 이름</label>
              <input id="pvs-btn" className="input" value={form.button_label} onChange={set("button_label")} maxLength={30}
                placeholder={online ? "예: 온라인 설명회 접속하기" : "예: 안내문 보기"} />
            </div>
          </div>
          {online && <p className="pva-small" style={{ marginTop: -4 }}>온라인 설명회는 하루 전 안내 이메일에 접속 링크가 함께 가요.</p>}

          <div className="field">
            <span className="label">이미지 (선택) · QR코드, 안내 포스터 등 · 5MB까지</span>
            <label className="pva-check">
              <input type="checkbox" checked={form.image_consent} onChange={(e) => setForm({ ...form, image_consent: e.target.checked })} />
              <span>이미지에 학생 얼굴이 나오면 촬영·게시 동의를 받았어요 (이미지를 올리려면 꼭 체크)</span>
            </label>
            <div className="pva-row">
              <label className="btn btn-ghost btn-sm"
                style={{ cursor: form.image_consent ? "pointer" : "not-allowed", opacity: form.image_consent ? 1 : 0.45 }}>
                {uploading ? "올리는 중…" : form.image ? "이미지 바꾸기" : "이미지 고르기"}
                <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={pickImage}
                  disabled={!form.image_consent || uploading} style={{ display: "none" }} />
              </label>
              {form.image && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setForm({ ...form, image: "" })}>이미지 빼기</button>
              )}
            </div>
            {form.image && <img className="pva-sess-img" src={absUrl(form.image)} alt="올린 설명회 이미지 미리 보기" />}
          </div>

          <div className="field">
            <label className="label" htmlFor="pvs-desc">소개 (선택)</label>
            <textarea id="pvs-desc" className="textarea" value={form.description} onChange={set("description")} maxLength={3000}
              placeholder="어떤 설명회인지, 준비물 등을 적어 주세요." />
          </div>
          <div className="field">
            <label className="label" htmlFor="pvs-prog">프로그램 (한 줄에 하나씩)</label>
            <textarea id="pvs-prog" className="textarea" value={form.program} onChange={set("program")}
              placeholder={"학교 소개 (30분)\n학과 실습 체험 (60분)"} />
          </div>
          {depts.length > 0 && (
            <div className="field">
              <span className="label">체험 학과 (선택)</span>
              <div className="pva-checks">
                {depts.map((d) => (
                  <label className="pva-check" key={d}>
                    <input type="checkbox" checked={form.exp_depts.includes(d)} onChange={() => toggleDept(d)} />
                    <span>{d}</span>
                  </label>
                ))}
              </div>
            </div>
          )}

          <Msg msg={msg} />
          <div className="pva-row end">
            {editingId && <button type="button" className="btn btn-ghost" onClick={cancelEdit}>고치기 취소</button>}
            <button type="button" className="btn btn-signal" onClick={submit} disabled={busy || uploading}>
              {busy ? "저장 중…" : editingId ? "고친 내용 저장" : "등록하기"}
            </button>
          </div>
        </div>
      </div>

      <div className="panel">
        <h3>등록한 설명회 ({list.length})</h3>
        <Msg msg={listMsg} style={{ marginBottom: 12 }} />
        {list.length === 0 ? (
          <p className="pva-muted">아직 등록한 설명회가 없어요.</p>
        ) : (
          <div className="pva-stack">
            {list.map((s) => (
              <div className="pv-sess" key={s.id}>
                <div className="pva-row">
                  {s.capacity ? <StateBadge state={s.state} /> : <span className="badge">{s.state === "past" ? "지난 설명회" : "일정만 안내"}</span>}
                  <b style={{ fontSize: 15 }}>{s.title}</b>
                  {s.state !== "past" && s.d_day >= 0 && <span className="pva-small">D-{s.d_day === 0 ? "day" : s.d_day}</span>}
                </div>
                <dl className="pv-kv" style={{ margin: 0 }}>
                  <dt>일시</dt><dd>{when(s)}</dd>
                  <dt>방식</dt><dd>{s.mode === "online" ? "온라인" : `학교 방문${s.place ? ` · ${s.place}` : ""}`}</dd>
                  {s.target && <><dt>대상</dt><dd>{s.target}</dd></>}
                  <dt>신청</dt>
                  <dd>
                    {s.capacity
                      ? `${s.people}명 / 정원 ${s.capacity}명 (${s.applicants}건)${s.close ? ` · ${dot(s.close)} 마감` : ""}`
                      : "학교 미리보기에서 신청을 받지 않아요"}
                  </dd>
                  {s.exp_depts?.length > 0 && <><dt>체험 학과</dt><dd>{s.exp_depts.join(", ")}</dd></>}
                </dl>
                {s.image && <img className="pva-sess-img" src={absUrl(s.image)} alt={`${s.title} 안내 이미지`} />}
                <div className="pva-row">
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => startEdit(s)}>고치기</button>
                  {s.state !== "past" && s.capacity && (
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleClose(s)}>
                      {s.is_closed ? "신청 다시 받기" : "신청 마감하기"}
                    </button>
                  )}
                  {(s.capacity || s.applicants > 0) && (
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setApps(s)}>
                      신청자 명단 ({s.applicants}건)
                    </button>
                  )}
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirmDel(s.id)}>삭제</button>
                </div>
                {confirmDel === s.id && (
                  <InlineConfirm busy={busy} onCancel={() => setConfirmDel(null)} onOk={() => remove(s)}
                    text={<><b>이 설명회를 지울까요?</b>{" "}
                      {s.applicants > 0 && s.state !== "past" ? `신청자 ${s.applicants}건에게 취소 안내 이메일이 가요. ` : ""}
                      신청자 명단도 함께 지워지고 우동직 학교 일정에서도 빠져요.</>} />
                )}
              </div>
            ))}
          </div>
        )}
        <p className="pva-small" style={{ marginTop: 12 }}>신청자 이름·연락처는 설명회 후 30일 안에 저절로 지워져요.</p>
      </div>

      {apps && <AppsModal session={apps} onClose={() => setApps(null)} />}
    </>
  );
}
