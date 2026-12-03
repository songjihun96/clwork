// 기록해 영상의 설명 그래픽 장면. 문구는 모두 docs/RECORDHAE_VIDEO_FEATURE_AUDIT.md 로 확인한 기능만 쓴다.
import React from "react";
import { AbsoluteFill, Img, useCurrentFrame } from "remotion";
import { C, FONT } from "../theme";
import { ease, prog, sceneFade, SceneT, shot } from "../lib";
import { BrandMark, Subtitles } from "../components/UI";
import { Icon } from "../components/Icons";
import { timing } from "../school/Demo";
import { H, RhLockup, SITE } from "./Demo";

const sub = (scene: SceneT, bar?: boolean, hide: number[] = []) =>
  <Subtitles scene={scene} hide={hide} bottom={bar ? 62 : 40} fontSize={32} maxWidth={1640} />;

/** 캡처 일부를 잘라 보여 준다(x,y,w,h = 페이지 좌표) */
const Crop: React.FC<{ img: string; x: number; y: number; w: number; h: number; W: number; H: number; pageH: number }> = ({ img, x, y, w, h, W, H: HH, pageH }) => {
  const s = Math.max(W / w, HH / h);
  return (
    <div style={{ width: W, height: HH, overflow: "hidden", position: "relative", background: C.bg }}>
      <Img src={shot(img)} style={{ position: "absolute", width: 1440 * s, height: pageH * s, left: -x * s - (w * s - W) / 2, top: -y * s - (h * s - HH) / 2 }} />
    </div>
  );
};

const Card: React.FC<{ a: number; w: number; icon: string; title: string; body?: string; children?: React.ReactNode; active?: boolean; tag?: string }> = ({ a, w, icon, title, body, children, active, tag }) => (
  <div style={{ width: w, opacity: a, transform: `translateY(${(1 - a) * 30}px)`, background: C.surface, borderRadius: 22, overflow: "hidden",
    border: `${active ? 2.5 : 1}px solid ${active ? C.accent : C.lineSoft}`, boxShadow: "0 16px 40px rgba(60,20,10,0.10)", fontFamily: FONT }}>
    {children}
    <div style={{ padding: "20px 24px 24px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <div style={{ width: 48, height: 48, borderRadius: 14, background: C.accentSoft, display: "grid", placeItems: "center", flexShrink: 0 }}>
          <Icon name={icon} size={28} color={C.accent} />
        </div>
        <span style={{ fontSize: 30, fontWeight: 850, color: C.ink, letterSpacing: -0.6 }}>{title}</span>
        {tag && <span style={{ marginLeft: "auto", fontSize: 17, fontWeight: 750, color: C.accent, background: C.accentSoft, padding: "4px 12px", borderRadius: 999 }}>{tag}</span>}
      </div>
      {body && <div style={{ marginTop: 12, fontSize: 21, color: C.steel, lineHeight: 1.5, wordBreak: "keep-all" }}>{body}</div>}
    </div>
  </div>
);

const Head: React.FC<{ f: number; kicker: string; title: string; note?: string; top?: number }> = ({ f, kicker, title, note, top = 130 }) => (
  <div style={{ position: "absolute", top, left: 0, right: 0, textAlign: "center", opacity: prog(f, 2, 20), fontFamily: FONT }}>
    <div style={{ fontSize: 22, fontWeight: 800, color: C.accent, letterSpacing: 1 }}>{kicker}</div>
    <div style={{ fontSize: 56, fontWeight: 850, color: C.ink, letterSpacing: -1.5, marginTop: 10 }}>{title}</div>
    {note && <div style={{ fontSize: 24, color: C.steel, marginTop: 10 }}>{note}</div>}
  </div>
);

/* ── 01 소개 ── */
export const IntroScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const { L, D } = timing(scene);
  const up = prog(f, L(1) - 10, 30, ease);
  const logoA = prog(f, 2, 24);
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D), fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 300 - up * 215, display: "flex", flexDirection: "column", alignItems: "center",
        transform: `scale(${1 - up * 0.3})`, transformOrigin: "50% 0%" }}>
        <div style={{ opacity: logoA, transform: `scale(${0.7 + logoA * 0.3})`, display: "flex", alignItems: "center", gap: 28 }}>
          <span style={{ fontSize: 120, fontWeight: 900, letterSpacing: -4, color: C.ink }}>기록해</span>
          <BrandMark size={104} />
        </div>
        <div style={{ opacity: prog(f, 14, 24), marginTop: 26, fontSize: 40, fontWeight: 700, color: C.steel }}>
          직업계고 학생을 위한 <span style={{ color: C.accent }}>수업·학교생활 기록</span> 서비스
        </div>
      </div>
      <div style={{ position: "absolute", top: 420, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 36 }}>
        <Card a={prog(f, L(1) + 4, 22)} w={500} icon="book" title="수업일지" body="수업 내용과 어려웠던 점, 해결 과정을 남깁니다.">
          <Crop img="rh_lesson_filled" x={385} y={180} w={670} h={420} W={500} H={250} pageH={H("lesson_filled")} />
        </Card>
        <Card a={prog(f, L(1) + 24, 22)} w={500} icon="pen" title="학교생활일지" body="기억에 남는 활동과 이유, 교훈을 남깁니다.">
          <Crop img="rh_diary_filled" x={385} y={180} w={670} h={420} W={500} H={250} pageH={H("diary_filled")} />
        </Card>
        <Card a={prog(f, L(1) + 44, 22)} w={500} icon="doc" title="자기소개서" body="쌓인 기록을 항목별 재료로 꺼내 씁니다." tag="이용권">
          <Crop img="rh_cl_inserted" x={170} y={160} w={1000} h={620} W={500} H={250} pageH={900} />
        </Card>
      </div>
      {f >= L(3) - 6 && (
        <div style={{ position: "absolute", top: 352, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: prog(f, L(3) - 6, 14) }}>
          <div style={{ background: "rgba(25,28,29,0.9)", color: "#fff", padding: "10px 24px", borderRadius: 999, fontSize: 24, fontWeight: 700 }}>
            화면 속 학교·인물·기록은 시연용 가상 데이터입니다
          </div>
        </div>
      )}
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

