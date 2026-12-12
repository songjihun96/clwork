// 내 강사 프로필: 학습자에게 보이는 강사 소개(사진·한 줄 소개·분야·소개·경력·SNS). 강의 상세·강사 페이지에 나온다.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Card, Loading, Page, useAction, useAsync } from "../../components/ui";
import { api, withTenant } from "../../lib/api";

const LINKS = [["website", "웹사이트"], ["youtube", "유튜브"], ["instagram", "인스타그램"], ["blog", "블로그"], ["kakao", "카카오톡 채널"]];

export function Profile() {
  const { data, loading, reload } = useAsync(() => api.get("/api/admin/instructor-profile"), []);
  const [f, setF] = useState(null);
  const [tag, setTag] = useState("");
  const [run, busy] = useAction();
  const fileRef = useRef(null);
  useEffect(() => { if (data) setF({ display_name: data.name === data.account_name ? "" : data.name, headline: data.headline || "", bio: data.bio || "", career: data.career || "",
    specialties: data.specialties || [], links: data.links || {}, public: data.public }); }, [data]);
  if (loading || !f) return <Page title="내 강사 프로필"><Loading /></Page>;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const addTag = () => { const v = tag.trim(); if (v && !f.specialties.includes(v) && f.specialties.length < 10) setF({ ...f, specialties: [...f.specialties, v] }); setTag(""); };
  const upload = (file) => file && run(async () => { const fd = new FormData(); fd.append("file", file); await api.post("/api/admin/instructor-profile/photo", fd); reload(); }, "사진을 바꿨습니다.");
  return (
    <Page title="내 강사 프로필" desc="학습자가 강의 상세와 강사 페이지에서 보는 소개입니다. 믿고 수강할 수 있게 경력과 분야를 적어 주세요."
      actions={<><Link className="btn" to={`/instructors/${data.id}?learner=1`} target="_blank">학습자 화면에서 보기 ↗</Link>
        <button className="btn primary" disabled={busy} onClick={() => run(async () => { await api.put("/api/admin/instructor-profile", f); reload(); }, "저장했습니다.")}>저장</button></>}>
      <div className="grid c3">
        <div style={{ gridColumn: "span 2" }} className="stack">
          <Card title="기본">
            <div className="form-grid">
              <label className="field"><span>보이는 이름</span><input className="input" value={f.display_name} onChange={set("display_name")} placeholder={data.account_name} maxLength={60} />
                <span className="hint">비우면 계정 이름({data.account_name})</span></label>
              <label className="field"><span>한 줄 소개</span><input className="input" value={f.headline} onChange={set("headline")} placeholder="예: 10년차 현업 개발자, 비전공자 눈높이로 가르칩니다" maxLength={120} /></label>
              <div className="field full"><span>분야(최대 10개)</span>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {f.specialties.map((x) => <span key={x} className="badge brand">{x} <button type="button" className="link-btn" aria-label={`${x} 빼기`} onClick={() => setF({ ...f, specialties: f.specialties.filter((y) => y !== x) })}>×</button></span>)}
                  <input className="input" style={{ width: 160 }} value={tag} onChange={(e) => setTag(e.target.value)} maxLength={20} placeholder="예: 파이썬"
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addTag(); } }} />
                  <button type="button" className="btn sm" onClick={addTag}>추가</button>
                </div></div>
              <label className="field full"><span>소개</span><textarea className="input" rows={6} value={f.bio} onChange={set("bio")} maxLength={5000} placeholder="어떤 사람이고, 어떻게 가르치는지 적어 주세요." /></label>
              <label className="field full"><span>경력(한 줄에 하나)</span><textarea className="input" rows={4} value={f.career} onChange={set("career")} maxLength={3000} placeholder={"OO회사 백엔드 개발 7년\nOO대학교 컴퓨터공학과"} /></label>
            </div>
          </Card>
          <Card title="링크">
            <div className="form-grid">{LINKS.map(([k, l]) => (
              <label key={k} className="field"><span>{l}</span><input className="input" value={f.links[k] || ""} placeholder="https://…"
                onChange={(e) => setF({ ...f, links: { ...f.links, [k]: e.target.value } })} /></label>))}</div>
          </Card>
        </div>
        <div className="stack">
          <Card title="사진">
            <div style={{ display: "grid", justifyItems: "center", gap: 10 }}>
              <span className="dc-avatar" style={{ width: 120, height: 120, fontSize: 48 }}>{data.photo_url ? <img src={withTenant(data.photo_url)} alt="" /> : data.name.slice(0, 1)}</span>
              <button className="btn" disabled={busy} onClick={() => fileRef.current?.click()}>사진 올리기</button>
              <input ref={fileRef} type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => upload(e.target.files?.[0])} />
              <span className="small muted">정사각형 사진이 가장 보기 좋아요(3MB 이하).</span>
            </div>
          </Card>
          <Card title="공개">
            <label className="check"><input type="checkbox" checked={f.public} onChange={(e) => setF({ ...f, public: e.target.checked })} /> 학습자에게 프로필 보이기</label>
            <p className="small muted">끄면 강사 목록과 강사 페이지에서 빠집니다(강의 상세의 강사 이름은 그대로).</p>
          </Card>
          {data.stats && <Card title="내 숫자">
            <p className="small" style={{ margin: 0 }}>공개 강의 {data.stats.courses}개 · 수강생 {data.stats.learners}명 · {data.stats.rating ? `★ ${data.stats.rating} (후기 ${data.stats.reviews})` : "후기 없음"}</p>
          </Card>}
        </div>
      </div>
    </Page>
  );
}
