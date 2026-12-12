// 기록해 학교·교사용 영상의 기능 시연 장면.
// 좌표는 캡처 화면의 CSS px(가로 1440). R("...") 은 capture_recordhae.mjs 가 기록한 실제 요소 위치,
// R("...", shot) 은 화면 일부만 찍은 캡처(스크롤된 상태)에 맞춘 위치다.
import React from "react";
import { Cursor, Highlight, Typing } from "../components/Overlays";
import type { Rect, SceneT } from "../lib";
import { timing } from "../school/Demo";
import { H, R, Spec } from "./Demo";

const Z = (x: number, y: number, z: number) => ({ x, y, z });
const span = (a: Rect, b: Rect): Rect => ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y),
  w: Math.max(a.x + a.w, b.x + b.w) - Math.min(a.x, b.x), h: Math.max(a.y + a.h, b.y + b.h) - Math.min(a.y, b.y) });
const mid = (r: Rect) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 });
const cy = (r: Rect) => r.y + r.h / 2;
type SpecFn = (s: SceneT) => Spec;

const C1 = "01 기록해 소개", C2 = "02 학생의 기록 활동", C3 = "03 자기소개서 작성",
  C4 = "04 선생님의 활용", C5 = "05 학교 도입·이용권";

/* ── 01 ── */
const landing: SpecFn = (s) => {
  const { L, D } = timing(s);
  return {
    chapter: C1, icon: "link", title: "diary.ggm.kr", who: "누구나 · 로그인 전 화면",
    desc: "기록해 첫 화면. 계정은 우리동네 직업계고 계정과 함께 씁니다.",
    use: "일지 작성과 선생님께 제출은 무료, 자기소개서는 이용권(학교 신청 또는 개인 구매)이 필요합니다.",
    layers: [
      { shot: "prod_landing", prod: true, start: 0,
        cam: [{ f: 0, y: 450, z: 1 }, { f: L(1), y: 450, z: 1 }, { f: L(1) + 60, y: 1250, z: 1 }, { f: L(2) - 30, y: 1350, z: 1 }, { f: L(2) + 10, y: 450, z: 1 }, { f: D, y: 420, z: 1.1 }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 115, y: 445, w: 200, h: 24 }} from={L(2) + 16} to={D} pad={8} dim={0.15} /> },
    ],
  };
};

