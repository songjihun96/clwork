import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { OUT_COLORS, OUT_LABELS, SESSION_STATE, dot, pctOf, pv } from "../../previewApi";
import { DormBadge } from "../SchoolCard";
import { EventDetailModal, eventTimeLine, groupEvents } from "../SchoolDetailView";
import { ddayClass, ddayText } from "../../dday";

const pctText = (v) => (v == null ? "소수" : `${v}%`);

export function OutBar({ n, total }) {
  const pc = pctOf(n, total);
  const rest = pc.some((v) => v == null) ? Math.max(0, 100 - pc.reduce((a, v) => a + (v || 0), 0)) : 0;
  return (
    <div className="pv-bar" role="img" aria-label={pc.map((v, i) => `${OUT_LABELS[i]} ${pctText(v)}`).join(", ")}>
      {pc.map((v, i) => v > 0 && <span key={i} style={{ width: `${v}%`, background: OUT_COLORS[i] }} title={`${OUT_LABELS[i]} ${v}%`} />)}
      {rest > 0 && <span style={{ width: `${rest}%`, background: "var(--line)" }} title="소수 인원(숫자를 밝히지 않아요)" />}
    </div>
  );
}

export function OutLegend({ n, total }) {
  const pc = pctOf(n, total);
  return (
    <div className="pv-legend">
      {pc.map((v, i) => (
        <span key={i}><i style={{ background: OUT_COLORS[i] }} />{OUT_LABELS[i]} {pctText(v)}{" "}
          {v != null && <span style={{ color: "var(--steel-light)" }}>({n[i]}명)</span>}</span>
      ))}
      {pc.some((v) => v == null) && <span className="pv-sub">소수: 인원이 적어 숫자를 밝히지 않아요</span>}
    </div>
  );
}

/** 학교 정보(첫 화면). 박스 순서 고정·폭 같게(대표 결정):
 *  ① 기본 정보 + 위치 및 연락처 ② 졸업 후 진로 ③ 학과 ④ 선배 이야기 ⑤ 학교설명회 ⑥ 언론에 보도된 우리학교.
 *  그 아래는 우동직 학교 페이지에 원래 있던 칸(학교 소개·실습 시설·참가 행사·인터뷰). */
/** 플랜에 켜진 칸인데 학교가 아직 입력하지 않았을 때(2026-12-03 사용자 "준비 중으로 보이기"). */
export const PREP = {
  career: { title: "졸업 후 진로", body: "졸업생이 어디로 취업·진학했는지 학교에서 정리하고 있어요. 준비되면 학교 전체와 학과별 비율로 보여 드려요." },
  story: { title: "선배 이야기", body: "이 학교에 다니는 재학생과 졸업한 선배들의 이야기를 준비하고 있어요. 올라오면 여기에서 읽을 수 있어요." },
  video: { title: "우리학교 영상", body: "학교와 학과를 소개하는 영상을 준비하고 있어요." },
  session: { title: "학교설명회", body: "학교설명회 일정을 준비하고 있어요. 일정이 정해지면 여기에서 바로 신청할 수 있어요." },
  lib: { title: "자료실", body: "입학 안내 자료와 학과 소개 자료를 준비하고 있어요." },
  test: { title: "학과 찾기 테스트", body: "이 학교 학과에 맞춘 테스트를 준비하고 있어요. 준비되면 몇 가지 질문에 답하고 나와 잘 맞는 학과를 찾아볼 수 있어요." },
  notice: { title: "학교 공지사항", body: "아직 올라온 공지가 없어요. 학교가 공지를 올리면 여기에서 볼 수 있어요." },
};

export function Preparing({ title, body, go, compact = false }) {
  return (
    <div className="panel pv-prep">
      <div className="pv-row" style={{ gap: 8, alignItems: "center" }}>
        <h3 style={{ margin: 0 }}>{title}</h3>
        <span className="pv-prep-badge">준비 중</span>
      </div>
      <p>{body}</p>
      {!compact && (
        <div className="pv-row">
          <span className="pv-sub">먼저 궁금한 점이 있으면 학교에 물어보세요.</span>
          <button className="btn btn-ghost btn-sm" onClick={() => go("qa")}>학교·학과에 문의하기</button>
        </div>
      )}
    </div>
  );
}

