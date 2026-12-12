// 사이트 꾸미기 편집기(Puck) 설정: 블록마다 왼쪽 목록 이름, 오른쪽 입력 칸, 처음 값.
// 그리는 일은 blocks.jsx 의 컴포넌트가 한다(공개 페이지와 똑같이 보이게).
// 모든 블록에 '디자인' 묶음(배경·여백·너비·정렬·등장 효과·앵커)이 붙는다.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, withTenant } from "../lib/api";
import * as B from "./blocks";

const t = (label, extra = {}) => ({ type: "text", label, ...extra });
const ta = (label) => ({ type: "textarea", label });
const opts = (o) => o.map(([value, label]) => ({ value, label }));
const radio = (label, o) => ({ type: "radio", label, options: opts(o) });
const select = (label, o) => ({ type: "select", label, options: opts(o) });

// 내 이미지 보관함: 전에 올린 이미지를 다시 고른다
function ImageLibrary({ onPick, onClose }) {
  const [items, setItems] = useState(null);
  const load = () => api.get("/api/admin/site/images").then((r) => setItems(r.items)).catch(() => setItems([]));
  useEffect(() => { load(); }, []);
  const del = async (it) => {
    if (!confirm("보관함에서 지울까요? 이 이미지를 쓰던 곳에는 빈 자리가 남습니다.")) return;
    await api.del(`/api/admin/site/images/${it.name}`).catch(() => {});
    load();
  };
  return createPortal(
    <div className="modal-back sb-lib-back" onClick={onClose}>
      <div className="modal sb-lib" role="dialog" aria-label="내 이미지" onClick={(e) => e.stopPropagation()}>
        <div className="row between"><h3 style={{ margin: 0 }}>내 이미지</h3><button type="button" className="btn sm" onClick={onClose}>닫기</button></div>
        {items === null ? <p className="small muted">불러오는 중</p> : items.length === 0 ? <p className="small muted">아직 올린 이미지가 없습니다.</p> : (
          <div className="sb-lib-grid">{items.map((it) => (
            <div key={it.name} className="sb-lib-item">
              <button type="button" onClick={() => { onPick(it.url); onClose(); }} title="이 이미지 쓰기"><img src={withTenant(it.url)} alt="" loading="lazy" /></button>
              <button type="button" className="sb-lib-del" onClick={() => del(it)} aria-label="지우기">×</button>
            </div>))}</div>)}
      </div>
    </div>, document.body);
}

// 이미지: 파일을 올리거나, 보관함에서 고르거나, 주소를 붙여 넣는다
function ImageInput({ value, onChange, label }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [lib, setLib] = useState(false);
  const ref = useRef(null);
  const up = async (f) => {
    if (!f) return;
    setBusy(true);
    setErr(null);
    try {
      const fd = new FormData();
      fd.append("file", f);
      const r = await api.post("/api/admin/site/images", fd);
      onChange(r.url);
    } catch (e) { setErr(e.message); } finally { setBusy(false); if (ref.current) ref.current.value = ""; }
  };
  return (
    <div className="sb-field">
      {label && <span className="sb-field-label">{label}</span>}
      {value && <img src={value.startsWith("/api/") ? withTenant(value) : value} alt="" className="sb-field-preview" />}
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <button type="button" className="btn sm" disabled={busy} onClick={() => ref.current?.click()}>{busy ? "올리는 중…" : "사진 올리기"}</button>
        <button type="button" className="btn sm" onClick={() => setLib(true)}>내 이미지</button>
      </div>
      <input ref={ref} type="file" hidden accept="image/png,image/jpeg,image/webp,image/gif" onChange={(e) => up(e.target.files?.[0])} />
      {lib && <ImageLibrary onPick={onChange} onClose={() => setLib(false)} />}
      <input className="input" value={value || ""} placeholder="또는 이미지 주소(https://…)" onChange={(e) => onChange(e.target.value)} />
      {value && <button type="button" className="btn sm" onClick={() => onChange("")}>지우기</button>}
      {err && <span className="small" style={{ color: "var(--bad)" }}>{err}</span>}
    </div>
  );
}
const image = (label) => ({ type: "custom", label, render: ({ value, onChange, field }) => <ImageInput value={value} onChange={onChange} label={field.label} /> });

