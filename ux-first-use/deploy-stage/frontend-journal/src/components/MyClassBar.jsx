import { useEffect, useState } from "react";
import { api } from "../api";

// 내 학과·학년. 일지의 과목 목록을 이 값으로 좁힌다.
// 학교에서 받아온 과목 자료가 있을 때만 보여준다(고를 게 없으면 띄울 이유가 없다).
//
// 예전에는 여기서 학과·학년을 고르게 했는데, 학생의 학과·학년은 이용권 코드로만
// 정해져 서버가 학생의 변경을 막는다(PATCH /api/me → 403). 그래서 골라도 아무
// 안내 없이 원래대로 돌아갔다(2026-11-20 발견). 지금 값을 보여 주기만 하고,
// 바꾸는 방법을 알려 준다.
export default function MyClassBar() {
  const [info, setInfo] = useState(null);

  useEffect(() => {
    api.journalSubjects().then(setInfo).catch(() => setInfo(null));
  }, []);

  if (!info || info.subjects.length === 0) return null;

  const mine = [info.department, info.grade ? `${info.grade}학년` : ""].filter(Boolean).join(" ");

  return (
    <div className="myclass">
      <span className="t">내 학과 · 학년</span>
      <span>{mine || "아직 배정 안 됨"}</span>

      <span className="hint">
        {info.school_name && `${info.school_name} · `}
        수업일지의 교과 목록이 {info.scope} 기준으로 {info.subjects.length}개 나옵니다.
        {" "}학과·학년은 이용권 코드를 넣으면 저절로 정해집니다.
        바뀌어야 하는데 그대로라면 담당 선생님께 말씀해 주세요.
      </span>
    </div>
  );
}