/* ── 02 학생 ── */
const s_home: SpecFn = (s) => {
  const { L, D } = timing(s);
  const hero = R("home.hero"), mat = R("home.materials");
  return {
    chapter: C2, icon: "home", title: "학생 홈", who: "학생",
    desc: "오늘의 기록을 바로 시작하고, 쌓인 기록과 선생님 한마디를 확인합니다.",
    steps: [{ label: "수업일지·학교생활일지 쓰기", at: 0 }, { label: "기록 수·연속 기록·선생님 한마디", at: L(1) }, { label: "자기소개서 문항별 재료", at: L(2) }],
    layers: [
      { shot: "home", start: 0,
        cam: [{ f: 0, ...Z(720, 330, 1.2) }, { f: L(1), ...Z(720, 330, 1.2) }, { f: L(1) + 30, ...Z(560, 380, 1.5) }, { f: L(2) - 10, ...Z(560, 380, 1.5) }, { f: L(2) + 20, ...Z(720, 900, 1.05) }, { f: D, ...Z(720, 960, 1.05) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={span(R("home.write"), { x: 260, y: 341, w: 160, h: 48 })} from={20} to={L(1) - 4} pad={8} dim={0.15} />
          <Highlight m={m} frame={f} r={{ x: 120, y: 392, w: 520, h: 52 }} from={L(1) + 20} to={L(2) - 4} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={{ x: mat.x, y: mat.y - 40, w: mat.w, h: 760 }} from={L(2) + 26} to={D} pad={10} dim={0.12} />
        </>) },
    ],
  };
};

const s_lesson: SpecFn = (s) => {
  const { L, E, D } = timing(s);
  const subj = R("lesson.subject"), title = R("lesson.title"), f1 = R("lesson.f1"), f2 = R("lesson.f2"), sol = R("lesson.solved"), res = R("lesson.resume"), save = R("lesson.save");
  const typeAt = 30, filled = 110, click = D - 40;
  return {
    chapter: C2, icon: "book", title: "수업일지 쓰기", who: "학생 · 무료",
    desc: "교과를 고르고, 수업에서 배운 것과 어려웠던 점을 남깁니다.",
    steps: [{ label: "교과 선택 · 제목", at: 0 }, { label: "수업 내용 · 느낀 점", at: filled }, { label: "해결 못 한 내용 / 해결한 내용", at: L(1) }, { label: "자기소개서 항목 연결 → 저장", at: L(2) }],
    layers: [
      { shot: "lesson_empty", start: 0, cam: [{ f: 0, ...Z(720, 330, 1.3) }],
        overlay: (m, f) => (<>
          <Typing m={m} frame={f} r={title} text="리스트 정렬 방법 비교하기" from={typeAt} cps={9} fontSize={20} />
          <Cursor m={m} frame={f} show={[0, filled + 4]} keys={[{ f: 0, x: 1000, y: 420 }, { f: typeAt - 6, x: title.x + 60, y: title.y + 18, click: true }]} />
        </>) },
      { shot: "lesson_filled", start: filled, fade: 8,
        cam: [{ f: filled, ...Z(720, 330, 1.3) }, { f: filled + 30, ...Z(720, 470, 1.15) }, { f: L(1) - 10, ...Z(720, 470, 1.15) }, { f: L(1) + 25, ...Z(720, cy(sol) - 80, 1.15) }, { f: L(2) - 10, ...Z(720, cy(sol) - 80, 1.15) }, { f: L(2) + 25, ...Z(720, cy(res) + 60, 1.0) }, { f: D, ...Z(720, cy(res) + 120, 1.0) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={span(subj, title)} from={filled} to={filled + 40} pad={8} dim={0.12} />
          <Highlight m={m} frame={f} r={span(f1, f2)} from={filled + 36} to={L(1) - 4} pad={8} dim={0.15} />
          <Highlight m={m} frame={f} r={{ x: sol.x, y: sol.y - 300, w: sol.w, h: 760 }} from={L(1) + 20} to={L(2) - 4} pad={8} dim={0.15} />
          <Highlight m={m} frame={f} r={res} from={L(2) + 26} to={click - 6} pad={8} dim={0.15} />
          <Cursor m={m} frame={f} show={[click - 30, D]} keys={[{ f: click - 30, x: 900, y: cy(res) }, { f: click, ...mid(save), click: true }]} />
        </>) },
    ],
  };
};

const s_diary: SpecFn = (s) => {
  const { L, D } = timing(s);
  const f1 = R("diary.f1"), res = R("diary.resume");
  return {
    chapter: C2, icon: "pen", title: "학교생활일지 쓰기", who: "학생 · 무료",
    desc: "기억에 남는 활동, 그 이유, 얻은 교훈, 실천할 점을 질문에 답하듯 적습니다.",
    steps: [{ label: "네 가지 질문에 답하기", at: 0 }, { label: "자기소개서 항목 연결", at: L(1) }],
    layers: [
      { shot: "diary_filled", start: 0,
        cam: [{ f: 0, ...Z(720, 520, 1.12) }, { f: L(0) + 120, ...Z(720, 700, 1.12) }, { f: L(1), ...Z(720, 760, 1.12) }, { f: L(1) + 30, ...Z(720, cy(res), 1.0) }, { f: D, ...Z(720, cy(res) + 40, 1.0) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: f1.x, y: f1.y - 30, w: f1.w, h: 760 }} from={14} to={L(1) - 4} pad={8} dim={0.12} />
          <Highlight m={m} frame={f} r={res} from={L(1) + 30} to={D} pad={8} dim={0.15} />
        </>) },
    ],
  };
};

const s_submit: SpecFn = (s) => {
  const { L, D } = timing(s);
  const spell = R("detail.spell"), sub = R("detail.submit");
  const det = 90, click = L(1) + 70, done = click + 12;
  return {
    chapter: C2, icon: "check", title: "고치기 · 선생님께 제출", who: "학생 · 무료",
    desc: "저장한 일지는 언제든 고칠 수 있고, 선생님께 제출해 읽게 합니다.",
    steps: [{ label: "내 기록에서 일지 열기", at: 0 }, { label: "맞춤법 살펴보기", at: det + 20 }, { label: "선생님께 제출(재학생 인증 필요)", at: L(1) }, { label: "공유 링크(로그인 없이 읽기)", at: L(2) }],
    use: "제출은 재학생 인증을 받은 학생만 할 수 있습니다.",
    layers: [
      { shot: "journals", start: 0, cam: [{ f: 0, ...Z(720, 450, 1.1) }],
        overlay: (m, f) => <Cursor m={m} frame={f} keys={[{ f: 0, x: 900, y: 600 }, { f: det - 6, x: 400, y: 640, click: true }]} /> },
      { shot: "journal_detail", start: det, fade: 8,
        cam: [{ f: det, ...Z(720, 330, 1.15) }, { f: det + 40, ...Z(720, 2560, 1.25) }, { f: done, ...Z(720, 2560, 1.25) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={spell} from={det + 46} to={L(1) - 4} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={sub} from={L(1)} to={done} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[L(1) - 10, done + 2]} keys={[{ f: L(1) - 10, x: 900, y: 2500 }, { f: click, ...mid(sub), click: true }]} />
        </>) },
      { shot: "journal_submitted", start: done, fade: 8,
        cam: [{ f: done, ...Z(720, 300, 1.35) }, { f: L(2) - 6, ...Z(720, 300, 1.35) }, { f: L(2) + 26, ...Z(720, 2760, 1.25) }, { f: D, ...Z(720, 2770, 1.25) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: 359, y: 92, w: 722, h: 92 }} from={done + 8} to={L(2) - 4} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={{ x: 359, y: 2737, w: 722, h: 146 }} from={L(2) + 28} to={D} pad={6} dim={0.15} />
        </>) },
    ],
  };
};

