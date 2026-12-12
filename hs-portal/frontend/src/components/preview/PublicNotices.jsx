// 학교 공지사항(2026-12-03): 학교 관리 > 학교 미리보기 관리 > 학교 공지사항에서 선생님이 올린 글.
// 고정 공지가 위, 나머지는 최신순. 제목을 누르면 펼쳐 본문을 보여 준다(글만, HTML 아님).
import { useState } from "react";
import { dot, pv } from "../../previewApi";

export default function PublicNotices({ school, b }) {
  const [open, setOpen] = useState(null);
  const [views, setViews] = useState({});
  const toggle = (n) => {
    if (open === n.id) { setOpen(null); return; }
    setOpen(n.id);
    if (!views[n.id]) {
      pv.noticeView(n.id).then((r) => r && setViews((v) => ({ ...v, [n.id]: r.views })));
      pv.view(school.id, `notice:${n.id}`);
    }
  };
  return (
    <>
      <div className="pv-sec-title"><h2>학교 공지사항</h2><span className="pv-sub">{school.short_name || school.name}에서 올린 안내</span></div>
      <div className="panel pv-notices">
        {b.notices.map((n) => (
          <div key={n.id} className={`pv-notice${open === n.id ? " open" : ""}`}>
            <button type="button" className="pv-notice-head" aria-expanded={open === n.id} onClick={() => toggle(n)}>
              {n.pinned && <span className="badge badge-cat">고정</span>}
              <b>{n.title}</b>
              <span className="pv-notice-date">{dot(n.date)}</span>
              <span className="msi" aria-hidden="true">{open === n.id ? "expand_less" : "expand_more"}</span>
            </button>
            {open === n.id && (
              <div className="pv-notice-body">
                <p>{n.body}</p>
                <span className="pv-sub">조회 {views[n.id] ?? n.views + 1}{n.edited ? " · 고친 글" : ""}</span>
              </div>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
