// 최종관리자: 이용권 신청 처리, 이용권·기능 설정(무료 회원 / 이용권 결제 완료 회원)
import { useEffect, useState } from "react";
import { api, fmtFull } from "../api";
import { useAuth } from "../App";
import { Chip, Empty, Loading, PageHead, Stat, Tabs, Text, useLoad, useToast } from "../ui";
import { won } from "./Apply";
import { RegisterSchool } from "./Super";

const STATE_LABEL = { active: ["이용 중", "good"], scheduled: ["시작 전", "yellow"], expired: ["끝남", "warn"], none: ["이용권 없음", ""] };
export function LicenseChip({ state }) {
  const [l, tone] = STATE_LABEL[state] || STATE_LABEL.none;
  return <Chip tone={tone}>{l}</Chip>;
}
const STATUS_TONE = { received: "yellow", contacted: "", paid: "good", done: "good", cancelled: "" };

function ApplicationCard({ a, months, onChange }) {
  const toast = useToast();
  const [note, setNote] = useState(a.admin_note || "");
  const [amount, setAmount] = useState(a.amount || 0);
  const [register, setRegister] = useState(false);
  useEffect(() => { setNote(a.admin_note || ""); setAmount(a.amount || 0); }, [a.id, a.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  async function patch(body, msg) {
    try { onChange(await api.patch(`/super/applications/${a.id}`, body)); if (msg) toast(msg); } catch (ex) { toast(ex.message); }
  }
  async function open() {
    if (!window.confirm(`${a.school?.name || a.school_name}의 이용권을 ${months}개월 열까요? (지금 이용 중이면 끝난 다음 날부터 이어 붙여요)`)) return;
    try { onChange(await api.post(`/super/applications/${a.id}/open`, {})); toast("이용권을 열었어요."); } catch (ex) { toast(ex.message); }
  }
  const closed = a.status === "done" || a.status === "cancelled";
  return (
    <article className="sub">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span className="row"><b>{a.school_name}</b>{a.region ? <span className="small muted">{a.region}</span> : null}
          <Chip tone={STATUS_TONE[a.status]}>{a.status_label}</Chip>
          {a.school ? <LicenseChip state={a.school.state} /> : <Chip>준비해에 없는 학교</Chip>}</span>
        <span className="small muted">{fmtFull(a.created_at)} 신청{a.handled_by ? ` · 처리 ${a.handled_by}` : ""}</span>
      </div>
      <div className="grid2" style={{ gap: 8 }}>
        <div className="small"><b>담당자</b> {a.contact_name} {a.contact_title}<br />
          <b>연락처</b> <a href={`tel:${a.contact_phone}`}>{a.contact_phone}</a>{a.contact_email ? <> · {a.contact_email}</> : null}</div>
        <div className="small"><b>요금제</b> {a.plan_label}{a.students ? ` · ${a.students}명` : ""} · <b>{won(a.amount)}</b><br />
          <b>희망 시작</b> {a.start_wish ? fmtFull(a.start_wish) : "-"}
          {a.school ? <> · <b>지금 이용권</b> {a.school.start ? `${fmtFull(a.school.start)} ~ ${fmtFull(a.school.end)}` : "없음"}</> : null}</div>
      </div>
      {a.memo ? <Text className="txt small">{a.memo}</Text> : null}
      {!closed ? (
        <>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label className="field" htmlFor={`an-${a.id}`} style={{ flex: 1, minWidth: 220 }}>통화·입금 메모
              <input id={`an-${a.id}`} type="text" value={note} onChange={(e) => setNote(e.target.value)} placeholder="예: 11/12 통화, 입금자명 ○○고 / 계산서 요청" /></label>
            <label className="field" htmlFor={`aa-${a.id}`} style={{ width: 160 }}>확정 금액(원)
              <input id={`aa-${a.id}`} type="number" min={0} value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
            <button className="btn sm" type="button" onClick={() => patch({ admin_note: note, amount: Number(amount) }, "메모를 저장했어요.")}>저장</button>
          </div>
          <div className="row">
            {a.status === "received" ? <button className="btn sm" type="button" onClick={() => patch({ status: "contacted", admin_note: note }, "연락함으로 바꿨어요.")}>연락함</button> : null}
            {a.status !== "paid" ? <button className="btn sm" type="button" onClick={() => patch({ status: "paid", admin_note: note, amount: Number(amount) }, "입금 확인으로 바꿨어요.")}>입금 확인</button> : null}
            {a.status === "paid" && a.school ? <button className="btn sm primary" type="button" onClick={open}>이용권 열기({months}개월)</button> : null}
            {a.status === "paid" && !a.school ? <button className="btn sm primary" type="button" onClick={() => setRegister(!register)}>{register ? "학교 등록 닫기" : "학교 등록하고 개통"}</button> : null}
            <button className="btn sm ghost" type="button" onClick={() => window.confirm("이 신청을 취소할까요?") && patch({ status: "cancelled", admin_note: note }, "취소했어요.")}>취소</button>
          </div>
          {register ? (
            <RegisterSchool prefill={a} months={months} onDone={async (school) => {
              setRegister(false);
              if (school) await patch({ school_id: school.id, status: "done" }, "학교를 등록하고 이용권을 열었어요.");
            }} />
          ) : null}
        </>
      ) : a.admin_note ? <div className="small muted">메모: {a.admin_note}</div> : null}
    </article>
  );
}

export function SuperApplications() {
  const { refreshBadges } = useAuth();
  const st = useLoad(() => api.get("/super/applications"), []);
  const cfg = useLoad(() => api.get("/super/license-settings"), []);
  const [tab, setTab] = useState("open");
  const months = cfg.data?.pricing.months || 12;
  return (
    <>
      <PageHead title="이용권 신청" lead="학교가 사이트에서 낸 이용권 신청이에요. 신청서를 보고 담당자에게 전화해 금액과 무통장 입금 계좌를 안내하고, 입금을 확인하면 '이용권 열기'(이미 있는 학교) 또는 '학교 등록하고 개통'(새 학교)으로 마무리해요." />
      <Loading state={st}>{(d) => {
        const list = d.applications;
        const cnt = (s) => list.filter((a) => a.status === s).length;
        const shown = list.filter((a) => (tab === "open" ? !["done", "cancelled"].includes(a.status) : tab === "all" ? true : a.status === tab));
        return (
          <>
            <section className="grid4">
              <Stat k="새 신청" v={cnt("received")} unit="건" /><Stat k="연락함" v={cnt("contacted")} unit="건" />
              <Stat k="입금 확인(개통 전)" v={cnt("paid")} unit="건" /><Stat k="개통 완료" v={cnt("done")} unit="건" />
            </section>
            <Tabs value={tab} onChange={setTab} items={[["open", "처리할 신청"], ["done", "개통 완료"], ["cancelled", "취소"], ["all", "전체"]]} />
            {shown.length ? <div className="form">{shown.map((a) => (
              <ApplicationCard key={a.id} a={a} months={months}
                onChange={(na) => { st.setData({ ...d, applications: list.map((x) => (x.id === na.id ? na : x)) }); refreshBadges(); }} />
            ))}</div> : <Empty>{tab === "open" ? "처리할 신청이 없어요." : "신청이 없어요."}</Empty>}
          </>
        );
      }}</Loading>
    </>
  );
}

export function SuperLicenseSettings() {
  const toast = useToast();
  const st = useLoad(() => api.get("/super/license-settings"), []);
  const [pr, setPr] = useState(null);
  const [ft, setFt] = useState(null);
  useEffect(() => { if (st.data) { setPr(st.data.pricing); setFt(st.data.features); } }, [st.data]);

  async function savePricing(e) {
    e.preventDefault();
    try {
      const d = await api.put("/super/license-settings", { pricing: { ...pr, months: Number(pr.months), flat_price: Number(pr.flat_price),
        per_student_price: Number(pr.per_student_price), min_students: Number(pr.min_students) } });
      st.setData(d); toast("이용권 가격·기간을 저장했어요. 새 신청부터 이 값으로 계산해요.");
    } catch (ex) { toast(ex.message); }
  }
  async function toggle(tier, key) {
    const next = { ...ft, [tier]: { ...ft[tier], [key]: !ft[tier][key] } };
    setFt(next);
    try { st.setData(await api.put("/super/license-settings", { features: { [tier]: { [key]: next[tier][key] } } })); }
    catch (ex) { toast(ex.message); setFt(ft); }
  }

  return (
    <>
      <PageHead title="이용권·기능 설정" lead="이용권 가격과 기간, 그리고 무료 회원과 이용권 결제 완료 회원에게 열어 줄 기능을 정해요. 바꾸면 바로 적용돼요." />
      <Loading state={st}>{(d) => (pr && ft ? (
        <>
          <section className="panel">
            <h2 style={{ marginBottom: 12 }}>이용권 가격·기간</h2>
            <form className="form" onSubmit={savePricing}>
              <div className="grid4">
                <label className="field" htmlFor="lpMonths">이용권 기간(개월)<input id="lpMonths" type="number" min={1} max={60} value={pr.months} onChange={(e) => setPr({ ...pr, months: e.target.value })} /></label>
                <label className="field" htmlFor="lpFlat">학교 정액제(원)<input id="lpFlat" type="number" min={0} step={1000} value={pr.flat_price} onChange={(e) => setPr({ ...pr, flat_price: e.target.value })} /></label>
                <label className="field" htmlFor="lpPer">인원제 1명당(원)<input id="lpPer" type="number" min={0} step={100} value={pr.per_student_price} onChange={(e) => setPr({ ...pr, per_student_price: e.target.value })} /></label>
                <label className="field" htmlFor="lpMin">인원제 최소 인원<input id="lpMin" type="number" min={0} value={pr.min_students} onChange={(e) => setPr({ ...pr, min_students: e.target.value })} /></label>
              </div>
              <div className="row">
                <label className="check" htmlFor="lpFlatOn"><input id="lpFlatOn" type="checkbox" checked={pr.flat_on} onChange={(e) => setPr({ ...pr, flat_on: e.target.checked })} /><span>정액제 신청 받기</span></label>
                <label className="check" htmlFor="lpPerOn"><input id="lpPerOn" type="checkbox" checked={pr.per_student_on} onChange={(e) => setPr({ ...pr, per_student_on: e.target.checked })} /><span>인원제 신청 받기</span></label>
              </div>
              <label className="field" htmlFor="lpNotice">신청 완료 안내 문구<textarea id="lpNotice" value={pr.notice} onChange={(e) => setPr({ ...pr, notice: e.target.value })} /></label>
              <div className="row"><button className="btn primary" type="submit">저장</button>
                <span className="small muted">금액을 0원으로 두면 신청 화면에 '상담 뒤 안내'로 보여요. 이미 받은 신청의 금액은 바뀌지 않아요.</span></div>
            </form>
          </section>
          <section className="panel">
            <div className="panel-head"><h2>회원 등급별 기능</h2>
              <span className="small muted">이용권 결제 완료 회원 = 이용권이 '이용 중'인 학교에 학교 코드로 연결된 학생 · 그 밖의 학생은 무료 회원</span></div>
            <div className="table-wrap"><table>
              <thead><tr><th>기능</th><th style={{ width: 150 }}>무료 회원</th><th style={{ width: 170 }}>이용권 결제 완료 회원</th></tr></thead>
              <tbody>{d.feature_list.map((x) => (
                <tr key={x.key}>
                  <td><b>{x.name}</b><div className="small muted">{x.desc}</div></td>
                  {["free", "paid"].map((tier) => (
                    <td key={tier}>
                      <button type="button" className={"switch" + (ft[tier][x.key] ? " on" : "")} role="switch" aria-checked={ft[tier][x.key]}
                        aria-label={`${x.name} ${tier === "free" ? "무료 회원" : "이용권 회원"}`} onClick={() => toggle(tier, x.key)}>
                        <span />{ft[tier][x.key] ? "켜짐" : "꺼짐"}
                      </button>
                    </td>
                  ))}
                </tr>
              ))}</tbody>
            </table></div>
            <p className="small muted" style={{ margin: "10px 0 0" }}>선생님·최종관리자 화면은 등급과 상관없이 모두 쓸 수 있어요. 공지·게시판·영상·질문은 학교에 연결된 학생에게만 의미가 있어요.
              '우리 기수 게시판'은 무료 회원도 켜면 모든 학교 학생이, 이용권 회원만 켜면 이용권 학교 학생만 써요(아래 공개를 켠 뒤에).</p>
          </section>
          <BoardLaunch />
        </>
      ) : null)}</Loading>
    </>
  );
}

// 우리 기수 게시판 공개 스위치(2026-11-23 사용자 결정): 켜기 전엔 학생·선생님 메뉴에 게시판이 없고 아무도 못 쓴다.
// 미리 볼 사람(메일)만 예외. 누가 쓰는지(무료/이용권)는 위 '회원 등급별 기능'의 우리 기수 게시판 줄.
function BoardLaunch() {
  const toast = useToast();
  const st = useLoad(() => api.get("/super/community/boards"), []);
  const [emails, setEmails] = useState(null);
  const launch = st.data?.launch;
  useEffect(() => { if (launch) setEmails(launch.preview_emails.join(", ")); }, [launch]);
  async function save(body, msg) {
    try {
      const r = await api.put("/super/community/launch", body);
      st.setData({ ...st.data, launch: r });
      toast(msg);
    } catch (e) { toast(e.message); }
  }
  if (!launch) return null;
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>우리 기수 게시판 공개 {launch.visible ? <Chip tone="good">공개 중</Chip> : <Chip tone="warn">공개 전</Chip>}</h2>
        {launch.visible ? (
          <button className="btn sm" type="button" onClick={() => window.confirm("게시판을 다시 숨길까요? 학생·선생님 메뉴에서 사라지고 아무도 쓸 수 없어요.") && save({ visible: false }, "게시판을 숨겼어요.")}>다시 숨기기</button>
        ) : (
          <button className="btn sm primary" type="button" onClick={() => window.confirm("우리 기수 게시판을 공개할까요? 바로 학생·선생님 메뉴에 게시판이 생겨요.") && save({ visible: true }, "게시판을 공개했어요.")}>학생에게 공개하기</button>
        )}
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        {launch.visible ? "학생 메뉴에 '우리 기수 게시판', 선생님 메뉴에 '기수 게시판 관리'가 보여요."
          : "공개 전이에요. 학생·선생님 메뉴에 게시판이 없고 아무도 쓸 수 없어요. 아래에 적은 사람만 미리 써 볼 수 있어요."}
      </p>
      {!launch.visible && emails !== null ? (
        <div className="row" style={{ marginTop: 10 }}>
          <input aria-label="미리 볼 사람 메일" style={{ flex: "1 1 320px" }} value={emails} onChange={(e) => setEmails(e.target.value)}
            placeholder="미리 써 볼 학생·선생님 메일(쉼표로 나눔)" />
          <button className="btn sm" type="button" onClick={() => save({ preview_emails: emails }, "미리 볼 사람을 저장했어요.")}>저장</button>
        </div>
      ) : null}
    </section>
  );
}

