// 이용 안내(/guide): 역할별 흐름·메뉴 설명·자주 막히는 곳·처음 안내 다시 보기(첫 이용자 UX 2026-12).
// 학생·선생님·학교 계정이 쓴다. 메뉴 이름은 App.jsx 의 실제 메뉴와 같게 적는다.
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { FaqList, Flow, GuideSection, MenuGuide, replayGuide, writeFlag } from "./Guide";
import {
  KINDS, SCHOOL_FAQ, SCHOOL_MENU_GUIDE, STUDENT_FAQ, STUDENT_MENU_GUIDE, SVC, TEACHER_FAQ, TEACHER_MENU_GUIDE,
} from "./content";

const HOME = { student: "/", teacher: "/teacher", school: "/school" };

export default function GuidePage() {
  const { user } = useAuth();
  const nav = useNavigate();
  const role = user.role;
  // 학생: 첫 안내+시작하기 목록을 다시 켠다. 학교: 숨긴 준비 단계 목록만 다시 켠다(첫 안내 카드는 학생용).
  const replay = () => {
    if (role === "student") replayGuide(SVC, user.id);
    else { writeFlag(SVC, user.id, "checklist_hidden", null); window.dispatchEvent(new Event("guide:changed")); }
    nav(HOME[role] || "/");
  };

  return (
    <div className="wrap page g-page">
      <span className="label">이용 안내</span>
      <h1 style={{ marginTop: 4 }}>기록해 이용 안내</h1>
      <p style={{ color: "var(--steel)", lineHeight: 1.8, marginTop: 0 }}>
        {role === "student" ? "기록해에서 무엇을 어떤 순서로 하면 되는지 모아 두었어요."
          : role === "teacher" ? "선생님이 기록해에서 하는 일을 모아 두었어요."
            : "학교 계정이 기록해를 준비하는 순서와 메뉴를 모아 두었어요."}
      </p>

      {role === "student" && (
        <>
          <GuideSection title="이렇게 이용해요">
            <Flow items={[
              { label: "일지 쓰기", note: "세 가지 중 하나", to: "/journals" },
              { label: "카테고리 달기", note: "저장 전에 고르기" },
              { label: "자기소개서 재료", note: "홈에서 항목별로", to: "/" },
              { label: "자기소개서", note: "재료 꺼내 쓰기", to: "/cover-letters" },
              { label: "면접 질문 30개", note: "저장한 자소서로", to: "/cover-letters" },
              { label: "내 기록 내려받기", note: "PDF·Word", to: "/my-records" },
            ]} />
            <p className="meta" style={{ margin: 0, lineHeight: 1.7 }}>
              일지·하루 일기·자기소개서는 이용권(처음 로그인하면 시작되는 무료 체험 포함)이 있어야 써요. 내려받기는 이용권이 없어도 돼요.
            </p>
          </GuideSection>
          <GuideSection title="일지는 세 가지예요">
            <MenuGuide rows={KINDS.map((k) => ({ label: k.label, desc: k.desc }))} />
            <p className="meta" style={{ margin: "8px 0 0", lineHeight: 1.7 }}>
              꼭 적어야 하는 칸은 제목 하나예요. 하루 일기는 직접 쓰는 일지가 아니라, 그날 쓴 일지를 AI가 엮어 만드는 거예요.
            </p>
          </GuideSection>
          <GuideSection title="메뉴별로 하는 일"><MenuGuide rows={STUDENT_MENU_GUIDE} /></GuideSection>
          <GuideSection title="자주 막히는 곳"><FaqList items={STUDENT_FAQ} /></GuideSection>
        </>
      )}

      {role === "teacher" && (
        <>
          <GuideSection title="이렇게 이용해요">
            <Flow items={[
              { label: "등록 코드 나눠 주기", note: "이용권", to: "/school/seats" },
              { label: "재학생 인증", note: "인증해야 제출 가능", to: "/verify" },
              { label: "제출 일지 읽기", note: "학생 기록", to: "/students" },
              { label: "한마디 남기기", note: "학생 화면에 보여요", to: "/teacher" },
            ]} />
          </GuideSection>
          <GuideSection title="메뉴별로 하는 일"><MenuGuide rows={TEACHER_MENU_GUIDE} /></GuideSection>
          <GuideSection title="자주 막히는 곳"><FaqList items={TEACHER_FAQ} /></GuideSection>
        </>
      )}

      {role === "school" && (
        <>
          <GuideSection title="준비 순서">
            <Flow items={[
              { label: "① 이용권", note: "신청·입금", to: "/school/seats" },
              { label: "② 등록 코드", note: "학생에게 알리기", to: "/school/seats" },
              { label: "③ 선생님 권한", note: "선생님 권한 메뉴", to: "/school/teachers" },
              { label: "④ 재학생 인증", note: "담당 선생님이 해요" },
            ]} />
          </GuideSection>
          <GuideSection title="메뉴별로 하는 일"><MenuGuide rows={SCHOOL_MENU_GUIDE} /></GuideSection>
          <GuideSection title="자주 막히는 곳"><FaqList items={SCHOOL_FAQ} /></GuideSection>
        </>
      )}

      {(role === "student" || role === "school") && (
      <GuideSection title="안내 다시 보기">
        <p>
          {role === "student"
            ? "처음 로그인했을 때 나온 안내와 홈의 '처음 시작하기' 목록을 다시 켭니다."
            : "숨긴 준비 단계 목록을 다시 켭니다."}
        </p>
        <div className="g-actions-row">
          <button type="button" className="g-btn g-primary" onClick={replay}>
            {role === "student" ? "처음 안내 다시 보기" : "준비 단계 다시 보기"}
          </button>
        </div>
      </GuideSection>
      )}
    </div>
  );
}