export default function PublicInfo({ school, b, go, focus }) {
  const { user } = useAuth();
  const [openDept, setOpenDept] = useState(focus.dept || null);
  const [interviews, setInterviews] = useState([]);
  const [event, setEvent] = useState(null);

  // 학과별 관심도(명세서 1-2장 ⑤): 학과 상세를 연 사람(같은 사람 하루 1번)
  useEffect(() => { if (openDept) pv.view(school.id, `dept:${openDept}`); }, [openDept, school.id]);
  useEffect(() => { if (focus.dept) { setOpenDept(focus.dept); setTimeout(() => document.getElementById("pv-dept-detail")?.scrollIntoView({ behavior: "smooth", block: "center" }), 80); } }, [focus]);
  useEffect(() => { api.interviews(school.id).then((d) => setInterviews(d.items || [])).catch(() => {}); }, [school.id]);

  // 학교 일정 목록에서 ?event=12 로 들어오면 그 설명회·행사를 바로 띄운다(우동직 예전 동작 유지).
  useEffect(() => {
    const wanted = Number(new URLSearchParams(window.location.search).get("event"));
    const target = wanted ? (school.events || []).find((e) => e.id === wanted) : null;
    if (!target) return;
    if (target.kind === "briefing" && target.apply_enabled && b.f.session) go("session", { session: target.id });
    else setEvent(target);
  }, [school.id]);   // eslint-disable-line react-hooks/exhaustive-deps

  const stories = b.stories.slice(0, 3);
  const upcoming = b.sessions.filter((s) => s.state !== "past").slice(0, 3);
  const od = b.depts.find((d) => d.name === openDept);
  const others = (school.events || []).filter((e) => (e.kind || "") === "admission" && e.d_day >= -1);

  return (
    <>
      {/* ① 기본 정보 + 위치 및 연락처 — 우동직 학교 페이지와 같은 값 */}
      <div className="pv-grid2">
        <div className="panel">
          <h3>기본 정보</h3>
          <div className="kv-grid">
            <div><span className="label">남녀공학</span><dd>{school.coed || "—"}</dd></div>
            <div><span className="label">설립</span><dd>{school.foundation || "—"}{school.established_year ? ` · ${school.established_year}년` : ""}</dd></div>
            {school.student_count != null && <div><span className="label">재학생</span><dd>{school.student_count.toLocaleString()}명</dd></div>}
            <div><span className="label">기숙사</span><dd><DormBadge value={school.dormitory} /></dd></div>
            <div><span className="label">학교 유형</span><dd>{school.category}</dd></div>
            {school.employment_rate != null && <div><span className="label">졸업생 취업률</span><dd>{school.employment_rate}%</dd></div>}
          </div>
          {b.depts.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <span className="label">개설 학과</span>
              <div className="pv-chips" style={{ marginTop: 6 }}>
                {b.depts.map((d) => <button key={d.name} className="pv-chip" onClick={() => setOpenDept(d.name)}>{d.name}</button>)}
              </div>
            </div>
          )}
        </div>
        <div className="panel">
          <h3>위치 및 연락처</h3>
          <div className="contact-list">
            <div className="contact-row"><span className="msi icon">location_on</span><div><span className="label">주소</span><div style={{ fontSize: 14, marginTop: 2 }}>{school.address}</div></div></div>
            <div className="contact-row"><span className="msi icon">call</span><div><span className="label">전화번호</span><div style={{ fontSize: 14, marginTop: 2 }}>{school.phone || "—"}</div></div></div>
            {school.website && (
              <div className="contact-row"><span className="msi icon">language</span><div><span className="label">홈페이지</span>
                <a href={school.website} target="_blank" rel="noreferrer" style={{ display: "block", fontSize: 14, marginTop: 2 }}>{school.website.replace(/^https?:\/\//, "")}</a></div></div>
            )}
          </div>
          <button className="btn btn-signal" style={{ width: "100%", justifyContent: "center", display: "flex", gap: 8 }} onClick={() => go("qa")}>
            <span className="msi" style={{ fontSize: 18 }}>forum</span> 입학 상담 · 문의하기
          </button>
        </div>
      </div>

      {/* ② 졸업 후 진로 — 플랜에 있는데 입력 전이면 '준비 중' */}
      {!b.career && b.f.career && <Preparing {...PREP.career} go={go} compact />}
      {b.career && (
        <div className="panel">
          <div className="pv-head">
            <h3>졸업 후 진로 <em>({b.career.year}년 졸업생 {b.career.total}명 기준)</em></h3>
            {school.has_admission_info && (
              <Link className="btn btn-ghost btn-sm" to={`/schools/${school.id}/admission`} state={{ from: "school" }}>자세한 취업·진학 정보</Link>
            )}
          </div>
          <div className="pv-row" style={{ gap: 8, alignItems: "baseline" }}><b>학교 전체</b><span className="pv-sub">졸업생 {b.career.total}명</span></div>
          <OutBar n={b.career.n} total={b.career.total} />
          <OutLegend n={b.career.n} total={b.career.total} />
          {b.career.depts.length > 0 && (
            <>
              <div className="label" style={{ marginTop: 14 }}>학과별</div>
              <div className="pv-cgrid">
                {b.career.depts.map((d) => (
                  <button key={d.name} className="pv-crow" onClick={() => setOpenDept(d.name)}>
                    <span className="pv-row" style={{ justifyContent: "space-between" }}><b>{d.name}</b><span className="pv-sub">{d.total}명</span></span>
                    <OutBar n={d.n} total={d.total} />
                    <span style={{ fontSize: 12.5, color: "var(--steel)" }}>{pctOf(d.n, d.total).map((v, i) => <Fragment key={i}>{i > 0 && " · "}<span style={{ whiteSpace: "nowrap" }}>{OUT_LABELS[i]} {pctText(v)}</span></Fragment>)}</span>
                  </button>
                ))}
              </div>
            </>
          )}
          <p className="pv-note">학교가 직접 입력한 인원이에요. 비율(%)은 인원으로 자동 계산했어요.</p>
        </div>
      )}

      {/* ③ 학과 */}
      {b.depts.length > 0 && (
        <div className="panel">
          <div className="pv-head"><h3>학과 {b.depts.length}개</h3>{deptHint(b) && <span className="pv-sub">{deptHint(b)}</span>}</div>
          <div className="pv-deptpick">
            {b.depts.map((d) => (
              <button key={d.name} className="pv-dp" aria-expanded={openDept === d.name}
                onClick={() => setOpenDept(openDept === d.name ? null : d.name)}>
                {d.code && <span className="pv-code">{d.code}</span>}
                <b>{d.name}</b>
                {d.one_line && <span className="pv-sub">{d.one_line}</span>}
              </button>
            ))}
          </div>
          {od && <DeptDetail d={od} b={b} go={go} onClose={() => setOpenDept(null)} />}
        </div>
      )}

      {/* ④ 선배 이야기 3줄 */}
      {stories.length > 0 && (
        <div className="panel">
          <div className="pv-head"><h3>선배 이야기</h3><button className="btn btn-ghost btn-sm" onClick={() => go("story")}>전체 보기</button></div>
          {stories.map((s) => (
            <button key={s.id} className="pv-line" onClick={() => go("story", { story: s.id })}>
              <span className={`badge ${s.grade === "grad" ? "badge-cat" : "badge-done"}`}>{s.grade === "grad" ? "졸업생" : "재학생"}</span>
              <b>{s.before} → {s.after}</b>
              <span className="pv-sub">{s.department}</span>
            </button>
          ))}
        </div>
      )}

      {/* ⑤ 학교설명회(다가오는 3개) — 우동직 학교 일정과 같은 데이터 */}
      {upcoming.length > 0 && (
        <div className="panel" id="school-briefing">
          <div className="pv-head"><h3>학교설명회</h3><button className="btn btn-ghost btn-sm" onClick={() => go("session")}>전체 일정 보기</button></div>
          {upcoming.map((s) => {
            const st = SESSION_STATE[s.state];
            const canApply = b.f.session && s.apply_enabled && s.state === "open";
            return (
              <div key={s.id} className="pv-line" style={{ cursor: "default" }}>
                <span className={ddayClass(s.d_day)}>{ddayText(s.d_day)}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{s.title}</div>
                  <div className="pv-sub">{dot(s.date)} {s.start}{s.end ? `~${s.end}` : ""} · {s.mode === "online" ? "온라인" : (s.place || "장소 미정")}{s.target ? ` · ${s.target}` : ""}</div>
                </div>
                {s.apply_enabled && <span className={`badge ${st.cls}`}>{st.label}</span>}
                {canApply ? (
                  <button className="btn btn-signal btn-sm" onClick={() => go("session", { session: s.id, apply: true })}>신청하기</button>
                ) : (
                  <button className="btn btn-ghost btn-sm" onClick={() => go("session", { session: s.id })}>자세히</button>
                )}
              </div>
            );
          })}
          <p className="pv-note">이 설명회는 우리동네 직업계고 「학교 일정」에도 똑같이 올라가 있어요.</p>
        </div>
      )}

      {/* ⑥ 언론에 보도된 우리학교 — 기사 0건이면 숨김 */}
      {b.press_count > 0 && <PressBox school={school} />}

      {/* ── 우동직 학교 페이지에 원래 있던 칸 ── */}
      {school.intro && <div className="panel"><h3>학교 소개</h3><p className="prose">{school.intro}</p></div>}
      {school.facilities && <div className="panel"><h3>실습 시설</h3><p className="prose">{school.facilities}</p></div>}
      {school.admission_info && <div className="panel"><h3>학교 상세 안내</h3><p className="prose">{school.admission_info}</p></div>}
      {others.length > 0 && (
        <div className="panel" id="school-admission">
          <h3>참가 행사</h3>
          {groupEvents(others).map((g) => g.items.map((e) => (
            <button key={e.id} className="event-row" style={{ width: "100%", textAlign: "left", border: "none", background: "none", cursor: "pointer", padding: "11px 0" }}
              onClick={() => setEvent(e)}>
              <span className={ddayClass(e.d_day)}>{ddayText(e.d_day)}</span>
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{e.title}</div>
                <div style={{ fontSize: 12.5, color: "var(--steel)" }}>{eventTimeLine(e)}</div>
              </div>
            </button>
          )))}
        </div>
      )}
      {interviews.length > 0 && (
        <div className="panel">
          <h3>학교 홍보 인터뷰</h3>
          <div style={{ display: "grid", gap: 8 }}>
            {interviews.map((it) => (
              <Link key={it.id} className="iv-row" to={`/interviews/${it.id}`}>
                <span className="msi" aria-hidden="true" style={{ fontSize: 20, color: "var(--steel)" }}>mic</span>
                <span style={{ flex: 1, minWidth: 0 }}><b style={{ display: "block", fontSize: 14 }}>{it.title}</b>{it.speakers && <small style={{ color: "var(--steel)" }}>{it.speakers}</small>}</span>
                <span className="label" style={{ color: "var(--signal-deep)" }}>{user ? "보기 →" : "회원 전용 →"}</span>
              </Link>
            ))}
          </div>
        </div>
      )}
      {event && <EventDetailModal event={event} onClose={() => setEvent(null)} />}
    </>
  );
}

/** 학과를 펼쳤을 때 실제로 볼 수 있는 것만 안내한다. 학과 정보가 하나도 없으면 문구를 숨긴다(대표 점검 3-4). */
function deptHint(b) {
  const parts = [];
  if (b.depts.some((d) => d.certs.length > 0)) parts.push("자격증");
  if (b.depts.some((d) => d.jobs.length > 0)) parts.push("하는 일");
  if (b.career?.depts?.length > 0) parts.push("졸업 후 진로");
  if (parts.length === 0) return "";
  return `학과를 누르면 ${parts.join("·")}${/[로]$/.test(parts[parts.length - 1]) ? "를" : "을"} 더 자세히 볼 수 있어요`;
}

function DeptDetail({ d, b, go, onClose }) {
  const career = b.career?.depts.find((x) => x.name === d.name);
  return (
    <article className="pv-dept" id="pv-dept-detail">
      <div className="pv-head" style={{ marginBottom: 0 }}>
        <div>{d.code && <span className="pv-code">{d.code}</span>}<h3 style={{ fontSize: 19 }}>{d.name}</h3></div>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>닫기</button>
      </div>
      {d.one_line && <div>{d.one_line}</div>}
      {(d.certs.length > 0 || d.jobs.length > 0 || career) && (
        <div className="pv-grid2" style={{ gap: 14 }}>
          {(d.certs.length > 0 || d.jobs.length > 0) && (
            <div>
              {d.certs.length > 0 && <><div className="label">따는 자격증</div><ul>{d.certs.map((c) => <li key={c}>{c}</li>)}</ul></>}
              {d.jobs.length > 0 && <><div className="label" style={{ marginTop: 8 }}>이런 일을 해요</div><ul>{d.jobs.map((c) => <li key={c}>{c}</li>)}</ul></>}
              {(d.auto || []).some((k) => k === "certs" || k === "jobs") && (
                <div className="pv-sub" style={{ marginTop: 6, fontSize: 12 }}>학과 이름으로 정리한 기본 정보예요. 학교마다 조금씩 다를 수 있어요.</div>
              )}
            </div>
          )}
          {career && (
            <div>
              <div className="label">졸업 후 진로 · {b.career.year}년 졸업생 {career.total}명 기준</div>
              <OutBar n={career.n} total={career.total} />
              <OutLegend n={career.n} total={career.total} />
            </div>
          )}
        </div>
      )}
      <div className="pv-row">
        {d.videos > 0 && <button className="btn btn-ghost btn-sm" onClick={() => go("video", { dept: d.name })}>▶ 학과 영상 {d.videos}개</button>}
        {d.stories > 0 && <button className="btn btn-ghost btn-sm" onClick={() => go("story", { dept: d.name })}>선배 이야기</button>}
        <button className="btn btn-ghost btn-sm" onClick={() => go("qa", { dept: d.name })}>{d.name}에 문의</button>
      </div>
    </article>
  );
}

function PressBox({ school }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  useEffect(() => { pv.press(school.id, page).then(setData).catch(() => setData(null)); }, [school.id, page]);
  if (!data || data.total === 0) return null;
  return (
    <div className="panel" id="pv-press">
      <div className="pv-head"><h3>언론에 보도된 우리학교</h3><span className="label" style={{ color: "var(--steel-light)" }}>특성화고신문 제공 · 기사 {data.total}건</span></div>
      {data.items.map((a) => (
        <a key={a.id} className="pv-line" href={a.url} target="_blank" rel="noreferrer">
          <span className="badge badge-cat">특성화고신문</span>
          <b>{a.title}</b>
          <span className="pv-sub">{dot(a.date)}</span>
          <span style={{ fontSize: 12, color: "var(--signal-deep)", flexShrink: 0 }}>원문 보기 →</span>
        </a>
      ))}
      {data.pages > 1 && (
        <nav className="pv-pager" aria-label="기사 페이지">
          {Array.from({ length: data.pages }, (_, i) => (
            <button key={i} aria-current={page === i + 1 ? "page" : "false"} onClick={() => setPage(i + 1)}>{i + 1}</button>
          ))}
        </nav>
      )}
    </div>
  );
}