/* ── 01 역할 ── */
export const RolesScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const { L, D } = timing(scene);
  const cols = [
    { icon: "user", t: "학생", at: L(1), items: [["일지 쓰기·고치기", "무료"], ["선생님께 제출", "무료 · 재학생 인증 필요"], ["자기소개서", "이용권(학교·개인)"]], img: "rh_home", y: 100, h: H("home") },
    { icon: "school", t: "선생님", at: L(2), items: [["선생님 홈 · 재학생 인증", ""], ["제출된 일지 읽기·한마디", ""], ["등록 코드 만들기", ""]], img: "rh_students", y: 160, h: H("students") },
    { icon: "building", t: "학교 계정", at: L(3), items: [["이용권 신청·좌석 관리", ""], ["선생님 계정·담당 과목", ""], ["우리 학교 현황", ""]], img: "rh_school_home", y: 100, h: H("school_home") },
  ];
  const cur = cols.reduce((acc, c, i) => (f >= c.at ? i : acc), -1);
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D), fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 80, top: 44 }}><RhLockup size={30} /></div>
      <Head f={f} kicker="01 기록해 소개" title="기록해를 쓰는 세 가지 계정" />
      <div style={{ position: "absolute", top: 320, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 34 }}>
        {cols.map((c, i) => (
          <div key={c.t} style={{ width: 520, opacity: Math.max(0.3, prog(f, c.at - 10, 18)), transform: `translateY(${(1 - prog(f, c.at - 10, 18)) * 20}px)`,
            background: C.surface, borderRadius: 22, overflow: "hidden", border: `${i === cur ? 2.5 : 1}px solid ${i === cur ? C.accent : C.lineSoft}`,
            boxShadow: i === cur ? "0 16px 40px rgba(181,39,1,0.14)" : "0 10px 26px rgba(60,20,10,0.06)" }}>
            <Crop img={c.img} x={120} y={c.y} w={1200} h={520} W={520} H={220} pageH={c.h} />
            <div style={{ padding: "18px 24px 22px" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <div style={{ width: 46, height: 46, borderRadius: 14, background: i === cur ? C.accent : C.accentSoft, display: "grid", placeItems: "center" }}>
                  <Icon name={c.icon} size={27} color={i === cur ? "#fff" : C.accent} />
                </div>
                <span style={{ fontSize: 32, fontWeight: 850, color: C.ink }}>{c.t}</span>
              </div>
              <div style={{ marginTop: 14, display: "grid", gap: 8 }}>
                {c.items.map(([a, b]) => (
                  <div key={a} style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 22, color: C.ink }}>
                    <span style={{ width: 7, height: 7, borderRadius: 4, background: C.accent, flexShrink: 0 }} />
                    <span style={{ fontWeight: 650 }}>{a}</span>
                    {b && <span style={{ marginLeft: "auto", fontSize: 16, fontWeight: 750, color: b.startsWith("이용권") ? C.accent : C.success,
                      background: b.startsWith("이용권") ? C.accentSoft : "#dff1e8", padding: "3px 10px", borderRadius: 999, whiteSpace: "nowrap" }}>{b}</span>}
                  </div>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

/* ── 공용: 가로 단계 흐름 ── */
type StepT = { icon: string; t: string; d: string; at: number };
const Steps: React.FC<{ f: number; steps: StepT[]; top?: number; W?: number }> = ({ f, steps, top = 400, W = 300 }) => {
  const cur = steps.reduce((acc, s, i) => (f >= s.at ? i : acc), -1);
  const G = 26, total = steps.length * W + (steps.length - 1) * G, x0 = (1920 - total) / 2;
  return (
    <>
      {steps.map((s, i) => {
        const a = prog(f, s.at - 8, 18), on = i === cur, done = i < cur;
        return (
          <div key={s.t} style={{ position: "absolute", top, left: x0 + i * (W + G), width: W, opacity: Math.max(0.25, a),
            transform: `translateY(${(1 - a) * 20}px)`, fontFamily: FONT }}>
            <div style={{ height: 290, borderRadius: 22, padding: "26px 22px", background: on ? C.surface : done ? "rgba(255,255,255,0.85)" : "rgba(255,255,255,0.55)",
              border: `2px solid ${on ? C.accent : C.lineSoft}`, boxShadow: on ? "0 14px 34px rgba(181,39,1,0.15)" : "none" }}>
              <div style={{ fontSize: 22, fontWeight: 800, color: on || done ? C.accent : C.muted }}>STEP {i + 1}</div>
              <div style={{ width: 60, height: 60, borderRadius: 18, margin: "16px 0", background: on ? C.accent : C.accentSoft, display: "grid", placeItems: "center" }}>
                <Icon name={s.icon} size={33} color={on ? "#fff" : C.accent} />
              </div>
              <div style={{ fontSize: 28, fontWeight: 850, color: C.ink, letterSpacing: -0.6, lineHeight: 1.25, wordBreak: "keep-all" }}>{s.t}</div>
              <div style={{ fontSize: 20, color: C.steel, marginTop: 10, lineHeight: 1.45, wordBreak: "keep-all" }}>{s.d}</div>
            </div>
            {i < steps.length - 1 && (
              <div style={{ position: "absolute", top: 130, right: -G + 2, width: G - 4, height: 28, display: "grid", placeItems: "center", color: done ? C.accent : "#d9b4aa", fontSize: 26, fontWeight: 900 }}>›</div>
            )}
          </div>
        );
      })}
    </>
  );
};

/* ── 04 선생님 안내 순서 ── */
export const GuideScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const { L, D } = timing(scene);
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D), fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 80, top: 44 }}><RhLockup size={30} /></div>
      <Head f={f} kicker="04 선생님의 활용" title="학생에게 안내하는 순서" top={170} />
      <Steps f={f} W={330} steps={[
        { icon: "user", t: "학생 회원가입", d: "기록해(또는 우리동네 직업계고)에서 가입", at: L(1) },
        { icon: "check", t: "재학생 인증", d: "선생님이 학생을 찾아 인증 → 내 학급", at: L(1) + 70 },
        { icon: "key", t: "등록 코드 배부", d: "자기소개서를 쓸 학생에게 이용권 코드", at: L(2) },
        { icon: "chat", t: "제출 → 한마디", d: "학생이 제출한 일지를 읽고 답하기", at: L(3) },
      ]} />
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

/* ── 04 열람 범위 ── */
export const ScopeScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const { L, D } = timing(scene);
  const ok = [
    ["같은 학교 · 재학생 인증 학생", L(1)],
    ["학생이 선생님께 제출한 일지", L(1) + 60],
    ["기본: 내 학급 + 담당 과목 수업일지", L(2)],
    ["필요할 때: 우리 학교 전체", L(2) + 80],
  ] as const;
  const no = [
    ["제출하지 않은 일지·자기소개서", L(1) + 120],
    ["다른 학교 학생의 기록", L(1) + 150],
  ] as const;
  const Row: React.FC<{ t: string; at: number; good: boolean }> = ({ t, at, good }) => {
    const a = prog(f, at - 6, 16);
    return (
      <div style={{ opacity: a, transform: `translateX(${(1 - a) * (good ? -20 : 20)}px)`, display: "flex", alignItems: "center", gap: 14,
        padding: "22px 24px", borderRadius: 18, background: C.surface, border: `1.5px solid ${good ? "#cfe2d7" : "#ecd2cc"}` }}>
        <span style={{ width: 40, height: 40, borderRadius: 20, display: "grid", placeItems: "center", fontSize: 23, fontWeight: 900, color: "#fff",
          background: good ? C.success : "#b8a19b", flexShrink: 0 }}>{good ? "✓" : "✕"}</span>
        <span style={{ fontSize: 30, fontWeight: 700, color: C.ink, wordBreak: "keep-all" }}>{t}</span>
      </div>
    );
  };
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D), fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 80, top: 44 }}><RhLockup size={30} /></div>
      <Head f={f} kicker="04 선생님의 활용" title="선생님이 볼 수 있는 범위" />
      <div style={{ position: "absolute", top: 330, left: 210, width: 720 }}>
        <div style={{ fontSize: 24, fontWeight: 800, color: C.success, marginBottom: 14, display: "flex", alignItems: "center", gap: 10 }}>
          <Icon name="shield" size={30} color={C.success} /> 볼 수 있는 것
        </div>
        <div style={{ display: "grid", gap: 16 }}>{ok.map(([t, at]) => <Row key={t} t={t} at={at} good />)}</div>
      </div>
      <div style={{ position: "absolute", top: 330, right: 210, width: 720 }}>
        <div style={{ fontSize: 24, fontWeight: 800, color: "#8f7069", marginBottom: 14 }}>볼 수 없는 것</div>
        <div style={{ display: "grid", gap: 16 }}>{no.map(([t, at]) => <Row key={t} t={t} at={at} good={false} />)}</div>
      </div>
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

