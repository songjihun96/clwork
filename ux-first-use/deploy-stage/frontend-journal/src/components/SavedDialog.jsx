import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";

/** 저장 완료 창. 일지·자기소개서를 저장하면 바로 홈으로 오고, 홈에서 이 창을 띄운다.
 *  [확인]은 닫기. [방금 쓴 … 보기]는 그 글로 돌아가 선생님께 제출하거나 더 고칠 때.
 *  kind: "journal"(기본) | "cover"
 *  일지를 저장했으면 다음 할 일([선생님께 제출]·[하나 더 쓰기]·[자기소개서 재료 보기])을 함께 둔다(첫 이용자 UX 2026-12).
 *  sent: 이미 선생님께 제출한 일지면 true. */
export default function SavedDialog({ kind = "journal", count = 0, id, sent = false, onClose, onSubmitted }) {
  const cover = kind === "cover";
  const btn = useRef(null);
  const { user } = useAuth();
  // 선생님께 제출: 서버가 재학생 인증(verified)을 확인한다. 화면도 같은 값으로 단추를 띄울지 정한다.
  const canSubmit = !cover && !!id && !sent && !!user?.verified;
  const [submit, setSubmit] = useState(null);   // null | "busy" | "ok" | 오류 문구
  const doSubmit = async () => {
    setSubmit("busy");
    try { await api.submitJournal(id); setSubmit("ok"); onSubmitted?.(); } catch (e) { setSubmit(e.message || "제출하지 못했습니다."); }
  };
  useEffect(() => {
    btn.current?.focus();
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="saved-backdrop" role="presentation"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="saved-dialog" role="alertdialog" aria-modal="true"
        aria-labelledby="saved-title" aria-describedby="saved-desc">
        <div className="saved-check" aria-hidden="true">✓</div>
        <h3 id="saved-title">저장이 완료되었습니다</h3>
        <p id="saved-desc">
          {cover ? "자기소개서를 저장했습니다."
            : count > 0
              ? `자기소개서 항목 카테고리 ${count}개와 함께 저장했습니다.`
              : "일지를 저장했습니다."}
        </p>
        <div className="row" style={{ gap: 8, justifyContent: "center" }}>
          <button ref={btn} type="button" className="btn btn-primary" onClick={onClose}>확인</button>
          {id && (
            <Link className="btn btn-ghost" to={cover ? `/cover-letters/${id}` : `/journals/${id}`}>
              {cover ? "방금 쓴 자기소개서 보기" : "방금 쓴 일지 보기"}
            </Link>
          )}
        </div>
        {!cover && (
          <div className="saved-next">
            <p><b>다음에 할 일</b></p>
            {submit === "ok" ? <p>선생님께 제출했습니다. 제출한 뒤에도 고칠 수 있어요.</p>
              : submit && submit !== "busy" ? <p role="alert">{submit}</p>
                : !sent && user?.school_id && !user?.verified
                  ? <p>선생님께 내려면 재학생 인증이 먼저예요. 인증을 받은 뒤 방금 쓴 일지를 열어 [선생님께 제출]을 누르세요.</p>
                  : null}
            <div className="row" style={{ gap: 8 }}>
              {canSubmit && submit !== "ok" && (
                <button type="button" className="btn btn-sm" disabled={submit === "busy"} onClick={doSubmit}>
                  {submit === "busy" ? "제출하는 중…" : "선생님께 제출"}
                </button>
              )}
              <Link className="btn btn-sm btn-ghost" to="/journals?new=1">하나 더 쓰기</Link>
              {/* 홈 아래 '자기소개서 재료' 구역으로 내려간다(이 창은 홈에서 뜬다) */}
              <a className="btn btn-sm btn-ghost" href="#home-materials" onClick={onClose}>자기소개서 재료 보기</a>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