// 강의 고르기: 고르지 않으면 최근 공개 강의를 보여 준다
function CoursePicker({ value, onChange }) {
  const [list, setList] = useState(null);
  useEffect(() => { api.get("/api/admin/courses?size=200").then((r) => setList(r.items || [])).catch(() => setList([])); }, []);
  const picked = (value || "").split(",").filter(Boolean);
  const toggle = (id) => {
    const s = String(id);
    onChange((picked.includes(s) ? picked.filter((x) => x !== s) : [...picked, s]).join(","));
  };
  return (
    <div className="sb-field">
      <span className="sb-field-label">보여 줄 강의 (고르지 않으면 최근 공개 강의)</span>
      {list === null ? <span className="small muted">불러오는 중</span> : list.length === 0 ? <span className="small muted">강의가 없습니다</span>
        : list.map((c) => (
          <label key={c.id} className="check" style={{ display: "flex" }}>
            <input type="checkbox" checked={picked.includes(String(c.id))} onChange={() => toggle(c.id)} />
            {c.title}{c.status !== "published" && <span className="small muted"> (비공개 — 방문자에게 안 보임)</span>}
          </label>))}
    </div>
  );
}

// 색 고르기(비우면 테마 색)
function ColorInput({ value, onChange, label }) {
  const ok = /^#[0-9a-f]{6}$/i.test(value || "");
  return (
    <div className="sb-field">
      <span className="sb-field-label">{label}</span>
      <div className="row" style={{ gap: 6 }}>
        <input type="color" value={ok ? value : "#ffffff"} onChange={(e) => onChange(e.target.value)} aria-label={label} />
        <input className="input mono" style={{ width: 110 }} value={value || ""} placeholder="#ffffff" onChange={(e) => onChange(e.target.value.trim())} />
        {value && <button type="button" className="btn sm" onClick={() => onChange("")}>지우기</button>}
      </div>
    </div>
  );
}
const color = (label) => ({ type: "custom", label, render: ({ value, onChange, field }) => <ColorInput value={value} onChange={onChange} label={field.label} /> });

// ── 모든 블록 공통 '디자인' ─────────────────────────────────
const STYLE = {
  type: "object", label: "디자인",
  objectFields: {
    bg: select("배경", [["none", "없음(테마 배경)"], ["surface", "옅은 면"], ["primary", "기본 색"], ["accent", "강조 색"], ["gradient", "그라데이션"], ["dark", "어두운 면"], ["image", "사진"], ["custom", "직접 고른 색"]]),
    bgColor: color("직접 고른 배경색(배경을 '직접 고른 색'으로 할 때)"),
    text: radio("글자색", [["auto", "자동"], ["light", "흰색"], ["dark", "검은색"]]),
    bgImage: image("배경 사진(배경을 '사진'으로 할 때)"),
    overlay: radio("사진 위 어둡게", [["s", "약하게"], ["m", "보통"], ["l", "진하게"]]),
    pad: select("위아래 여백", [["none", "없음"], ["s", "작게"], ["m", "보통"], ["l", "크게"], ["xl", "아주 크게"]]),
    width: select("너비", [["narrow", "좁게(글 읽기)"], ["normal", "보통"], ["wide", "넓게"], ["full", "화면 가득"]]),
    align: radio("정렬", [["left", "왼쪽"], ["center", "가운데"], ["right", "오른쪽"]]),
    anim: select("나타날 때", [["none", "효과 없음"], ["up", "아래에서 떠오르기"], ["fade", "서서히"], ["zoom", "커지며"], ["left", "옆에서 밀려오기"]]),
    anchor: t("앵커 이름(메뉴에서 #이름 으로 이동)", { placeholder: "예: price" }),
    hide: radio("보이는 곳", [["none", "어디서나"], ["mobile", "휴대폰에서 숨김"], ["desktop", "PC에서 숨김"]]),
  },
};
const st = (o) => ({ ...B.STYLE_DEFAULT, ...o });
const withStyle = (fields) => ({ ...fields, style: STYLE });
const eyebrow = t("작은 머리말(제목 위)");
const titleF = t("제목 (==강조== 하면 색이 바뀝니다)");
const COLS = radio("한 줄에", [["2", "2개"], ["3", "3개"], ["4", "4개"]]);

const ITEM = (label, arrayFields, defaultItemProps, summaryKey) => ({ type: "array", label, arrayFields, defaultItemProps,
  getItemSummary: (i) => (i && i[summaryKey]) || label });

