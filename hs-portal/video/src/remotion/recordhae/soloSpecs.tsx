// 기록해 '개인 계정으로 쓰기' 영상의 시연 장면. 학교 없이 혼자 쓰는 가상 학생(오가상) 화면이다.
// 좌표는 capture_rh_solo.mjs 가 기록한 실제 요소 위치(R)를 쓴다. 학교·교사용 영상과 같은 틀(Demo.tsx)을 쓴다.
import React from "react";
import { Cursor, Highlight } from "../components/Overlays";
import type { Rect, SceneT } from "../lib";
import { timing } from "../school/Demo";
import { H, R, Spec } from "./Demo";

const Z = (x: number, y: number, z: number) => ({ x, y, z });
const mid = (r: Rect) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 });
const cy = (r: Rect) => r.y + r.h / 2;
type SpecFn = (s: SceneT) => Spec;
const P1 = "01 시작하기", P2 = "02 기록하기", P3 = "03 자기소개서", P4 = "04 이용권 관리";
const WHO = "개인 계정(학교 없음)";

const p_signup: SpecFn = (s) => {
  const { L, D } = timing(s);
  const form = R("solo.form"), phone = R("solo.phone");
  return {
    chapter: P1, icon: "user", title: "회원가입", who: "누구나",
    desc: "이메일·이름·생년월일·비밀번호를 적고 휴대폰 인증을 마치면 가입됩니다.",
    steps: [{ label: "시작하기 → 회원가입", at: 0 }, { label: "기본 정보 입력", at: L(1) - 10 }, { label: "휴대폰 인증 → 가입하기", at: L(1) + 120 }],
    use: "만 14세 미만은 보호자 이메일이 필요합니다. 가입한 계정은 우리동네 직업계고와 함께 씁니다.",
    layers: [
      { shot: "prod_landing_top", prod: true, start: 0, cam: [{ f: 0, ...Z(720, 450, 1.0) }],
        overlay: (m, f) => <Cursor m={m} frame={f} show={[0, L(1) - 30]} keys={[{ f: 10, x: 900, y: 500 }, { f: L(1) - 50, x: 1281, y: 30, click: true }]} /> },
      { shot: "solo_signup_filled", start: L(1) - 30, fade: 10,
        cam: [{ f: L(1) - 30, ...Z(720, 450, 1.1) }, { f: L(1) + 100, ...Z(720, cy(phone), 1.25) }, { f: D, ...Z(720, cy(phone) + 120, 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={{ x: form.x, y: form.y, w: form.w, h: Math.max(160, phone.y - form.y) }} from={L(1)} to={L(1) + 110} pad={6} dim={0.12} />
          <Highlight m={m} frame={f} r={phone} from={L(1) + 120} to={L(2) - 6} pad={6} dim={0.15} />
        </>) },
    ],
  };
};

const p_grade: SpecFn = (s) => {
  const { L, D } = timing(s);
  const g = R("solo.grade");
  return {
    chapter: P1, icon: "school", title: "내 학년 정하기", who: WHO,
    desc: "학교에 소속되지 않은 학생은 학년을 직접 정합니다.",
    use: "매년 3월 새 학년도에 저절로 한 학년씩 올라갑니다(3학년까지).",
    layers: [
      { shot: "solo_grade", start: 0, mask: "mask.solo_grade", cam: [{ f: 0, ...Z(720, cy(g), 1.25) }, { f: D, ...Z(720, cy(g), 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={g} from={14} to={D} pad={6} dim={0.15} /> },
    ],
  };
};

const p_write: SpecFn = (s) => {
  const { L, D } = timing(s);
  const res = R("lesson.resume");
  return {
    chapter: P2, icon: "book", title: "일지 쓰기", who: `${WHO} · 무료`,
    desc: "수업일지와 학교생활일지를 쓰고, 자기소개서 어느 항목에 쓰일지 골라 저장합니다.",
    steps: [{ label: "수업일지 · 학교생활일지 쓰기", at: 0 }, { label: "자기소개서 항목 연결 → 저장", at: 120 }, { label: "내 기록에서 다시 열어 고치기", at: L(1) }],
    layers: [
      { shot: "lesson_filled", start: 0, cam: [{ f: 0, ...Z(720, 420, 1.15) }, { f: 110, ...Z(720, cy(res), 1.0) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={res} from={120} to={L(1)} pad={6} dim={0.15} /> },
      { shot: "solo_journals", start: L(1), fade: 10, cam: [{ f: L(1), ...Z(720, 450, 1.05) }, { f: D, ...Z(720, 480, 1.1) }] },
    ],
  };
};

const p_share: SpecFn = (s) => {
  const { L, D } = timing(s);
  const err = R("solo.submit_err"), box = R("solo.share_box");
  return {
    chapter: P2, icon: "link", title: "제출 대신 공유 링크", who: WHO,
    desc: "선생님께 제출은 학교의 재학생 인증을 받은 학생만 할 수 있습니다.",
    steps: [{ label: "선생님께 제출 → 재학생 인증 필요 안내", at: 0 }, { label: "링크로 공유(로그인 없이 읽기)", at: L(1) - 10 }],
    layers: [
      { shot: "solo_submit_error", start: 0, cam: [{ f: 0, ...Z(720, cy(err), 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={err} from={16} to={L(1) - 4} pad={6} dim={0.15} /> },
      { shot: "solo_shared", start: L(1) - 10, fade: 10, cam: [{ f: L(1) - 10, ...Z(720, cy(box), 1.25) }, { f: D, ...Z(720, cy(box), 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={box} from={L(1) + 10} to={D} pad={6} dim={0.15} /> },
    ],
  };
};

const p_buy: SpecFn = (s) => {
  const { L, D } = timing(s);
  const form = R("solo.sub_form"), plans = R("solo.sub_plans"), method = R("solo.sub_method"), guard = R("solo.sub_guardian"), btn = R("solo.sub_button");
  const filled = L(1) - 10, click = L(2) + 150, done = click + 12;
  return {
    chapter: P3, icon: "key", title: "개인 이용권 구매", who: WHO,
    desc: "자기소개서는 이용권이 필요합니다. 학교 코드가 없으면 직접 구매합니다.",
    steps: [{ label: "이용권 화면 열기", at: 0 }, { label: "기간 고르기(1·6·12개월)", at: filled }, { label: "결제 방법 · 보호자 동의", at: L(2) - 10 }, { label: "결제 또는 입금 신청", at: click - 20 }],
    use: "결제 방법(카드·계좌 입금)은 운영 설정을 따릅니다. 시연 화면에서는 계좌 입금만 켜져 있습니다.",
    layers: [
      { shot: "solo_sub_top", start: 0, mask: "mask.solo_sub_top", cam: [{ f: 0, ...Z(720, 450, 1.05) }, { f: filled - 20, ...Z(870, 560, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={form} from={20} to={filled} pad={8} dim={0.12} /> },
      { shot: "solo_sub_filled", start: filled, fade: 10, mask: "mask.solo_sub_filled",
        cam: [{ f: filled, ...Z(870, 560, 1.3) }, { f: L(2) - 10, ...Z(870, 560, 1.3) }, { f: L(2) + 20, ...Z(870, 760, 1.3) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={plans} from={filled + 10} to={L(1) + 120} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={method} from={L(1) + 120} to={L(2) - 6} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={{ x: guard.x, y: guard.y - 90, w: guard.w, h: guard.h + 90 }} from={L(2) + 20} to={click - 10} pad={6} dim={0.15} />
          <Cursor m={m} frame={f} show={[click - 40, done]} keys={[{ f: click - 40, x: 1000, y: 700 }, { f: click, ...mid(btn), click: true }]} />
        </>) },
      { shot: "solo_sub_bank", start: done, fade: 8, mask: "mask.solo_sub_bank", cam: [{ f: done, ...Z(870, 560, 1.3) }, { f: D, ...Z(870, 580, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: form.x, y: 450, w: form.w, h: 250 }} from={done + 10} to={D} pad={6} dim={0.12} /> },
    ],
  };
};

const p_start: SpecFn = (s) => {
  const { L, D } = timing(s);
  const st = R("solo.sub_status"), od = R("solo.sub_orders2");
  return {
    chapter: P3, icon: "check", title: "이용 시작", who: WHO,
    desc: "카드는 결제 즉시, 계좌 입금은 입금이 확인되면 이용권이 열립니다.",
    layers: [
      { shot: "solo_sub_active", start: 0, mask: "mask.solo_sub_active", cam: [{ f: 0, ...Z(720, cy(st) + 60, 1.25) }, { f: L(1), ...Z(720, cy(st) + 60, 1.25) }, { f: L(1) + 30, ...Z(720, cy(od), 1.15) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={st} from={14} to={L(1)} pad={6} dim={0.15} />
          <Highlight m={m} frame={f} r={od} from={L(1) + 30} to={D} pad={6} dim={0.12} />
        </>) },
    ],
  };
};

const p_cl: SpecFn = (s) => {
  const { L, D } = timing(s);
  const ins = L(1) + 40;
  const mat = R("solo.cl_mat", "solo_cl_materials"), item = R("solo.cl_item", "solo_cl_materials"),
    ib = R("solo.cl_insert", "solo_cl_materials"), toast = R("solo.cl_toast", "solo_cl_inserted");
  return {
    chapter: P3, icon: "doc", title: "자기소개서 쓰기", who: `${WHO} · 이용권`,
    desc: "항목을 고르면 그 항목에 연결해 둔 내 일지가 옆에 나옵니다.",
    steps: [{ label: "항목 고르기 → 이 항목에 쓸 만한 내 기록", at: 0 }, { label: "본문에 넣기 → 알림", at: ins - 30 }, { label: "내 말로 고쳐 쓰기", at: ins + 90 }],
    layers: [
      { shot: "solo_cl_new", start: 0, cam: [{ f: 0, ...Z(720, 450, 1.0) }] },
      { shot: "solo_cl_materials", start: 60, fade: 10, cam: [{ f: 60, ...Z(860, 470, 1.2) }],
        overlay: (m, f) => (<>
          <Highlight m={m} frame={f} r={item} from={70} to={130} pad={6} dim={0.1} />
          <Highlight m={m} frame={f} r={{ x: mat.x, y: 120, w: mat.w, h: 760 }} from={130} to={ins - 30} pad={8} dim={0.15} />
          <Cursor m={m} frame={f} show={[ins - 40, ins + 4]} keys={[{ f: ins - 40, x: 1000, y: 700 }, { f: ins - 4, ...mid(ib), click: true }]} />
        </>) },
      { shot: "solo_cl_inserted", start: ins, fade: 6, cam: [{ f: ins, ...Z(860, 470, 1.2) }, { f: ins + 50, ...Z(760, 560, 1.1) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={toast} from={ins + 8} to={D} pad={6} dim={0.1} /> },
    ],
  };
};

const p_ai: SpecFn = (s) => {
  const { L, D } = timing(s);
  const ai = R("solo.cl_ai", "solo_cl_inserted"), ess = R("solo.cl_essay", "solo_cl_essay");
  const essAt = L(1) - 20;
  return {
    chapter: P3, icon: "sparkle", title: "AI 경험 정리 · 초안", who: `${WHO} · 이용권 + AI 이용 동의`,
    desc: "일지를 경험 단위로 정리하고, 고른 기록만 근거로 초안을 만듭니다.",
    use: "AI 초안은 참고용입니다. 학생이 직접 고쳐 씁니다.",
    ai: [0, D],
    layers: [
      { shot: "solo_cl_analysis", start: 0, cam: [{ f: 0, ...Z(980, 520, 1.3) }, { f: essAt, ...Z(980, 620, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: 900, y: 560, w: 320, h: 330 }} from={20} to={essAt} pad={6} dim={0.12} /> },
      { shot: "solo_cl_essay", start: essAt, fade: 10, cam: [{ f: essAt, ...Z(1000, cy(ess), 1.35) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={ess} from={essAt + 14} to={D} pad={6} dim={0.15} /> },
    ],
  };
};

const p_finish: SpecFn = (s) => {
  const { D } = timing(s);
  const dl = R("cl.download", "cl_download"), rv = R("cl.review_box");
  return {
    chapter: P3, icon: "download", title: "다듬기 · 파일로 받기", who: `${WHO} · 이용권`,
    desc: "말투 다듬기와 전체 검토로 점검하고 파일로 받습니다.",
    layers: [
      { shot: "cl_review", start: 0, cam: [{ f: 0, ...Z(560, cy(rv), 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={rv} from={14} to={Math.round(D * 0.5)} pad={6} dim={0.12} /> },
      { shot: "cl_download", start: Math.round(D * 0.5), fade: 10, cam: [{ f: Math.round(D * 0.5), ...Z(720, cy(dl) + 80, 1.3) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={{ x: dl.x, y: dl.y, w: 240, h: 230 }} from={Math.round(D * 0.5) + 20} to={D} pad={8} dim={0.12} /> },
    ],
  };
};

const p_manage: SpecFn = (s) => {
  const { L, D } = timing(s);
  const od = R("solo.sub_orders");
  return {
    chapter: P4, icon: "note", title: "이용권 관리", who: WHO,
    desc: "남은 기간과 구매 내역을 확인하고, 결제 전 신청은 바로 취소합니다. 학교 코드도 여기서 넣습니다.",
    use: "결제 후 환불은 화면 아래의 이메일(news@sinmoon.net)이나 전화(070-7867-7970)로 문의합니다.",
    layers: [
      { shot: "solo_sub_bank", start: 0, mask: "mask.solo_sub_bank", cam: [{ f: 0, ...Z(720, cy(od) - 100, 1.15) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={od} from={14} to={L(1)} pad={6} dim={0.15} /> },
      { shot: "solo_sub_bank", start: L(1), mask: "mask.solo_sub_bank", cam: [{ f: L(1), ...Z(520, cy(R("solo.footer_contact")) - 80, 1.5) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={R("solo.footer_contact")} from={L(1) + 14} to={L(2) - 4} pad={6} dim={0.15} /> },
      { shot: "solo_sub_bank", start: L(2), mask: "mask.solo_sub_bank", cam: [{ f: L(2), ...Z(720, cy(R("solo.code_box")), 1.25) }],
        overlay: (m, f) => <Highlight m={m} frame={f} r={R("solo.code_box")} from={L(2) + 14} to={D} pad={6} dim={0.15} /> },
    ],
  };
};

export const SOLO_SPECS: Record<string, SpecFn> = {
  p_signup, p_grade, p_write, p_share, p_buy, p_start, p_cl, p_ai, p_finish, p_manage,
};