/* ── 05 도입 순서 ── */
export const FlowScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const { L, D } = timing(scene);
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D), fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 80, top: 44 }}><RhLockup size={30} /></div>
      <Head f={f} kicker="05 학교 도입·이용권" title="학교 도입 순서" top={170} />
      <Steps f={f} W={262} steps={[
        { icon: "building", t: "이용권 신청", d: "학교 계정 · 이용 인원 입력", at: L(1) },
        { icon: "check", t: "입금 · 운영진 승인", d: "승인되면 1년 좌석 생성", at: L(1) + 70 },
        { icon: "user", t: "선생님 계정", d: "가입한 계정에 권한·학급", at: L(2) },
        { icon: "shield", t: "재학생 인증", d: "선생님이 학생 인증", at: L(2) + 60 },
        { icon: "key", t: "등록 코드 배부", d: "코드로 이용권·반 배정", at: L(2) + 120 },
        { icon: "book", t: "기록·자기소개서", d: "일지 제출, 자기소개서 완성", at: L(3) },
      ]} />
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

/* ── 06 결과물 ── */
export const OutputsScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const { L, D } = timing(scene);
  const roles = [
    ["학생", "직접 씁니다", "pen", L(3)],
    ["선생님", "읽고 답합니다", "chat", L(3) + 40],
    ["AI", "학생이 고른 기록만 정리를 돕습니다", "sparkle", L(3) + 80],
  ] as const;
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D), fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 80, top: 44 }}><RhLockup size={30} /></div>
      <Head f={f} kicker="06 결과물·마무리" title="기록해에 남는 결과물" top={120} />
      <div style={{ position: "absolute", top: 290, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 30 }}>
        <Card a={prog(f, L(1), 20)} w={500} icon="book" title="수업·학교생활일지" body="날짜별로 쌓이고, 선생님께 제출하거나 공유 링크로 보여 줍니다.">
          <Crop img="rh_journals" x={120} y={240} w={1200} h={560} W={500} H={200} pageH={H("journals")} />
        </Card>
        <Card a={prog(f, L(1) + 30, 20)} w={500} icon="download" title="자기소개서 파일" body="PDF·워드(DOCX)·한글(HWPX)·텍스트, 이미지 저장" tag="이용권">
          <Crop img="rh_cl_download" x={220} y={300} w={1000} h={520} W={500} H={200} pageH={900} />
        </Card>
        <Card a={prog(f, L(2), 20)} w={500} icon="chat" title="선생님 한마디" body="학생 일지에 함께 남아, 학생이 언제든 다시 봅니다">
          <Crop img="rh_student_fb_done" x={120} y={380} w={1200} h={560} W={500} H={200} pageH={H("student_fb_done")} />
        </Card>
      </div>
      <div style={{ position: "absolute", top: 760, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 22 }}>
        {roles.map(([who, what, icon, at]) => {
          const a = prog(f, at - 6, 16);
          return (
            <div key={who} style={{ opacity: a, transform: `translateY(${(1 - a) * 14}px)`, display: "flex", alignItems: "center", gap: 12,
              background: who === "AI" ? C.accentSoft : C.surface, border: `1.5px solid ${C.line}`, borderRadius: 999, padding: "12px 24px" }}>
              <Icon name={icon} size={28} color={C.accent} />
              <span style={{ fontSize: 26, fontWeight: 850, color: C.ink }}>{who}</span>
              <span style={{ fontSize: 24, fontWeight: 600, color: C.steel }}>{what}</span>
            </div>
          );
        })}
      </div>
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