export const config = {
  categories: {
    layout: { title: "배치", components: ["Columns", "Box", "Spacer"] },
    top: { title: "첫 화면·행동", components: ["Hero", "CTA", "Button", "Countdown"] },
    text: { title: "글·사진·영상", components: ["Text", "Image", "Video", "Gallery"] },
    proof: { title: "신뢰·설명", components: ["Features", "Stats", "Steps", "Testimonials", "Logos"] },
    sale: { title: "강의·판매", components: ["CourseList", "PriceTable"] },
    me: { title: "소개·문의", components: ["Profile", "FAQ", "Contact"] },
  },
  root: {
    fields: { title: t("페이지 제목(브라우저 탭)") },
    render: ({ children }) => <>{children}</>,
  },
  components: {
    Hero: {
      label: "큰 제목(배너)",
      fields: withStyle({ variant: select("모양", [["center", "가운데 정렬"], ["split", "글 + 오른쪽 이미지"], ["cover", "사진을 배경으로"], ["minimal", "큰 글씨만"]]),
        eyebrow, title: titleF, subtitle: ta("설명"), buttonText: t("버튼 글자"), buttonLink: t("버튼 주소", { placeholder: "/catalog, #price, https://…" }),
        button2Text: t("둘째 버튼 글자"), button2Link: t("둘째 버튼 주소"), image: image("이미지"),
        height: radio("높이", [["auto", "내용만큼"], ["tall", "높게"], ["screen", "화면 가득"]]) }),
      defaultProps: { variant: "center", eyebrow: "온라인 클래스", title: "배우고 싶던 것을 ==오늘== 시작하세요", subtitle: "한 줄 소개를 적어 보세요.",
        buttonText: "강의 보기", buttonLink: "/catalog", button2Text: "", button2Link: "", height: "tall",
        style: st({ bg: "gradient", pad: "xl", width: "wide", align: "center", anim: "up" }) },
      render: B.Hero,
    },
    Text: {
      label: "글",
      fields: withStyle({ eyebrow, title: titleF, body: { type: "textarea", label: "본문 (## 소제목, - 목록, **굵게**, ==강조==, [글자](주소))" },
        size: radio("글자 크기", [["normal", "보통"], ["large", "크게"]]) }),
      defaultProps: { eyebrow: "", title: "", body: "내용을 적어 보세요.", size: "normal", style: st({ width: "narrow" }) }, render: B.Text,
    },
    Image: {
      label: "이미지",
      fields: withStyle({ src: image("이미지"), alt: t("대체 글(화면 낭독용)"), caption: t("설명"), link: t("누르면 갈 주소"),
        frame: select("틀", [["none", "없음"], ["rounded", "둥근 모서리"], ["shadow", "그림자"], ["browser", "브라우저 창"]]) }),
      defaultProps: { frame: "rounded", style: st({ width: "wide", align: "center" }) }, render: B.Image,
    },
    Video: { label: "영상(유튜브·비메오)", fields: withStyle({ title: t("제목"), url: t("영상 주소"), caption: t("설명") }),
      defaultProps: { url: "", style: st({ align: "center" }) }, render: B.Video },
    Gallery: {
      label: "사진 모음",
      fields: withStyle({ eyebrow, title: titleF, items: ITEM("사진", { src: image("사진"), caption: t("설명") }, { src: "", caption: "" }, "caption"),
        cols: COLS, ratio: radio("모양", [["square", "정사각"], ["wide", "가로로 긴"], ["free", "원본 그대로"]]) }),
      defaultProps: { title: "수업 풍경", items: [], cols: "3", ratio: "square", style: st({ width: "wide" }) }, render: B.Gallery,
    },
    Button: {
      label: "버튼",
      fields: withStyle({ text: t("글자"), link: t("주소", { placeholder: "/catalog 또는 https://…" }), text2: t("둘째 버튼 글자"), button2Link: t("둘째 버튼 주소") }),
      defaultProps: { text: "수강 신청", link: "/catalog", style: st({ pad: "s", align: "center", anim: "none" }) }, render: B.Button,
    },
    CTA: {
      label: "행동 유도 띠",
      fields: withStyle({ look: radio("모양", [["band", "가로 띠"], ["card", "카드"]]), title: titleF, body: ta("설명"),
        buttonText: t("버튼 글자"), buttonLink: t("버튼 주소"), button2Text: t("둘째 버튼 글자"), button2Link: t("둘째 버튼 주소") }),
      defaultProps: { look: "band", title: "지금 시작하면 ==첫 달 할인==", body: "망설이는 동안 다른 사람은 벌써 시작했어요.", buttonText: "수강 신청", buttonLink: "/store",
        style: st({ bg: "primary", align: "center", width: "wide", pad: "l" }) },
      render: B.CTA,
    },
    Countdown: {
      label: "마감 시간 세기",
      fields: withStyle({ title: titleF, target: t("마감 일시", { placeholder: "2027-01-31 18:00" }), body: ta("설명"), endedText: t("마감 뒤 문구"),
        buttonText: t("버튼 글자"), buttonLink: t("버튼 주소") }),
      defaultProps: { title: "얼리버드 ==마감==까지", target: "", body: "", endedText: "모집이 마감되었습니다", buttonText: "지금 신청", buttonLink: "/store",
        style: st({ bg: "dark", align: "center", pad: "l" }) },
      render: B.Countdown,
    },
    Columns: {
      label: "칸 나누기",
      fields: withStyle({ layout: select("칸", [["1-1", "반반"], ["2-1", "넓게 + 좁게"], ["1-2", "좁게 + 넓게"], ["3-2", "6 : 4"], ["1-1-1", "3칸"], ["1-1-1-1", "4칸"]]),
        gap: radio("칸 사이", [["s", "좁게"], ["m", "보통"], ["l", "넓게"]]), valign: radio("세로 맞춤", [["top", "위"], ["center", "가운데"]]),
        col1: { type: "slot", label: "첫째 칸" }, col2: { type: "slot", label: "둘째 칸" }, col3: { type: "slot", label: "셋째 칸" }, col4: { type: "slot", label: "넷째 칸" } }),
      defaultProps: { layout: "1-1", gap: "m", valign: "center", col1: [], col2: [], col3: [], col4: [], style: st({ width: "wide", anim: "none" }) },
      render: B.Columns,
    },
    Box: {
      label: "상자(배경 있는 묶음)",
      fields: withStyle({ look: radio("모양", [["card", "카드"], ["outline", "테두리"], ["tint", "옅은 색"], ["glass", "유리"]]), content: { type: "slot", label: "안에 넣을 블록" } }),
      defaultProps: { look: "card", content: [], style: st({ pad: "s", anim: "none" }) }, render: B.Box,
    },
    CourseList: {
      label: "강의 목록",
      fields: withStyle({ eyebrow, title: titleF, courseIds: { type: "custom", label: "강의", render: ({ value, onChange }) => <CoursePicker value={value} onChange={onChange} /> },
        limit: { type: "number", label: "최대 개수", min: 1, max: 24 }, look: radio("모양", [["cards", "카드"], ["list", "목록"]]) }),
      defaultProps: { eyebrow: "COURSES", title: "강의", courseIds: "", limit: 6, look: "cards", style: st({ width: "wide" }) }, render: B.CourseList,
    },
    PriceTable: {
      label: "가격표",
      fields: withStyle({ eyebrow, title: titleF, items: ITEM("항목", { name: t("이름"), price: t("가격", { placeholder: "99,000원" }), period: t("기간", { placeholder: "/ 3개월" }),
        features: ta("포함 내용(한 줄에 하나)"), buttonText: t("버튼 글자"), buttonLink: t("버튼 주소"), highlight: radio("강조", [["no", "보통"], ["yes", "추천"]]) },
      { name: "기본", price: "", period: "", features: "", buttonText: "신청", buttonLink: "/store", highlight: "no" }, "name") }),
      defaultProps: { eyebrow: "PRICING", title: "수강료", items: [
        { name: "베이직", price: "49,000원", period: "/ 1개월", features: "전 강의 수강\n질문 게시판", buttonText: "신청", buttonLink: "/store", highlight: "no" },
        { name: "프로", price: "99,000원", period: "/ 3개월", features: "전 강의 수강\n질문 게시판\n과제 피드백", buttonText: "신청", buttonLink: "/store", highlight: "yes" }],
      style: st({ width: "wide", align: "center" }) },
      render: B.PriceTable,
    },
    Features: {
      label: "특징",
      fields: withStyle({ eyebrow, title: titleF, cols: COLS, look: radio("모양", [["cards", "카드"], ["plain", "깔끔"], ["icons", "큰 아이콘"]]),
        items: ITEM("칸", { icon: t("아이콘(이모지)", { placeholder: "🚀" }), title: t("제목"), body: ta("설명") }, { icon: "✨", title: "특징", body: "" }, "title") }),
      defaultProps: { eyebrow: "WHY", title: "이런 점이 ==달라요==", cols: "3", look: "cards", items: [
        { icon: "⏰", title: "언제든", body: "원하는 시간에 수강" }, { icon: "💬", title: "바로 질문", body: "모르는 건 바로 물어보기" }, { icon: "🛠️", title: "실습 중심", body: "따라 하며 익히기" }],
      style: st({ width: "wide" }) },
      render: B.Features,
    },
    Stats: {
      label: "숫자 강조",
      fields: withStyle({ eyebrow, title: titleF, look: radio("모양", [["big", "큰 숫자"], ["cards", "카드"]]),
        items: ITEM("숫자", { value: t("숫자", { placeholder: "1,200명" }), label: t("설명") }, { value: "100", label: "" }, "label") }),
      defaultProps: { title: "", look: "big", items: [{ value: "1,200명", label: "누적 수강생" }, { value: "4.9점", label: "평균 만족도" }, { value: "92%", label: "완강률" }],
        style: st({ width: "wide", align: "center" }) },
      render: B.Stats,
    },
    Steps: {
      label: "단계",
      fields: withStyle({ eyebrow, title: titleF, look: radio("모양", [["timeline", "세로 흐름"], ["row", "가로 나열"]]),
        items: ITEM("단계", { title: t("제목"), body: ta("설명") }, { title: "단계", body: "" }, "title") }),
      defaultProps: { eyebrow: "HOW", title: "수강은 이렇게", look: "row", items: [{ title: "신청", body: "원하는 과정을 고르세요" }, { title: "수강", body: "영상으로 배우고" }, { title: "실습", body: "과제로 내 것으로" }],
        style: st({ width: "wide" }) },
      render: B.Steps,
    },
    Testimonials: {
      label: "수강 후기",
      fields: withStyle({ eyebrow, title: titleF, look: radio("모양", [["grid", "여러 개"], ["spotlight", "하나 크게"]]),
        items: ITEM("후기", { quote: ta("후기"), name: t("이름"), role: t("설명(예: 3기 수강생)"), photo: image("사진"), rating: select("별점", [["0", "없음"], ["5", "★★★★★"], ["4", "★★★★"], ["3", "★★★"]]) },
          { quote: "", name: "", role: "", rating: "5" }, "name") }),
      defaultProps: { eyebrow: "REVIEWS", title: "수강생 이야기", look: "grid", items: [{ quote: "후기를 적어 보세요.", name: "수강생", role: "", rating: "5" }],
        style: st({ width: "wide", bg: "surface" }) },
      render: B.Testimonials,
    },
    Logos: {
      label: "로고 줄",
      fields: withStyle({ title: t("머리말"), gray: radio("색", [["yes", "회색으로"], ["no", "원래 색"]]), items: ITEM("로고", { src: image("로고"), alt: t("이름") }, { src: "", alt: "" }, "alt") }),
      defaultProps: { title: "함께한 곳", gray: "yes", items: [], style: st({ width: "wide", align: "center", pad: "s" }) }, render: B.Logos,
    },
    Profile: {
      label: "강사 소개",
      fields: withStyle({ layout: radio("배치", [["side", "사진 옆에 글"], ["center", "가운데"]]), photo: image("사진"), role: t("한 줄 소개"), name: t("이름"),
        bio: ta("소개(서식 가능)"), career: ta("경력(한 줄에 하나)") }),
      defaultProps: { layout: "side", name: "강사 이름", role: "INSTRUCTOR", bio: "", career: "", style: st({}) }, render: B.Profile,
    },
    FAQ: {
      label: "자주 묻는 질문",
      fields: withStyle({ eyebrow, title: titleF, items: ITEM("질문", { q: t("질문"), a: ta("답") }, { q: "", a: "" }, "q") }),
      defaultProps: { eyebrow: "FAQ", title: "자주 묻는 질문", items: [{ q: "수강 기간은 얼마나 되나요?", a: "" }], style: st({ width: "narrow" }) }, render: B.FAQ,
    },
    Contact: {
      label: "문의",
      fields: withStyle({ title: t("제목"), body: ta("안내"), phone: t("전화"), email: t("이메일"), kakao: t("카카오톡 채널 주소"), address: t("주소") }),
      defaultProps: { title: "문의", body: "", style: st({ width: "narrow", bg: "surface" }) }, render: B.Contact,
    },
    Spacer: { label: "빈 칸·구분선", fields: { size: select("높이", [["s", "작게"], ["m", "보통"], ["l", "크게"]]), line: radio("선", [["none", "없음"], ["line", "가는 선"], ["dots", "점 세 개"]]) },
      defaultProps: { size: "m", line: "none" }, render: B.Spacer },
  },
};

// 편집기 미리보기: 블록마다 자기 id 를 알려 줘서 화면의 글을 두 번 눌러 바로 고칠 수 있게 한다(blocks.jsx 의 E)
for (const c of Object.values(config.components)) {
  const R = c.render;
  c.render = (props) => <B.IdCtx.Provider value={props.id}><R {...props} /></B.IdCtx.Provider>;
}
