import { useState } from "react";
import { api } from "../api";

/** 학교에서 받은 등록 코드를 넣는 곳.
 *  개인이 결제하는 구조가 아니라, 학교가 나눠준 코드로 이용권을 받는다.
 *  코드 자체에 어떤 상품인지가 담겨 있어(SeatCode.product) 이 화면은
 *  상품을 몰라도 된다 — 안내 문구만 featureLabel 로 받는다. */
export default function SeatCodeBox({ onDone, featureLabel = "이 기능" }) {
  const [code, setCode] = useState("");
  const [studentNo, setStudentNo] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  // 학교 전체 코드면 비어 있는 학년·반·학과를 고른다(2026-11-22). null = 아직 코드 확인 전
  const [need, setNeed] = useState(null);   // { depts:[], grades:[]|null, classes:[]|null }
  const [dept, setDept] = useState("");
  const [grade, setGrade] = useState("");
  const [cls, setCls] = useState("");
  const missing = need && ((need.depts.length && !dept) || (need.grades && !grade) || (need.classes && !cls));
  const reset = () => { setNeed(null); setDept(""); setGrade(""); setCls(""); };

  const submit = async () => {
    setBusy(true); setMsg(null);
    try {
      if (need === null) {
        const c = await api.checkSeatCode(code.trim());
        const n = {
          depts: c.needs_department ? c.departments || [] : [],
          grades: c.needs_grade ? c.grades || [1, 2, 3] : null,
          classes: c.needs_class ? c.classes || [] : null,
        };
        setNeed(n);
        if (n.depts.length || n.grades || n.classes) {
          setDept(n.depts.includes(c.current) ? c.current : "");
          setGrade(n.grades && n.grades.includes(c.current_grade) ? String(c.current_grade) : "");
          setCls(n.classes && n.classes.includes(c.current_class) ? c.current_class : "");
          setMsg({ type: "info", text: "내 학년·반·학과를 고른 뒤 다시 '등록'을 눌러 주세요." });
          setBusy(false);
          return;
        }
      } else if (missing) {
        setMsg({ type: "error", text: "학년·반·학과를 모두 골라 주세요." });
        setBusy(false);
        return;
      }
      const r = await api.redeemSeatCode(code.trim(), studentNo.trim() || undefined, {
        department: need?.depts.length ? dept : undefined,
        grade: need?.grades ? grade : undefined,
        class_no: need?.classes ? cls : undefined,
      });
      setMsg({ type: "ok", text: r.message });
      setTimeout(onDone, 900);
    } catch (e) {
      setMsg({ type: "error", text: e.message });
      setBusy(false);
    }
  };

  return (
    <div style={{ textAlign: "left", maxWidth: 380, margin: "0 auto" }}>
      <div className="label">학교에서 받은 등록 코드</div>
      <p className="meta" style={{ margin: "4px 0 8px", lineHeight: 1.7 }}>
        {featureLabel} 이용권은 학교가 신청합니다. 선생님께 받은 코드를 넣어주세요.
      </p>
      <div className="row" style={{ gap: 8 }}>
        <input className="input" value={code} placeholder="예: A3KD-7F2M"
          style={{ flex: 1, fontFamily: "ui-monospace, Menlo, monospace",
                   letterSpacing: "0.08em", textTransform: "uppercase" }}
          onChange={(e) => { setCode(e.target.value); reset(); }}
          onKeyDown={(e) => e.key === "Enter" && submit()} />
      </div>
      {need && (need.grades || need.classes) && (
        <div className="row" style={{ gap: 8, marginTop: 8 }}>
          {need.grades && (
            <div className="field" style={{ flex: 1 }}>
              <label className="label">내 학년</label>
              <select className="input" value={grade} onChange={(e) => setGrade(e.target.value)}>
                <option value="">학년</option>
                {need.grades.map((g) => <option key={g} value={g}>{g}학년</option>)}
              </select>
            </div>
          )}
          {need.classes && (
            <div className="field" style={{ flex: 1 }}>
              <label className="label">내 반</label>
              <select className="input" value={cls} onChange={(e) => setCls(e.target.value)}>
                <option value="">반</option>
                {need.classes.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
          )}
        </div>
      )}
      {need?.depts.length > 0 && (
        <div className="field" style={{ marginTop: 8 }}>
          <label className="label">내 학과</label>
          <select className="input" value={dept} onChange={(e) => setDept(e.target.value)}>
            <option value="">학과를 골라 주세요</option>
            {need.depts.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </div>
      )}
      <div className="field" style={{ marginTop: 8 }}>
        <label className="label" style={{ fontWeight: 400 }}>
          내 번호 <span style={{ color: "var(--steel-light)" }}>(선택 — 알고 있으면 적어주세요)</span>
        </label>
        <input className="input" type="number" min="1" max="999" value={studentNo}
          placeholder="예: 17" style={{ maxWidth: 120 }}
          onChange={(e) => setStudentNo(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()} />
      </div>
      <button className="btn btn-primary" style={{ marginTop: 10, width: "100%" }}
        onClick={submit} disabled={busy || !code.trim() || !!missing}>
        {busy ? "확인 중…" : "등록"}
      </button>
      {msg && <div className={`notice notice-${msg.type}`} style={{ marginTop: 10 }}>{msg.text}</div>}
      <p className="meta" style={{ marginTop: 10, lineHeight: 1.7 }}>
        코드가 없으시면 담당 선생님께 문의해주세요.
        코드를 넣으면 일지와 자기소개서를 모두 쓸 수 있어요.
      </p>
    </div>
  );
}
