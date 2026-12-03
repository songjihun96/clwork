// 학교 미리보기 선생님 관리 화면에서 같이 쓰는 작은 조각들.
import { OUT_COLORS, OUT_LABELS } from "../../previewApi";
import { toast } from "../../toast";

const API_BASE = import.meta.env.VITE_API_URL || window.location.origin;

/** 서버가 돌려준 /api/uploads/... 같은 주소를 화면에서 열 수 있는 주소로. */
export const absUrl = (u) => (!u ? "" : /^https?:\/\//.test(u) ? u : new URL(u, API_BASE).href);

export async function copyText(text, done = "복사했어요.") {
  try {
    await navigator.clipboard.writeText(text);
    toast.ok(done);
  } catch {
    toast.error("복사가 막혀 있어요. 글자를 직접 골라 복사해 주세요.");
  }
}

export const toLines = (t) => String(t || "").split("\n").map((x) => x.trim()).filter(Boolean);

export const SOURCE_LABEL = { udj: "우동직 검색", share: "공유", link: "전용 주소", direct: "직접", banner: "배너(예전)", qr: "QR(예전)" };

/** 유튜브 주소에서 영상 id(서버 _youtube_id 와 같은 규칙). */
export function youtubeId(url) {
  const m = String(url || "").match(/(?:youtu\.be\/|youtube\.com\/(?:watch\?v=|embed\/|shorts\/|live\/))([\w-]{11})/);
  return m ? m[1] : "";
}

export function Msi({ name, style }) {
  return <span className="msi" aria-hidden="true" style={{ fontSize: 17, verticalAlign: "-3px", ...style }}>{name}</span>;
}

export function Msg({ msg, style }) {
  if (!msg) return null;
  return <div className={`notice notice-${msg.type}`} style={style}>{msg.text}</div>;
}

export function Loading() {
  return <div className="empty"><p>불러오는 중…</p></div>;
}

/** 지우기 같은 되돌릴 수 없는 일을 그 자리에서 한 번 더 묻는다. */
export function InlineConfirm({ text, okLabel = "삭제하기", onCancel, onOk, busy }) {
  return (
    <div className="pva-confirm" role="alertdialog">
      <span>{text}</span>
      <span className="pva-row">
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={busy}>취소</button>
        <button type="button" className="btn btn-sm btn-danger" onClick={onOk} disabled={busy}>
          {busy ? "처리 중…" : okLabel}
        </button>
      </span>
    </div>
  );
}

/** 졸업 후 진로 막대(취업·진학·군대·부사관·기타). pct 는 pctOf 결과. */
export function OutBar({ pct, n }) {
  return (
    <div>
      <div className="pv-bar" aria-hidden="true">
        {pct.map((p, i) => (p > 0 ? <span key={i} style={{ width: `${p}%`, background: OUT_COLORS[i] }} /> : null))}
      </div>
      <div className="pv-legend">
        {OUT_LABELS.map((l, i) => (
          <span key={l}><i style={{ background: OUT_COLORS[i] }} />{l} {pct[i]}%{n ? ` (${n[i]}명)` : ""}</span>
        ))}
      </div>
    </div>
  );
}
