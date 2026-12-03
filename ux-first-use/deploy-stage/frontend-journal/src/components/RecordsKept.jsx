import { Link } from "react-router-dom";

/** '결제하지 않으면 기록은?' 안내(2026-11-22 대표님 요청). 체험 종료 창·서비스 금액·내 기록·자소서 잠금 화면이 같이 쓴다.
 *  사용자 결정(2026-11-22): 결제하지 않아도 기록은 지우지 않는다. 일지도 이용권이 있어야 쓰고(체험 중 포함),
 *  자기소개서·면접 질문은 쓰기만 멈추고 내려받을 수 있다. 앱(my_records_page.dart)과 같은 문구. */
export const RECORDS_KEPT = [
  "일지·하루 일기·자기소개서·면접 질문 모두 지워지지 않아요.",
  "새로 쓰기·고치기·선생님께 제출·AI 기능만 멈추고, 쓴 기록은 보고 PDF·Word로 내려받을 수 있어요.",
  "유료로 전환하면 그대로 이어서 쓸 수 있어요.",
  "탈퇴하면 모든 기록이 지워져요. 탈퇴 전에 꼭 내려받아 두세요.",
];

export default function RecordsKept({ link = true, title = "결제하지 않으면 기록은?", style, onNavigate }) {
  return (
    <div className="notice" style={{ lineHeight: 1.75, ...style }}>
      <b>{title}</b>
      <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
        {RECORDS_KEPT.map((t) => <li key={t}>{t}</li>)}
      </ul>
      {link && (
        <div style={{ marginTop: 6 }}>
          내려받는 곳: <Link to="/my-records" onClick={onNavigate}>내 정보 → 내 기록 내려받기</Link>
        </div>
      )}
    </div>
  );
}