/* ── 마무리 ── */
export const OutroScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const a = prog(f, 0, 20), b = prog(f, 12, 22), c = prog(f, 26, 22);
  return (
    <AbsoluteFill style={{ opacity: Math.min(a, 1 - prog(f, D - 10, 10, ease)), fontFamily: FONT }}>
      <div style={{ position: "absolute", top: 220, left: 0, right: 0, display: "flex", flexDirection: "column", alignItems: "center" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 26, opacity: b, transform: `translateY(${(1 - b) * 18}px)` }}>
          <span style={{ fontSize: 110, fontWeight: 900, letterSpacing: -3.5, color: C.ink }}>기록해</span>
          <BrandMark size={96} />
        </div>
        <div style={{ marginTop: 30, fontSize: 46, fontWeight: 800, color: C.ink, opacity: b, letterSpacing: -1 }}>
          오늘의 수업이 내일의 <span style={{ color: C.accent }}>자기소개서</span>가 됩니다
        </div>
        <div style={{ marginTop: 54, opacity: c, transform: `scale(${0.94 + c * 0.06})`, display: "flex", flexDirection: "column", alignItems: "center", gap: 18 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 14, background: C.ink, color: "#fff", padding: "16px 36px", borderRadius: 999, fontSize: 44, fontWeight: 700 }}>
            <Icon name="link" size={38} color="#ffb199" stroke={2.2} /> https://{SITE}/
          </div>
          <div style={{ fontSize: 25, color: C.steel, fontWeight: 600 }}>일지 작성·제출 무료 · 자기소개서는 이용권(학교·개인)</div>
        </div>
      </div>
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

/* ══ 개인 계정으로 쓰기 영상 ══ */
export const SoloIntroScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const { L, D } = timing(scene);
  const up = prog(f, L(1) - 10, 30, ease);
  const steps = [
    { icon: "user", t: "가입", d: "개인 계정 만들기" },
    { icon: "book", t: "일지 쓰기", d: "무료 · 공유 링크" },
    { icon: "key", t: "개인 이용권", d: "1·6·12개월" },
    { icon: "doc", t: "자기소개서", d: "쓰고 파일로 받기" },
  ];
  return (
    <AbsoluteFill style={{ opacity: sceneFade(f, D), fontFamily: FONT }}>
      <div style={{ position: "absolute", left: 0, right: 0, top: 290 - up * 190, display: "flex", flexDirection: "column", alignItems: "center",
        transform: `scale(${1 - up * 0.25})`, transformOrigin: "50% 0%" }}>
        <div style={{ opacity: prog(f, 2, 24), display: "flex", alignItems: "center", gap: 26 }}>
          <span style={{ fontSize: 112, fontWeight: 900, letterSpacing: -4, color: C.ink }}>기록해</span>
          <BrandMark size={96} />
        </div>
        <div style={{ opacity: prog(f, 14, 24), marginTop: 24, fontSize: 44, fontWeight: 800, color: C.ink }}>
          학교 계정 없이 <span style={{ color: C.accent }}>개인 계정</span>으로 쓰기
        </div>
      </div>
      <div style={{ position: "absolute", top: 470, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 26 }}>
        {steps.map((s, i) => {
          const a = prog(f, L(1) + 4 + i * 14, 18);
          return (
            <div key={s.t} style={{ width: 300, opacity: a, transform: `translateY(${(1 - a) * 24}px)`, background: C.surface, borderRadius: 22,
              border: `1px solid ${C.lineSoft}`, boxShadow: "0 14px 34px rgba(60,20,10,0.10)", padding: "26px 24px" }}>
              <div style={{ fontSize: 20, fontWeight: 800, color: C.accent }}>STEP {i + 1}</div>
              <div style={{ width: 58, height: 58, borderRadius: 17, margin: "14px 0", background: C.accentSoft, display: "grid", placeItems: "center" }}>
                <Icon name={s.icon} size={32} color={C.accent} />
              </div>
              <div style={{ fontSize: 30, fontWeight: 850, color: C.ink }}>{s.t}</div>
              <div style={{ fontSize: 21, color: C.steel, marginTop: 6 }}>{s.d}</div>
            </div>
          );
        })}
      </div>
      {f >= L(2) - 6 && (
        <div style={{ position: "absolute", top: 820, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: prog(f, L(2) - 6, 14) }}>
          <div style={{ background: "rgba(25,28,29,0.9)", color: "#fff", padding: "10px 24px", borderRadius: 999, fontSize: 24, fontWeight: 700 }}>
            화면 속 인물과 기록은 시연용 가상 데이터입니다
          </div>
        </div>
      )}
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};

export const SoloOutroScene: React.FC<{ scene: SceneT; bar?: boolean }> = ({ scene, bar }) => {
  const f = useCurrentFrame();
  const D = scene.frames;
  const a = prog(f, 0, 20), b = prog(f, 12, 22), c = prog(f, 26, 22);
  return (
    <AbsoluteFill style={{ opacity: Math.min(a, 1 - prog(f, D - 10, 10, ease)), fontFamily: FONT }}>
      <div style={{ position: "absolute", top: 210, left: 0, right: 0, display: "flex", flexDirection: "column", alignItems: "center" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 26, opacity: b, transform: `translateY(${(1 - b) * 18}px)` }}>
          <span style={{ fontSize: 110, fontWeight: 900, letterSpacing: -3.5, color: C.ink }}>기록해</span>
          <BrandMark size={96} />
        </div>
        <div style={{ marginTop: 30, fontSize: 40, fontWeight: 800, color: C.ink, opacity: b }}>
          가입 → 일지 쌓기(무료) → <span style={{ color: C.accent }}>개인 이용권</span> → 자기소개서
        </div>
        <div style={{ marginTop: 54, opacity: c, transform: `scale(${0.94 + c * 0.06})`, display: "flex", flexDirection: "column", alignItems: "center", gap: 18 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 14, background: C.ink, color: "#fff", padding: "16px 36px", borderRadius: 999, fontSize: 44, fontWeight: 700 }}>
            <Icon name="link" size={38} color="#ffb199" stroke={2.2} /> https://{SITE}/
          </div>
          <div style={{ fontSize: 25, color: C.steel, fontWeight: 600 }}>문의 news@sinmoon.net · 070-7867-7970</div>
        </div>
      </div>
      {sub(scene, bar)}
    </AbsoluteFill>
  );
};
