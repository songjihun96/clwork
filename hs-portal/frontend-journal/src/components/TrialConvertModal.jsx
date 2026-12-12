import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import RecordsKept from "./RecordsKept";

/** 무료 체험이 끝나기 전·끝난 뒤 들어오면 유료 전환을 묻는 창(2026-11-21 대표님 요청).
 *
 * 2026-11-22 대표님 요청: 끝나기 일주일·3일·하루 전에 들어오면 띄운다. 서버가 준 단계(notice_stage:
 * 7 = 4~7일, 3 = 2~3일, 1 = 마지막 날, "ended" = 끝남)마다 한 번씩, 끝난 뒤에는 하루 한 번.
 * 결제하지 않으면 기록이 어떻게 되는지·내려받는 곳도 함께 보여 준다.
 * 학교 코드로 이용권을 받은 학생은 무료 체험 대상이 아니라(서버가 trial 로 안 줌) 뜨지 않는다.
 */

const won = (n) => `${Number(n || 0).toLocaleString()}원`;

export default function TrialConvertModal() {
  const location = useLocation();
  const navigate = useNavigate();
  const [t, setT] = useState(null);
  const [plans, setPlans] = useState([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    api.trialStatus().then(setT).catch(() => {});
    api.personalPlans().then((d) => setPlans(d.plans || [])).catch(() => {});
  }, []);

  const today = new Date().toISOString().slice(0, 10);
  const stage = t?.notice_stage ?? null;
  const due = stage != null;
  const key = !t ? "" : stage === "ended" ? `trial-convert:ended:${today}` : `trial-convert:${stage}:${t.last_day}`;

  useEffect(() => {
    if (!due || location.pathname === "/subscribe" || location.pathname === "/my-records") return;
    let seen = false;
    try { seen = localStorage.getItem(key) === "1"; } catch { /* 저장소를 못 쓰면 띄운다 */ }
    if (!seen) setOpen(true);
  }, [due, key, location.pathname]);

  if (!open) return null;

  const later = () => {
    setOpen(false);
    try { localStorage.setItem(key, "1"); } catch { /* 무시 */ }
  };
  const apply = () => {
    later();
    navigate("/subscribe");
  };

  const ended = t.status === "trial_ended";
  const title = ended ? "무료 체험이 끝났어요"
    : t.days_left <= 1 ? "오늘이 무료 체험 마지막 날이에요"
    : t.days_left === 7 ? "무료 체험이 일주일 남았어요" : `무료 체험이 ${t.days_left}일 남았어요`;

  return (
    <div className="veil" role="dialog" aria-modal="true" aria-labelledby="trial-convert-title">
      <div className="modal">
        <span className="label">유료 전환</span>
        <h2 id="trial-convert-title" style={{ margin: "6px 0 8px", fontSize: 20 }}>{title}</h2>
        <p style={{ margin: 0, lineHeight: 1.75, color: "var(--steel)", fontSize: 14.5 }}>
          {ended
            ? "계속 일지와 자기소개서를 쓰려면 유료로 전환해 주세요. 무료 기간에 쓴 글은 그대로 남아 있어요."
            : `${t.last_day ? `${Number(t.last_day.slice(5, 7))}월 ${Number(t.last_day.slice(8, 10))}일까지 무료예요. ` : ""}계속 쓰려면 유료로 전환해 주세요.`}
        </p>
        <RecordsKept style={{ marginTop: 14, fontSize: 13.5 }} onNavigate={later} />
        {plans.length > 0 && (
          <ul style={{ margin: "14px 0 0", paddingLeft: 18, lineHeight: 1.9, fontSize: 14.5 }}>
            {plans.map((p) => (
              <li key={p.months}><b>{p.label}</b> ({p.target}) {won(p.amount)}</li>
            ))}
          </ul>
        )}
        <div className="row" style={{ gap: 8, marginTop: 18, justifyContent: "flex-end" }}>
          <button type="button" className="btn btn-ghost" onClick={later}>나중에</button>
          <button type="button" className="btn btn-primary" onClick={apply} autoFocus>유료 신청하기</button>
        </div>
      </div>
    </div>
  );
}
