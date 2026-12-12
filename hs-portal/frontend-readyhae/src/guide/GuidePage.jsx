// 이용 안내(/guide): 흐름·메뉴 설명·자주 막히는 곳·안내 다시 보기. 로그인 뒤 학생·선생님 모두 쓴다.
import { useNavigate } from "react-router-dom";
import { useAuth } from "../App";
import { PageHead } from "../ui";
import { FaqList, Flow, GuideSection, MenuGuide, replayGuide } from "./Guide";
import { STUDENT_FAQ, STUDENT_MENU_GUIDE, SVC, TEACHER_MENU_GUIDE } from "./content";

export default function GuidePage() {
  const { user } = useAuth();
  const nav = useNavigate();
  const student = user.role === "student";
  const replay = () => { replayGuide(SVC, user.id); nav(student ? "/home" : "/admin/progress"); };
  return (
    <div className="g-page">
      <PageHead title="이용 안내" lead={student ? "준비해에서 무엇을 어떤 순서로 하면 되는지 모아 두었어요." : "선생님이 준비해에서 하는 일을 모아 두었어요."} />
      {student ? (
        <>
          <GuideSection title="이렇게 이용해요">
            <Flow items={[
              { label: "학교 코드 등록", note: "홈의 노란 상자", to: "/home" },
              { label: "영상 1~4차시", note: "90% 이상 보기", to: "/lessons" },
              { label: "요약·느낀 점 제출", note: "선생님이 읽어요", to: "/lessons" },
              { label: "입학전 공부하기", note: "전공 기초", to: "/study" },
              { label: "3년 플랜", note: "목표와 일정", to: "/plan" },
            ]} />
            <p className="small muted" style={{ margin: 0 }}>순서는 바꿔도 괜찮아요. 학교 코드가 없어도 영상·입학전 공부하기·3년 플랜은 먼저 할 수 있어요.</p>
          </GuideSection>
          <section className="video-box g-section" aria-label="준비해 사용법 영상">
            <h2>사용법 영상 (4분)</h2>
            <video controls preload="none" playsInline poster="/video/readyhae_howto.jpg" src="/video/readyhae_howto.mp4"
              style={{ width: "100%", borderRadius: 12, background: "#000" }} />
          </section>
          <GuideSection title="메뉴별로 하는 일"><MenuGuide rows={STUDENT_MENU_GUIDE} /></GuideSection>
          <GuideSection title="자주 막히는 곳"><FaqList items={STUDENT_FAQ} /></GuideSection>
        </>
      ) : (
        <>
          <GuideSection title="처음 할 일">
            <Flow items={[
              { label: "학교 코드 보내기", note: "회원 관리", to: "/admin/members" },
              { label: "학생 가입 확인", note: "시청 현황", to: "/admin/progress" },
              { label: "글 읽기·질문 답변", note: "내용 요약·느낀 점", to: "/admin/work" },
            ]} />
          </GuideSection>
          <GuideSection title="메뉴별로 하는 일"><MenuGuide rows={TEACHER_MENU_GUIDE} /></GuideSection>
        </>
      )}
      <GuideSection title="안내 다시 보기">
        <p>처음 로그인했을 때 나온 안내와 홈의 '처음 시작하기' 목록을 다시 켭니다.</p>
        <div className="g-actions-row">
          <button type="button" className="g-btn g-primary" onClick={replay}>처음 안내 다시 보기</button>
        </div>
      </GuideSection>
    </div>
  );
}
