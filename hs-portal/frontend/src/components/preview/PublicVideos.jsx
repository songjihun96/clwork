import { useState } from "react";
import { pv } from "../../previewApi";

/** 우리학교 영상: 학교 3편 + 학과마다 3편. 유튜브는 새 창으로 연다. 영상이 없는 칸은 숨긴다. */
export default function PublicVideos({ school, b, focus }) {
  // 미리보기를 안 쓰는 학교는 우동직 학교 소개 영상을 그대로.
  // 옛 영상엔 제목이 없어 「학교 영상 1·2·3」으로 구분한다(대표 점검 3-5).
  const old = school.youtube_videos || [];
  const all = b.f.content ? b.videos : old.map((v, i) => ({
    department: "", slot: i + 1, title: old.length > 1 ? `학교 영상 ${i + 1}` : "학교 소개 영상", url: `https://youtu.be/${v.video_id}`, video_id: v.video_id,
  }));
  const keys = ["", ...b.depts.map((d) => d.name)].filter((k) => all.some((v) => v.department === k));
  const [filter, setFilter] = useState(focus.dept && keys.includes(focus.dept) ? focus.dept : "all");
  const show = filter === "all" ? keys : [filter];
  const count = (k) => all.filter((v) => v.department === k).length;

  return (
    <>
      <div className="pv-sec-title"><h2>우리학교 영상</h2><span className="pv-sub">학교 영상 · 학과마다 최대 3편</span></div>
      {keys.length > 1 && (
        <div className="iv-regions pv-filter">
          {[["all", "전체"], ...keys.map((k) => [k, k || "학교"])].map(([v, n]) => (
            <button key={v || "school"} className={`iv-region ${filter === v ? "on" : ""}`} onClick={() => setFilter(v)}>
              {n}{v !== "all" && <small>{count(v)}</small>}
            </button>
          ))}
        </div>
      )}
      {show.map((k) => (
        <div className="panel" key={k || "school"}>
          <h3>{k ? `${k} 영상` : "학교 영상"}</h3>
          <div className="pv-grid3">
            {all.filter((v) => v.department === k).map((v) => (
              <div className="pv-vcard" key={`${k}-${v.slot}`}>
                <a className="thumb" href={v.url} target="_blank" rel="noreferrer" aria-label={`${v.title} 유튜브에서 보기`}
                  onClick={() => { if (v.id) pv.view(school.id, `video:${v.id}`); }}
                  style={{ backgroundImage: v.video_id ? `url(https://img.youtube.com/vi/${v.video_id}/mqdefault.jpg)` : undefined }}>
                  <span>▶</span>
                </a>
                <h4>{v.title}</h4>
              </div>
            ))}
          </div>
        </div>
      ))}
    </>
  );
}
