// 내 정보: 이름·연락처, 비밀번호 바꾸기, 모든 기기에서 로그아웃, 준비해 탈퇴·계정 완전 삭제(학생)
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, clearToken, LINKS, normPhone, setToken } from "../api";
import { useAuth } from "../App";
import { PageHead, useToast } from "../ui";
import PhoneVerify from "../components/PhoneVerify";

export default function Account() {
  const { user, setUser, logout } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const [p, setP] = useState({ name: user.name, phone: user.phone || "" });
  const [pw, setPw] = useState({ cur: "", a: "", b: "" });
  const [bye, setBye] = useState("");
  const [del, setDel] = useState("");
  const [pvToken, setPvToken] = useState({ token: "", phone: "" });
  const phoneChanged = (normPhone(p.phone) || p.phone) !== (user.phone || "");

  async function saveProfile(e) {
    e.preventDefault();
    const phone = p.phone ? normPhone(p.phone) : "";
    if (p.phone && !phone) return toast("연락처를 010-1234-5678 형식으로 입력해 주세요.");
    if (phone && phoneChanged && pvToken.phone !== phone) return toast("바꾼 연락처로 휴대폰 인증을 먼저 해 주세요.");
    try {
      const u = await api.patch("/me", { name: p.name, phone: phone || undefined,
        phone_token: phoneChanged ? pvToken.token : "" });
      setUser(u);
      setP({ name: u.name, phone: u.phone || "" });
      toast("내 정보를 저장했어요.");
    } catch (ex) { toast(ex.message); }
  }
  async function changePw(e) {
    e.preventDefault();
    if (pw.a.length < 8) return toast("새 비밀번호는 8자 이상이어야 해요.");
    if (pw.a !== pw.b) return toast("새 비밀번호 확인이 맞지 않아요.");
    try {
      const r = await api.post("/me/password", { current_password: pw.cur, new_password: pw.a });
      if (r.access_token) setToken(r.access_token);   // 다른 기기는 로그아웃되고 이 기기는 새 로그인으로 이어진다
      setPw({ cur: "", a: "", b: "" });
      toast("비밀번호를 바꿨어요. 다른 기기는 로그아웃됐고, 우리동네 직업계고·기록해에도 똑같이 적용돼요.");
    } catch (ex) { toast(ex.message); }
  }
  async function logoutAll() {
    if (!window.confirm("이 기기를 포함해 준비해에 로그인된 모든 기기(앱 포함)에서 로그아웃할까요? 앱 알림도 다시 로그인할 때까지 오지 않아요.")) return;
    try {
      await api.post("/me/logout-all", {});
      clearToken();
      logout();
      nav("/login", { replace: true });
    } catch (ex) { toast(ex.message); }
  }
  async function deleteAccount(e) {
    e.preventDefault();
    if (!window.confirm("계정을 완전히 지우면 준비해 기록이 모두 지워지고, 같은 계정으로 쓰던 우리동네 직업계고·기록해에서도 더는 로그인할 수 없어요. 되돌릴 수 없어요. 지울까요?")) return;
    try {
      await api.post("/me/delete-account", { password: del });
      clearToken();
      logout();
      nav("/login", { replace: true });
    } catch (ex) { toast(ex.message); }
  }
  async function withdraw(e) {
    e.preventDefault();
    if (!window.confirm("준비해에서 탈퇴하면 시청 기록, 작성 내용, 3년 플랜, 질문이 모두 지워지고 되돌릴 수 없어요. 탈퇴할까요?")) return;
    try {
      await api.post("/me/withdraw", { password: bye });
      clearToken();
      logout();
      nav("/login", { replace: true });
    } catch (ex) { toast(ex.message); }
  }

  return (
    <>
      <PageHead title="내 정보" lead="준비해 계정은 우리동네 직업계고·기록해와 같은 계정이에요." />
      <section className="panel">
        <h2 style={{ marginBottom: 12 }}>기본 정보</h2>
        <form className="form" onSubmit={saveProfile}>
          <div className="grid2">
            <label className="field" htmlFor="aName">이름<input id="aName" type="text" required maxLength={20} value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></label>
            <div className="form" style={{ gap: 6 }}>
              <PhoneVerify id="aPhone" label="연락처" email={user.email} phone={p.phone}
                onPhone={(v) => setP({ ...p, phone: v })} onVerified={(token, phone) => setPvToken({ token, phone })} />
              {!phoneChanged ? <span className="small muted">번호를 바꿀 때만 인증하면 돼요.</span> : null}
            </div>
            <div className="field"><span>이메일 (로그인 아이디)</span><div className="readonly">{user.email}</div></div>
            <div className="field"><span>소속</span><div className="readonly">{user.role === "super" ? "준비해 운영팀"
              : user.school ? `${user.school.name} ${user.major?.name || ""}`
                : <>학교 연결 전 · <Link to="/connect">학교 코드 등록하기</Link></>}</div></div>
          </div>
          <div className="row"><button className="btn primary" type="submit">저장</button>
            <span className="small muted">이름을 바꾸면 우리동네 직업계고·기록해에도 같이 바뀌어요.</span></div>
        </form>
      </section>
      <section className="panel">
        <h2 style={{ marginBottom: 12 }}>비밀번호 바꾸기</h2>
        <form className="form" onSubmit={changePw}>
          <div className="grid2">
            <label className="field" htmlFor="aCur">지금 비밀번호<input id="aCur" type="password" required autoComplete="current-password" value={pw.cur} onChange={(e) => setPw({ ...pw, cur: e.target.value })} /></label>
            <span />
            <label className="field" htmlFor="aNew">새 비밀번호 (8자 이상)<input id="aNew" type="password" required autoComplete="new-password" value={pw.a} onChange={(e) => setPw({ ...pw, a: e.target.value })} /></label>
            <label className="field" htmlFor="aNew2">새 비밀번호 확인<input id="aNew2" type="password" required autoComplete="new-password" value={pw.b} onChange={(e) => setPw({ ...pw, b: e.target.value })} /></label>
          </div>
          <div className="row"><button className="btn primary" type="submit">비밀번호 바꾸기</button>
            <span className="small muted">바꾸면 다른 기기의 로그인은 모두 끊겨요.</span></div>
        </form>
      </section>
      <section className="panel">
        <h2 style={{ marginBottom: 6 }}>모든 기기에서 로그아웃</h2>
        <p className="small muted" style={{ margin: "0 0 12px" }}>폰을 잃어버렸거나 다른 사람 컴퓨터에서 로그아웃을 못 했다면 눌러 주세요. 이 기기도 함께 로그아웃돼요.</p>
        <button className="btn" type="button" onClick={logoutAll}>모든 기기에서 로그아웃</button>
      </section>
      {user.role === "student" ? (
        <section className="panel">
          <h2 style={{ marginBottom: 6 }}>준비해 탈퇴</h2>
          <p className="small muted" style={{ margin: "0 0 12px" }}>준비해의 기록만 지워요. 같은 계정을 쓰는 <a href={LINKS.udj} target="_blank" rel="noopener noreferrer">우리동네 직업계고</a>·<a href={LINKS.diary} target="_blank" rel="noopener noreferrer">기록해</a> 계정은 그대로 남고, 계정까지 지우려면 우리동네 직업계고 내 정보에서 회원 탈퇴를 해 주세요.</p>
          <form className="row" onSubmit={withdraw}>
            <label className="sr-only" htmlFor="aBye">비밀번호</label>
            <input id="aBye" type="password" required placeholder="비밀번호를 넣어 본인 확인" style={{ maxWidth: 280 }} value={bye} onChange={(e) => setBye(e.target.value)} />
            <button className="btn" type="submit" style={{ color: "var(--bad)" }}>준비해 탈퇴</button>
          </form>
        </section>
      ) : null}
      {user.role === "student" ? (
        <section className="panel">
          <h2 style={{ marginBottom: 6 }}>계정 완전 삭제</h2>
          <p className="small muted" style={{ margin: "0 0 12px" }}>준비해 기록과 함께 계정 자체를 지워요. 같은 계정을 쓰는 우리동네 직업계고·기록해에서도 로그인할 수 없게 되고, 되돌릴 수 없어요. 기록해에 쓴 일지가 있다면 먼저 <a href={LINKS.diary} target="_blank" rel="noopener noreferrer">기록해</a>에서 탈퇴해 주세요(기록해에서 탈퇴하면 계정도 함께 지워져요).</p>
          <form className="row" onSubmit={deleteAccount}>
            <label className="sr-only" htmlFor="aDel">비밀번호</label>
            <input id="aDel" type="password" required placeholder="비밀번호를 넣어 본인 확인" style={{ maxWidth: 280 }} value={del} onChange={(e) => setDel(e.target.value)} />
            <button className="btn" type="submit" style={{ color: "var(--bad)" }}>계정 완전 삭제</button>
          </form>
        </section>
      ) : null}
    </>
  );
}
