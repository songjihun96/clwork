import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

/** 일지도 이용권이 있어야 쓴다(2026-11-22 사용자 결정 — 무료 체험 중이면 이용권이 있는 것으로 본다).
 *  이용권이 없으면 새로 쓰기·고치기·선생님께 제출·하루 일기 만들기가 막히고(서버 402),
 *  이미 쓴 일지는 보고 내려받을 수 있다. 학생 화면에서 쓰기 전에 미리 알려 준다.
 *  반환: null(아직 모름) | { locked, schoolCode, ended } */
export function useJournalAccess(enabled = true) {
  const [s, setS] = useState(null);
  useEffect(() => {
    if (!enabled) return;
    api.subscription()
      .then((d) => setS({ locked: !d.active, schoolCode: !!d.school_code, ended: d.trial?.status === "trial_ended" }))
      .catch(() => setS({ locked: false }));   // 모르면 막지 않는다(서버가 최종 판단)
  }, [enabled]);
  return s;
}

export default function JournalLock({ access, editing = false, style }) {
  if (!access?.locked) return null;
  return (
    <div className="notice trial-ended-box" style={{ lineHeight: 1.75, ...style }}>
      <b>{access.ended ? "무료 체험이 끝나 일지를 쓸 수 없어요" : "일지를 쓰려면 이용권이 필요해요"}</b>
      <div style={{ marginTop: 4 }}>
        {editing
          ? "지금은 보기만 할 수 있어요. 고치기·선생님께 제출은 이용권이 생기면 다시 할 수 있어요."
          : "수업일지·학교생활일지·외부활동/학습일지 모두 이용권이 있어야 쓸 수 있어요."}
        {" "}이미 쓴 기록은 지워지지 않고, 보고 내려받을 수 있어요.
      </div>
      <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap" }}>
        {!access.schoolCode && <Link className="btn btn-primary" to="/subscribe">유료 신청</Link>}
        <Link className="btn btn-ghost" to="/account">학교에서 받은 코드 입력</Link>
        <Link className="btn btn-ghost" to="/my-records">내 기록 내려받기</Link>
      </div>
    </div>
  );
}
