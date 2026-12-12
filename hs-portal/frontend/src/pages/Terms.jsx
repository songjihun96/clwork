import { useEffect, useState } from "react";
import { api } from "../api";

// 이용약관 페이지. 원문은 서버 /api/terms 에서 가져온다.
// 새 약관이 시행 전이면(공지 기간) 지금 약관 위에 '바뀌는 약관' 안내와 보기 단추를 함께 보여 준다(2026-11-26).
export default function Terms() {
  const [terms, setTerms] = useState(null);
  const [showNext, setShowNext] = useState(false);

  useEffect(() => {
    api.terms().then(setTerms).catch(() => {});
  }, []);

  if (!terms) {
    return (
      <div className="wrap" style={{ maxWidth: 820, padding: "40px 0 70px" }}>
        <div className="empty"><p>불러오는 중…</p></div>
      </div>
    );
  }

  const next = terms.upcoming;
  const shown = showNext && next ? next : terms;

  return (
    <div className="wrap" style={{ maxWidth: 820, padding: "40px 0 70px" }}>
      <span className="label" style={{ color: "var(--signal-deep)" }}>이용약관</span>
      <h1 style={{ fontSize: 28, margin: "8px 0 6px" }}>{shown.service_name} 이용약관</h1>
      <p style={{ color: "var(--steel)", fontSize: 14, marginTop: 0 }}>
        시행일: {shown.effective_date}{showNext && next ? " (시행 예정)" : ""}
      </p>

      {next && (
        <div style={{ marginTop: 18, padding: "14px 16px", border: "1px solid var(--signal-deep)", borderRadius: 10, fontSize: 14.5, lineHeight: 1.7 }}>
          <b>이용약관이 {next.effective_date}부터 바뀝니다.</b>
          <p style={{ margin: "4px 0 10px" }}>
            {next.change_note ? `${next.change_note} ` : ""}
            시행일 전까지는 지금 약관이 적용되며, 바뀐 약관에 동의하지 않으면 시행일 전까지 탈퇴할 수 있습니다.
          </p>
          <button type="button" className="btn btn-sm" onClick={() => setShowNext((v) => !v)}>
            {showNext ? "지금 약관 보기" : "바뀌는 약관 보기"}
          </button>
        </div>
      )}

      <div style={{ display: "grid", gap: 24, marginTop: 28, fontSize: 14.5, lineHeight: 1.75, color: "var(--ink-soft)" }}>
        {shown.articles.map((a, i) => (
          <section key={i}>
            <h2 style={{ fontSize: 17, marginBottom: 8, color: "var(--ink)" }}>{a.title}</h2>
            <p style={{ margin: 0, whiteSpace: "pre-line" }}>{a.body}</p>
          </section>
        ))}
      </div>
    </div>
  );
}