const s_feedback: SpecFn = (s) => {
  const { D } = timing(s);
  return {
    chapter: C2, icon: "chat", title: "선생님 한마디 받기", who: "학생",
    desc: "선생님이 남긴 한마디가 그 일지 맨 위에 보입니다.",
    layers: [
      { shot: "journal_feedback", start: 0, cam: [{ f: 0, ...Z(720, 300, 1.2) }, { f: D, ...Z(720, 260, 1.45) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 361, y: 142, w: 720, h: 116 }} from={14} to={D} pad={6} dim={0.18} /> },
    ],
  };
};

/* ── 03 자기소개서 ── */
const cl_lock: SpecFn = (s) => {
  const { L, D } = timing(s);
  const box = R("lock.box"), code = R("lock.code");
  const typeAt = L(1) + 30, filled = typeAt + 80, click = filled + 24, done = click + 14;
  const btn = { x: code.x, y: 505, w: code.w, h: 45 };
  return {
    chapter: C3, icon: "key", title: "이용권 확인 · 코드 입력", who: "학생",
    desc: "이용권이 없으면 자기소개서 대신 등록 코드 입력 화면이 나옵니다.",
    steps: [{ label: "자기소개서 메뉴 열기", at: 0 }, { label: "학교에서 받은 코드 입력", at: L(1) }, { label: "등록 → 학년·반 자동 배정", at: filled }],
    use: "일지 작성과 선생님께 제출은 코드 없이도 계속 무료입니다.",
    layers: [
      { shot: "cl_locked", start: 0, mask: "mask.locked", cam: [{ f: 0, ...Z(720, 420, 1.15) }, { f: L(1), ...Z(720, mid(box).y, 1.45) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={box} from={20} to={L(1)} pad={8} dim={0.15} />
          <Typing m={m} frame={f} r={code} text="GSA2-3BAN" from={typeAt} cps={7} fontSize={17} />
          <Cursor m={m} frame={f} show={[L(1) - 10, filled + 4]} keys={[{ f: L(1) - 10, x: 1100, y: 600 }, { f: typeAt - 6, x: code.x + 80, y: code.y + 24, click: true }]} />
        </>) },
      { shot: "cl_code_filled", start: filled, fade: 4, mask: "mask.code_filled", cam: [{ f: filled, ...Z(720, mid(box).y, 1.45) }],
        overlay: (m, f) => <Cursor m={m} frame={f} keys={[{ f: filled, x: code.x + 80, y: code.y + 24 }, { f: click, ...mid(btn), click: true }]} /> },
      { shot: "cl_code_done", start: done, cam: [{ f: done, ...Z(720, 300, 1.25) }, { f: D, ...Z(720, 300, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 120, y: 90, w: 1200, h: 110 }} from={done + 10} to={D} pad={6} dim={0.12} /> },
    ],
  };
};

const cl_personal: SpecFn = (s) => {
  const { L, D } = timing(s);
  const plans = R("sub.plans"), method = R("sub.method"), guard = R("sub.guardian"), btn = R("sub.button");
  const filled = L(1) - 10, click = L(2) + 120, done = click + 12;
  return {
    chapter: C3, icon: "user", title: "개인 이용권 구매", who: "학생 · 학교 코드가 없을 때",
    desc: "학교·선생님 없이 학생이 직접 이용권을 사서 자기소개서를 씁니다.",
    steps: [{ label: "이용권 화면 열기", at: 0 }, { label: "기간 고르기(1·6·12개월)", at: filled }, { label: "결제 방법 · 보호자 동의", at: L(2) - 10 }, { label: "결제(카드) 또는 입금 신청(계좌)", at: click - 20 }],
    use: "결제 방법(카드·계좌 입금)은 운영 설정을 따릅니다. 시연 화면에서는 계좌 입금만 켜져 있습니다.",
    layers: [
      { shot: "sub_top", start: 0, mask: "mask.sub_top", cam: [{ f: 0, ...Z(720, 450, 1.05) }, { f: filled - 20, ...Z(870, 560, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={R("sub.form")} from={20} to={filled} pad={8} dim={0.12} /> },
      { shot: "sub_filled", start: filled, fade: 10, mask: "mask.sub_filled",
        cam: [{ f: filled, ...Z(870, 560, 1.3) }, { f: L(2) - 10, ...Z(870, 560, 1.3) }, { f: L(2) + 20, ...Z(870, 760, 1.3) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={plans} from={filled + 10} to={L(1) + 120} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={method} from={L(1) + 120} to={L(2) - 6} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={span(guard, { x: guard.x, y: guard.y - 90, w: guard.w, h: 10 })} from={L(2) + 20} to={click - 10} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[click - 40, done]} keys={[{ f: click - 40, x: 1000, y: 700 }, { f: click, ...mid(btn), click: true }]} />
        </>) },
      { shot: "sub_bank", start: done, fade: 8, mask: "mask.sub_bank", cam: [{ f: done, ...Z(870, 560, 1.3) }, { f: L(3) - 10, ...Z(870, 600, 1.3) }, { f: L(3) + 20, ...Z(720, R("sub.orders").y + R("sub.orders").h / 2 - 100, 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: 667, y: 450, w: 413, h: 250 }} from={done + 10} to={L(3)} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={R("sub.orders")} from={L(3) + 20} to={D} pad={6} dim={0.12} />
        </>) },
    ],
  };
};

const cl_edit: SpecFn = (s) => {
  const { L, D } = timing(s);
  const toMat = L(1) - 10, view = L(2) - 6, ins = L(2) + 90;
  const mat = R("cl.mat", "cl_materials"), conf = R("cl.conflict", "cl_materials");
  const vbtn = R("cl.mat_view", "cl_viewer"), ibtn = R("cl.mat_insert", "cl_inserted"), toast = R("cl.toast", "cl_inserted"), text = R("cl.conflict_text", "cl_inserted");
  return {
    chapter: C3, icon: "doc", title: "항목별로 쓰기", who: "학생 · 이용권",
    desc: "13개 항목 중 쓸 항목을 고르면, 그 항목에 쓸 만한 내 기록이 옆에 나옵니다.",
    steps: [{ label: "항목 고르기", at: 0 }, { label: "이 항목에 쓸 만한 내 기록", at: toMat }, { label: "기록 보기로 원문 확인", at: view }, { label: "본문에 넣기 → 알림", at: ins }],
    layers: [
      { shot: "cl_edit", start: 0, cam: [{ f: 0, ...Z(720, 450, 1) }, { f: toMat - 20, ...Z(720, 1100, 1) }] },
      { shot: "cl_materials", start: toMat, fade: 10, cam: [{ f: toMat, ...Z(720, 450, 1.0) }, { f: toMat + 40, ...Z(860, 470, 1.25) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={conf} from={toMat + 6} to={toMat + 60} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={{ x: mat.x, y: 120, w: mat.w, h: 780 }} from={toMat + 50} to={view} pad={8} dim={0.15} />
          <Cursor m={m} frame={f} show={[view - 30, view + 8]} keys={[{ f: view - 30, x: 1000, y: 700 }, { f: view, ...mid(vbtn), click: true }]} />
        </>) },
      { shot: "cl_viewer", start: view + 8, fade: 8, cam: [{ f: view, ...Z(720, 450, 1.0) }] },
      { shot: "cl_inserted", start: ins, fade: 6, cam: [{ f: ins, ...Z(860, 470, 1.25) }, { f: ins + 50, ...Z(760, 600, 1.15) }],
        overlay: (m, f) => (<>
          <Cursor m={m} frame={f} show={[ins - 2, ins + 30]} keys={[{ f: ins - 2, ...mid(ibtn) }, { f: ins + 2, ...mid(ibtn), click: true }]} />
          <Highlight m={m} frame={f} r={toast} from={ins + 10} to={D} pad={6} dim={0.1} />
          <Highlight m={m} frame={f} r={text} from={ins + 30} to={D} pad={6} dim={0.0} />
        </>) },
    ],
  };
};

const cl_ai: SpecFn = (s) => {
  const { L, D } = timing(s);
  const pickAt = L(2) - 10, essAt = L(3) - 40, insAt = L(3) + 120;
  const ai = R("cl.mat_ai", "cl_materials"), gen = R("cl.gen", "cl_picked"), ess = R("cl.essay", "cl_essay"), toast = R("cl.toast2", "cl_essay_inserted");
  return {
    chapter: C3, icon: "sparkle", title: "AI 경험 정리 · 초안", who: "학생 · 이용권 + AI 이용 동의",
    desc: "일지를 경험 단위로 정리하고, 학생이 고른 기록만 근거로 초안을 만듭니다.",
    steps: [{ label: "AI로 경험 분석", at: L(1) - 10 }, { label: "초안 재료로 고르기", at: pickAt }, { label: "고른 기록으로 초안 만들기", at: pickAt + 60 }, { label: "확인 후 본문에 넣고 고쳐 쓰기", at: essAt }],
    use: "AI 초안은 참고용입니다. 원문에 없는 내용이 있는지 확인하고, 학생이 직접 고쳐 씁니다.",
    ai: [L(1) - 10, D],
    layers: [
      { shot: "cl_materials", start: 0, cam: [{ f: 0, ...Z(860, 470, 1.25) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={ai} from={20} to={L(1) + 10} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[L(1) - 40, L(1) + 12]} keys={[{ f: L(1) - 40, x: 1000, y: 750 }, { f: L(1), ...mid(ai), click: true }]} />
        </>) },
      { shot: "cl_analysis", start: L(1) + 10, fade: 10, cam: [{ f: L(1), ...Z(980, 520, 1.3) }, { f: pickAt, ...Z(980, 620, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 900, y: 580, w: 320, h: 320 }} from={L(1) + 30} to={pickAt} pad={6} dim={0.12} /> },
      { shot: "cl_picked", start: pickAt, fade: 8, cam: [{ f: pickAt, ...Z(980, cy(gen) - 120, 1.3) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={gen} from={pickAt + 20} to={essAt} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[pickAt + 30, essAt]} keys={[{ f: pickAt + 30, x: 1100, y: cy(gen) - 80 }, { f: essAt - 20, ...mid(gen), click: true }]} />
        </>) },
      { shot: "cl_essay", start: essAt, fade: 10, cam: [{ f: essAt, ...Z(1000, cy(ess), 1.35) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={ess} from={essAt + 14} to={insAt} pad={6} dim={0.15} /> },
      { shot: "cl_essay_inserted", start: insAt, fade: 6, cam: [{ f: insAt, ...Z(1000, cy(ess), 1.35) }, { f: insAt + 40, ...Z(760, 650, 1.1) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={toast} from={insAt + 8} to={D} pad={6} dim={0.12} /> },
    ],
  };
};

const cl_finish: SpecFn = (s) => {
  const { L, D } = timing(s);
  const str = R("cl.polish_item", "cl_polish"), rv = R("cl.review_box"), dl = R("cl.download", "cl_download");
  return {
    chapter: C3, icon: "download", title: "다듬기 · 검토 · 저장", who: "학생 · 이용권",
    desc: "말투를 서류에 맞게 다듬고, 전체 검토로 고칠 부분을 확인한 뒤 파일로 받습니다.",
    steps: [{ label: "말투 다듬기", at: 0 }, { label: "전체 검토(피드백)", at: L(1) }, { label: "저장 · 복사 · 이미지 · 파일로 받기", at: L(2) }],
    use: "말투 다듬기와 전체 검토는 정해진 규칙으로 점검하며, 문장을 대신 지어 쓰지 않습니다.",
    layers: [
      { shot: "cl_polish", start: 0, cam: [{ f: 0, ...Z(560, 450, 1.25) }, { f: L(1) - 10, ...Z(560, 520, 1.25) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: 245, y: 155, w: 614, h: 105 }} from={10} to={60} pad={6} dim={0.1} />
          <Highlight m={m} frame={f} r={{ x: 245, y: 308, w: 614, h: 170 }} from={60} to={L(1)} pad={6} dim={0.12} />
        </>) },
      { shot: "cl_review", start: L(1), fade: 10, cam: [{ f: L(1), ...Z(560, cy(rv), 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={rv} from={L(1) + 16} to={L(2)} pad={6} dim={0.12} /> },
      { shot: "cl_download", start: L(2), fade: 10, cam: [{ f: L(2), ...Z(720, cy(dl) + 80, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: dl.x, y: dl.y, w: 240, h: 230 }} from={L(2) + 30} to={D} pad={8} dim={0.12} /> },
    ],
  };
};

/* ── 04 선생님 ── */
const t_home: SpecFn = (s) => {
  const { L, D } = timing(s);
  const todos = R("th.todos"), cards = R("th.cards"), recent = R("th.recent"), seat = R("th.seat");
  return {
    chapter: C4, icon: "home", title: "선생님 홈", who: "선생님",
    desc: "로그인하면 지금 챙길 일과 내 학급 현황이 먼저 보입니다.",
    steps: [{ label: "살펴보실 것: 인증 신청·한마디 대기·미제출 학생", at: L(1) - 10 }, { label: "내 학급 학생 · 최근 제출된 일지", at: L(2) - 10 }, { label: "학교 이용권 좌석 · 등록 코드", at: L(2) + 120 }],
    layers: [
      { shot: "t_home", start: 0,
        cam: [{ f: 0, ...Z(720, 450, 1.05) }, { f: L(1), ...Z(720, cy(todos) + 40, 1.2) }, { f: L(2) - 10, ...Z(720, cy(todos) + 60, 1.2) }, { f: L(2) + 20, ...Z(720, 800, 1.1) }, { f: L(2) + 120, ...Z(720, 960, 1.1) }, { f: D, ...Z(720, 1000, 1.1) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={todos} from={L(1)} to={L(2) - 6} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={span(cards, recent)} from={L(2) + 16} to={L(2) + 120} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={seat} from={L(2) + 130} to={D} pad={6} dim={0.12} />
        </>) },
    ],
  };
};

const t_verify: SpecFn = (s) => {
  const { L, D } = timing(s);
  const q = R("verify.search"), res = R("verify.result"), list = R("verify.list"), pend = R("verify.pending");
  const typeAt = 40, found = typeAt + 70, click = found + 40, done = click + 12, appr = L(2) + 60;
  return {
    chapter: C4, icon: "check", title: "재학생 인증", who: "선생님",
    desc: "우리 학교 학생을 찾아 인증하면 내 학급 학생이 되고, 일지를 제출할 수 있습니다.",
    steps: [{ label: "이름·이메일·휴대폰번호로 찾기", at: 0 }, { label: "재학생 인증 → 내 학급", at: click }, { label: "인증 신청 승인·거절", at: L(2) }],
    use: "인증 해제는 그 학생을 인증한 선생님만 할 수 있습니다.",
    layers: [
      { shot: "verify", start: 0, cam: [{ f: 0, ...Z(720, 560, 1.15) }],
        overlay: (m, f) => (<>
          <Typing m={m} frame={f} r={q} text="한가상" from={typeAt} cps={4} fontSize={16} />
          <Cursor m={m} frame={f} show={[0, found + 2]} keys={[{ f: 0, x: 1000, y: 400 }, { f: typeAt - 6, x: q.x + 120, y: q.y + 24, click: true }]} />
        </>) },
      { shot: "verify_search", start: found, fade: 6, cam: [{ f: found, ...Z(720, 560, 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={res} from={found + 6} to={click + 4} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} keys={[{ f: found, x: q.x + 120, y: q.y + 24 }, { f: click, x: res.x + res.w - 70, y: res.y + 24, click: true }]} />
        </>) },
      { shot: "verify_done", start: done, fade: 8, cam: [{ f: done, ...Z(720, 560, 1.15) }, { f: L(1) + 40, ...Z(720, 900, 1.05) }, { f: L(2) - 10, ...Z(720, 900, 1.05) }, { f: L(2) + 20, ...Z(720, 560, 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={R("verify.msg")} from={done + 6} to={L(1) + 40} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={list} from={L(1) + 50} to={L(2) - 6} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={{ x: 120, y: 470, w: 1200, h: 134 }} from={L(2) + 20} to={appr} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[L(2) + 10, appr + 4]} keys={[{ f: L(2) + 10, x: 1000, y: 700 }, { f: appr - 8, x: 1240, y: 545, click: true }]} />
        </>) },
      { shot: "verify_approved", start: appr, fade: 8, cam: [{ f: appr, ...Z(720, 560, 1.15) }, { f: D, ...Z(720, 600, 1.15) }] },
    ],
  };
};

const t_records: SpecFn = (s) => {
  const { L, D } = timing(s);
  const card = R("students.card"), sum = R("students.summary"), fb = R("detail.fb");
  const det = L(1) - 10, typed = L(2) - 20, save = L(2) + 90;
  return {
    chapter: C4, icon: "book", title: "학생 기록 · 한마디", who: "선생님",
    desc: "학생별로 제출된 일지를 원문 그대로 읽고, 학생에게 한마디를 남깁니다.",
    steps: [{ label: "학생 카드: 제출 수·답변 대기", at: 0 }, { label: "제출된 일지 읽기", at: det }, { label: "학생에게 한마디 남기기", at: typed }],
    layers: [
      { shot: "students", start: 0, cam: [{ f: 0, ...Z(720, 450, 1.05) }, { f: 40, ...Z(720, 520, 1.2) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={sum} from={20} to={L(0) + 120} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={card} from={L(0) + 120} to={det} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[det - 40, det + 4]} keys={[{ f: det - 40, x: 1000, y: 800 }, { f: det - 4, ...mid(card), click: true }]} />
        </>) },
      { shot: "student_fb_typed", start: det, fade: 10, cam: [{ f: det, ...Z(720, 450, 1.05) }, { f: typed - 20, ...Z(720, 520, 1.05) }, { f: typed + 10, ...Z(720, cy(fb), 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: 139, y: 380, w: 1162, h: 260 }} from={det + 20} to={typed - 4} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={fb} from={typed + 10} to={save} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[save - 30, save + 6]} keys={[{ f: save - 30, x: 900, y: cy(fb) }, { f: save, x: 210, y: fb.y + fb.h + 52, click: true }]} />
        </>) },
      { shot: "student_fb_done", start: save + 6, fade: 6, cam: [{ f: save, ...Z(720, cy(fb), 1.15) }, { f: D, ...Z(720, cy(fb), 1.18) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 139, y: fb.y - 50, w: 1162, h: fb.h + 120 }} from={save + 14} to={D} pad={6} dim={0.12} /> },
    ],
  };
};

/* ── 05 학교 ── */
const school_home: SpecFn = (s) => {
  const { L, D } = timing(s);
  return {
    chapter: C5, icon: "building", title: "우리 학교 현황", who: "학교 계정",
    desc: "이용권 좌석, 재학생 인증, 최근 일지·제출 현황을 한 화면에서 봅니다.",
    layers: [
      { shot: "school_home", start: 0, mask: "mask.school_home",
        cam: [{ f: 0, ...Z(720, 450, 1.05) }, { f: L(1), ...Z(720, 450, 1.05) }, { f: L(1) + 30, ...Z(720, 640, 1.15) }, { f: D, ...Z(720, 700, 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: 265, y: 392, w: 905, h: 160 }} from={L(1) + 20} to={L(1) + 110} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={{ x: 265, y: 585, w: 905, h: 325 }} from={L(1) + 110} to={D} pad={6} dim={0.12} />
        </>) },
    ],
  };
};

const seats_order: SpecFn = (s) => {
  const { L, D } = timing(s);
  const form = R("order.form");
  const filled = 60, done = L(1) - 20;
  return {
    chapter: C5, icon: "building", title: "이용권 신청", who: "학교 계정",
    desc: "이용할 학생 수를 적어 신청하고, 안내된 계좌로 입금합니다.",
    steps: [{ label: "이용 인원·메모·입금자명", at: 0 }, { label: "신청 → 입금 계좌 안내", at: done }, { label: "운영진 확인·승인 → 1년 좌석", at: L(1) + 40 }],
    use: "금액은 신청 화면에서 계산됩니다. 테스트 환경 값이라 영상에서는 가렸습니다.",
    layers: [
      { shot: "seats_orders", start: 0, mask: "mask.seats_orders", cam: [{ f: 0, ...Z(720, 560, 1.1) }] },
      { shot: "seats_order_filled", start: filled, fade: 10, mask: "mask.seats_order_filled", cam: [{ f: filled, ...Z(720, 560, 1.1) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={form} from={filled + 10} to={done} pad={6} dim={0.12} />
          <Cursor m={m} frame={f} show={[done - 40, done + 4]} keys={[{ f: done - 40, x: 900, y: 700 }, { f: done - 4, x: 338, y: 878, click: true }]} />
        </>) },
      { shot: "seats_order_done", start: done, fade: 8, mask: "mask.seats_order_done", cam: [{ f: done, ...Z(720, 560, 1.1) }, { f: done + 40, ...Z(720, 960, 1.2) }, { f: D, ...Z(720, 1000, 1.2) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 289, y: 922, w: 854, h: 226 }} from={done + 40} to={D} pad={6} dim={0.12} /> },
    ],
  };
};

const seats_codes: SpecFn = (s) => {
  const { L, D } = timing(s);
  const form = R("code.form"), list = R("code.list");
  const t1 = L(1) - 10, made = L(1) + 130, assign = L(2) + 10;
  return {
    chapter: C5, icon: "key", title: "등록 코드 · 직접 배정", who: "선생님 · 학교 계정",
    desc: "학교가 산 좌석을 코드로 나눠 주거나, 학교 계정에서 학생에게 바로 배정합니다.",
    steps: [{ label: "좌석 현황 확인", at: 0 }, { label: "학년·반·학과를 정해 코드 만들기", at: t1 }, { label: "학생에게 코드 안내", at: made }, { label: "직접 배정(학교 계정)", at: assign }],
    layers: [
      { shot: "t_seats", start: 0, cam: [{ f: 0, ...Z(720, 450, 1.1) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 290, y: 240, w: 860, h: 165 }} from={20} to={t1} pad={6} dim={0.12} /> },
      { shot: "t_code_filled", start: t1, fade: 10, cam: [{ f: t1, ...Z(720, cy(form), 1.3) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={form} from={t1 + 10} to={made} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[made - 40, made + 4]} keys={[{ f: made - 40, x: 900, y: cy(form) }, { f: made - 6, x: 355, y: 638, click: true }]} />
        </>) },
      { shot: "t_code_made", start: made, fade: 8, cam: [{ f: made, ...Z(720, cy(form), 1.3) }, { f: made + 50, ...Z(720, 760, 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: form.x + 20, y: 660, w: form.w - 40, h: 60 }} from={made + 8} to={made + 60} pad={4} dim={0.12} />
          <Highlight m={m} frame={f} r={{ x: list.x, y: 760, w: list.w, h: 290 }} from={made + 60} to={assign} pad={6} dim={0.12} />
        </>) },
      { shot: "seats_assign", start: assign, fade: 10, url: "diary.ggm.kr/school/seats", cam: [{ f: assign, ...Z(720, 520, 1.1) }, { f: D, ...Z(720, 560, 1.1) }] },
    ],
  };
};

const classes: SpecFn = (s) => {
  const { L, D } = timing(s);
  const roster = L(1) - 10, subj = L(1) + 120;
  return {
    chapter: C5, icon: "user", title: "학급·과목 관리", who: "학교 계정",
    desc: "선생님 권한과 담당 학급, 학생 명단, 선생님별 담당 과목을 관리합니다.",
    steps: [{ label: "가입한 계정에 선생님 권한·학급", at: 0 }, { label: "학생 명단: 인증·이용권 상태", at: roster }, { label: "담당 과목 배정", at: subj }],
    layers: [
      { shot: "classes", start: 0, cam: [{ f: 0, ...Z(720, 450, 1.1) }, { f: roster, ...Z(720, 500, 1.1) }] },
      { shot: "classes_roster", start: roster, fade: 10, cam: [{ f: roster, ...Z(720, 480, 1.1) }] },
      { shot: "classes_subjects", start: subj, fade: 10, cam: [{ f: subj, ...Z(720, 450, 1.1) }, { f: D, ...Z(720, 450, 1.15) }] },
    ],
  };
};

export const SPECS: Record<string, SpecFn> = {
  landing, s_home, s_lesson, s_diary, s_submit, s_feedback,
  cl_lock, cl_personal, cl_edit, cl_ai, cl_finish,
  t_home, t_verify, t_records,
  school_home, seats_order, seats_codes, classes,
};
export { H };
