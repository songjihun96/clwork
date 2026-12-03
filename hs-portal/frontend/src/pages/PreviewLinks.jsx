import { lazy, Suspense, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { dot, pv } from "../previewApi";
import { errMsg } from "../toast";

/** 선생님 초대·비밀번호 재설정 링크(/preview-invite/:token). 선생님이 비밀번호를 직접 정한다 — 총괄도 모른다. */
export function PreviewInvite() {
  const { token } = useParams();
  const [info, setInfo] = useState(null);
  const [error, setError] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [msg, setMsg] = useState(null);
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { pv.inviteInfo(token).then(setInfo).catch((e) => setError(e.message)); }, [token]);

  const submit = async (e) => {
    e.preventDefault();
    setMsg(null);
    if (pw.length < 8 || !/[A-Za-z]/.test(pw) || !/\d/.test(pw)) return setMsg(errMsg("영문과 숫자를 섞어 8자 이상으로 정해 주세요."));
    if (pw !== pw2) return setMsg(errMsg("두 비밀번호가 서로 달라요."));
    setBusy(true);
    try { const r = await pv.inviteSet(token, pw); setDone(r.email); }
    catch (err) { setMsg(errMsg(err.message)); }
    finally { setBusy(false); }
  };

  return (
    <div className="wrap" style={{ padding: "34px 0 60px", maxWidth: 520 }}>
      <span className="label">학교 미리보기 · 선생님 계정</span>
      <h1 style={{ fontSize: 26, margin: "8px 0 16px" }}>{info?.kind === "reset" ? "비밀번호 다시 정하기" : "비밀번호 정하기"}</h1>
      {error ? (
        <div className="notice notice-error">{error}</div>
      ) : !info ? (
        <div className="empty"><p>확인하는 중…</p></div>
      ) : done ? (
        <div className="panel" style={{ display: "grid", gap: 12 }}>
          <div className="notice notice-ok">비밀번호를 정했어요. 이제 <b>{done}</b>로 로그인하세요.</div>
          <div><Link className="btn btn-signal" to="/login">로그인하러 가기</Link></div>
        </div>
      ) : (
        <form className="panel" onSubmit={submit} style={{ display: "grid", gap: 12 }}>
          <div className="kv-grid">
            <div><span className="label">학교</span><dd>{info.school}</dd></div>
            <div><span className="label">담당</span><dd>{info.role}</dd></div>
            <div><span className="label">이름</span><dd>{info.name}</dd></div>
            <div><span className="label">로그인 이메일</span><dd>{info.email}</dd></div>
          </div>
          <div className="field"><label className="label" htmlFor="iv-pw">새 비밀번호 (영문+숫자 8자 이상)</label>
            <input id="iv-pw" className="input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} /></div>
          <div className="field"><label className="label" htmlFor="iv-pw2">한 번 더</label>
            <input id="iv-pw2" className="input" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></div>
          <p style={{ margin: 0, fontSize: 13, color: "var(--steel)" }}>비밀번호는 선생님만 알아요. 총괄 선생님도 볼 수 없어요. 링크는 한 번만 쓸 수 있어요.</p>
          {msg && <div className={`notice notice-${msg.type}`}>{msg.text}</div>}
          <div><button className="btn btn-signal" disabled={busy}>{busy ? "저장 중…" : "비밀번호 정하기"}</button></div>
        </form>
      )}
    </div>
  );
}

/** 비회원 설명회 신청 취소(/preview/cancel/:token) — 신청 확인 메일의 링크. */
export function PreviewCancel() {
  const { token } = useParams();
  const [info, setInfo] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { pv.guestCancelInfo(token).then(setInfo).catch((e) => setError(e.message)); }, [token]);
  const cancel = async () => {
    setBusy(true);
    try { await pv.guestCancel(token); setInfo({ ...info, cancelled: true }); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  return (
    <div className="wrap" style={{ padding: "34px 0 60px", maxWidth: 520 }}>
      <span className="label">학교설명회</span>
      <h1 style={{ fontSize: 26, margin: "8px 0 16px" }}>설명회 신청 취소</h1>
      {error ? <div className="notice notice-error">{error}</div> : !info ? <div className="empty"><p>확인하는 중…</p></div> : (
        <div className="panel" style={{ display: "grid", gap: 12 }}>
          <div className="kv-grid">
            <div><span className="label">학교</span><dd>{info.school}</dd></div>
            <div><span className="label">설명회</span><dd>{info.title}</dd></div>
            <div><span className="label">날짜</span><dd>{dot(info.date)}</dd></div>
            <div><span className="label">인원</span><dd>{info.people}명</dd></div>
          </div>
          {info.cancelled ? (
            <div className="notice notice-ok">취소된 신청이에요.</div>
          ) : (
            <div className="pv-row" style={{ display: "flex", gap: 8 }}>
              <button className="btn btn-signal" onClick={cancel} disabled={busy}>{busy ? "취소하는 중…" : "신청 취소하기"}</button>
              <Link className="btn btn-ghost" to={`/schools/${info.school_id}?tab=session`}>설명회 보기</Link>
            </div>
          )}
        </div>
      )}
    </div>
  );
}


const SchoolPreview = lazy(() => import("../components/preview/SchoolPreview"));

/** 학교 전용 주소(/s/:slug, 명세서 1-3장 · 프리미엄). 우동직 메뉴·검색·다른 학교·바닥글 없이 그 학교만.
 *  맨 위 「○○ 입학 안내」 줄과 문의하기, 맨 아래 작은 「우리동네 직업계고 제공」.
 *  프리미엄이 아니면(플랜을 내렸거나 끝남) 일반 상세 주소로 옮긴다. */
export function SchoolDedicated() {
  const { slug } = useParams();
  const nav = useNavigate();
  const [, setParams] = useSearchParams();
  const [st, setSt] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    pv.resolveSlug(slug)
      .then((d) => { if (!d.active) nav(`/schools/${d.school_id}`, { replace: true }); else setSt(d); })
      .catch((e) => setErr(e.message));
  }, [slug]);   // eslint-disable-line react-hooks/exhaustive-deps

  if (err) {
    return (
      <div className="wrap" style={{ padding: "60px 0" }}>
        <div className="empty"><p>{err}</p><a className="btn btn-signal" href="/">우리동네 직업계고로 가기</a></div>
      </div>
    );
  }
  if (!st) return <div className="wrap" style={{ padding: "60px 0" }}><div className="empty"><p>불러오는 중…</p></div></div>;
  return (
    <>
      <div className="pv-ded-top">
        <div className="wrap pv-ded-row">
          <b>{st.name} 입학 안내</b>
          <button type="button" className="btn btn-signal btn-sm" onClick={() => {
            setParams({ tab: "qa" }, { replace: true });
            setTimeout(() => document.getElementById("pv-tabs")?.scrollIntoView({ behavior: "smooth" }), 50);
          }}>문의하기</button>
        </div>
      </div>
      <div className="wrap" style={{ padding: "18px 0 40px" }}>
        <Suspense fallback={<div className="empty"><p>불러오는 중…</p></div>}>
          <SchoolPreview schoolId={st.school_id} dedicated />
        </Suspense>
      </div>
      <div className="pv-ded-foot">
        <a href="/" target="_blank" rel="noopener">우리동네 직업계고</a> 제공 ·{" "}
        <a href="/privacy" target="_blank" rel="noopener">개인정보처리방침</a> ·{" "}
        <a href="/terms" target="_blank" rel="noopener">이용약관</a>
      </div>
    </>
  );
}
