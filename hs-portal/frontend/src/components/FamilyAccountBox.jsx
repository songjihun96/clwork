// 가입 화면 아래 '계정 하나로 패밀리 사이트' 안내(2026-12-05, 승구 님 제안 → 개발 서버 시안).
// 바로가기는 새 창(쓰던 가입 양식이 지워지지 않게). 준비 중인 곳은 버튼 없이 '준비 중'만.
import "./family-account.css";

const SITES = [
  { key: "readyhae", name: "준비해", desc: "예비 신입생 입학 준비·3년 플랜", url: "https://readyhae.ggm.kr" },
  { key: "diary", name: "기록해", desc: "학교생활일지·수업일지·자기소개서", url: "https://diary.ggm.kr" },
  { key: "chulgeun", name: "출근해", desc: "3학년부터 졸업 후 1년까지, 취업 준비와 첫 출근" },
  { key: "sicheong", name: "시청해" },
];

export default function FamilyAccountBox({ mode = "signup" }) {
  return (
    <section className="fam-box" aria-labelledby="fam-title">
      <h2 id="fam-title">이 계정 하나로 패밀리 사이트에 모두 로그인할 수 있어요</h2>
      <p className="fam-sub">{mode === "login"
        ? "우리동네 직업계고 이메일·비밀번호로 아래 사이트에도 그대로 로그인해요."
        : "우리동네 직업계고에 가입하면 아래 사이트도 따로 가입하지 않고 같은 이메일·비밀번호로 써요."}</p>
      <ul className="fam-list">
        {SITES.map((s) => (
          <li key={s.key}>
            <div className="fam-text">
              <b>{s.name}</b>
              {s.desc && <span>{s.desc}</span>}
            </div>
            {s.url ? (
              <a className="btn btn-ghost btn-sm fam-go" href={s.url} target="_blank" rel="noopener noreferrer">
                바로가기<span className="fam-sr">(새 창)</span> <span aria-hidden="true">↗</span>
              </a>
            ) : (
              <span className="fam-soon">준비 중</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
