import { useEffect, useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { api } from "../lib/api";
import { SiteFooter } from "../components/LegalLinks";

// 이용약관(/terms)·개인정보 처리방침(/privacy). 로그인 없이 누구나 본다.
// 운영자 정보·위탁 업체·보관 기간 같은 사실 값은 서버(/api/legal)가 실제 설정에서 채운다.
// 기관 주소(또는 기관을 고른 공용 주소)로 보면 그 기관의 보호책임자·추가 조항이 함께 나온다.

function useLegal() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => { api.get("/api/legal").then(setD).catch((e) => setErr(e.message)); }, []);
  return [d, err];
}

function Shell({ title, children }) {
  const [d, err] = useLegal();
  const site = d?.tenant?.name || d?.site || "온라인 학습";
  useEffect(() => { document.title = `${title} · ${site}`; }, [title, site]);
  return (
    <div className="legal-page">
      <header className="legal-top">
        <Link to="/" className="legal-brand">{site}</Link>
        <nav aria-label="약관" className="legal-tabs">
          <NavLink to="/terms" end>이용약관</NavLink>
          <NavLink to="/terms/instructor">강사 이용약관</NavLink>
          <NavLink to="/privacy"><b>개인정보 처리방침</b></NavLink>
        </nav>
      </header>
      <main id="main" className="legal-body">
        <h1>{title}</h1>
        {err && <div className="alert bad" role="alert">{err}</div>}
        {!d && !err && <p className="muted">불러오는 중…</p>}
        {d && children(d)}
        <p className="legal-back"><Link className="btn" to="/">처음 화면으로</Link></p>
      </main>
      <SiteFooter className="legal-foot" />
    </div>
  );
}

const opName = (d) => d.operator?.name || `${d.site} 운영자`;
const svc = (d) => `${d.site}(${d.url.replace(/^https?:\/\//, "")})`;

function Extra({ title, text }) {
  if (!text) return null;
  return (<section><h2>{title}</h2><p className="legal-pre">{text}</p></section>);
}

function OperatorBox({ d }) {
  const o = d.operator || {};
  const rows = [["운영자", o.name], ["대표자", o.ceo], ["사업자등록번호", o.biz_no], ["주소", o.address], ["문의", o.contact]].filter(([, v]) => v);
  if (!rows.length) return null;
  return <dl className="kv legal-kv">{rows.map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

export function Terms() {
  return (
    <Shell title="이용약관">
      {(d) => (
        <>
          <p className="muted">시행일: {d.effective_date}{d.revised_date ? ` · 개정 ${d.revised_date}` : ""}</p>
          <section><h2>제1조 (목적)</h2>
            <p>이 약관은 {opName(d)}(이하 &quot;운영자&quot;)가 제공하는 온라인 교육 서비스 {svc(d)}(이하 &quot;서비스&quot;)의 이용 조건과 절차, 운영자·기관·회원의 권리와 의무를 정합니다.</p></section>
          <section><h2>제2조 (용어)</h2>
            <ol>
              <li>&quot;기관&quot;이란 서비스를 이용해 소속 구성원에게 교육을 제공하는 회사·학교·단체를 말합니다.</li>
              <li>&quot;회원&quot;이란 이 약관에 동의하고 계정을 만든 사람을 말합니다. 기관에 소속되어 가입한 &quot;기관 회원&quot;과 소속 없이 가입한 &quot;일반 회원&quot;이 있습니다.</li>
              <li>&quot;콘텐츠&quot;란 서비스에 올라온 강의 영상·자료·시험·과제 등을 말합니다.</li>
              <li>&quot;게시물&quot;이란 회원이 서비스에 올린 글·댓글·질문·과제 제출물·기록지 등을 말합니다.</li>
            </ol></section>
          <section><h2>제3조 (약관의 게시와 변경)</h2>
            <ol>
              <li>운영자는 이 약관을 서비스 첫 화면과 회원가입 화면에서 볼 수 있게 둡니다.</li>
              <li>운영자는 관련 법령을 어기지 않는 범위에서 약관을 바꿀 수 있습니다. 바꿀 때는 시행일과 바뀌는 내용을 시행 7일 전부터(회원에게 불리한 변경은 30일 전부터) 서비스에 알립니다.</li>
              <li>회원은 바뀐 약관에 동의하지 않으면 탈퇴할 수 있습니다. 시행일 이후에도 계속 이용하면 바뀐 약관에 동의한 것으로 봅니다.</li>
            </ol></section>
          <section><h2>제4조 (회원가입)</h2>
            <ol>
              <li>가입하려는 사람은 이 약관과 개인정보 수집·이용에 동의하고 운영자가 정한 양식을 채워 가입을 신청합니다.</li>
              <li>기관 회원은 기관이 정한 방식(초대 코드·초대 링크·공개 가입)에 따라 가입합니다. 기관은 가입을 받지 않거나 초대받은 사람만 가입하게 정할 수 있습니다.</li>
              <li>다른 사람의 정보를 쓰거나 거짓 정보를 적은 경우, 운영자나 기관은 가입을 거절하거나 나중에 계정을 정지할 수 있습니다.</li>
              <li>만 14세 미만은 법정대리인의 동의가 있어야 가입할 수 있으며, 이 경우 소속 기관(학교 등)을 통해 계정을 받아야 합니다.</li>
            </ol></section>
          <section><h2>제5조 (계정 관리)</h2>
            <ol>
              <li>아이디와 비밀번호는 회원 본인이 관리하며, 다른 사람에게 빌려주거나 함께 쓰면 안 됩니다.</li>
              <li>계정이 도용된 것을 알게 되면 곧바로 비밀번호를 바꾸고 기관 담당자나 운영자에게 알려야 합니다.</li>
              <li>보안을 위해 동시에 로그인할 수 있는 기기 수가 제한될 수 있고, 비밀번호를 여러 번 틀리면 잠시 로그인이 막힙니다.</li>
            </ol></section>
          <section><h2>제6조 (서비스 내용)</h2>
            <ol>
              <li>서비스는 동영상 강의 시청, 학습 진도·이수 관리, 시험·과제, 출석, 게시판·댓글, 알림, 수료 기록 내려받기 등을 제공합니다. 기관이 켠 경우 AI 학습 도우미 등 추가 기능이 제공됩니다.</li>
              <li>기관 회원이 어떤 강의를 들을 수 있는지, 이수 기준과 기간은 기관이 정합니다.</li>
              <li>운영자는 점검·장애·천재지변 등 부득이한 경우 서비스를 잠시 멈출 수 있으며, 미리 알릴 수 있으면 미리 알립니다.</li>
            </ol></section>
          <section><h2>제7조 (회원의 의무)</h2>
            <p>회원은 다음 행위를 하면 안 됩니다.</p>
            <ol>
              <li>강의 영상·자료를 녹화·캡처·내려받아 다른 곳에 올리거나 나누는 행위</li>
              <li>다른 사람 대신 수강하거나, 프로그램 등으로 진도·출석·시험 결과를 조작하는 행위</li>
              <li>다른 사람의 개인정보를 모으거나 공개하는 행위, 욕설·차별·음란·광고성 게시물을 올리는 행위</li>
              <li>서비스 운영을 방해하거나 권한 없이 시스템에 접근하려는 행위</li>
            </ol></section>
          <section><h2>제8조 (게시물)</h2>
            <ol>
              <li>게시물의 권리는 작성한 회원에게 있습니다. 다만 회원은 서비스 안에서 게시물을 보여 주고 교육 운영(성적 처리·이수 증빙 등)에 쓰는 것을 허락합니다.</li>
              <li>제7조를 어긴 게시물은 기관 담당자나 운영자가 숨기거나 지울 수 있습니다.</li>
            </ol></section>
          <section><h2>제9조 (콘텐츠의 권리)</h2>
            <p>강의 콘텐츠의 권리는 그 콘텐츠를 만들거나 올린 기관·제작자에게 있습니다. 회원은 수강 목적으로만 볼 수 있으며, 영상에는 부정 유출을 막기 위한 회원 식별 표시(워터마크)가 나타날 수 있습니다.</p></section>
          {d.payments && (
            <section><h2>제10조 (유료 서비스)</h2>
              <ol>
                <li>유료 강의·이용권의 가격과 이용 기간은 구매 화면에 표시합니다.</li>
                <li>청약철회와 환불은 「전자상거래 등에서의 소비자보호에 관한 법률」 등 관련 법령과 구매 화면의 환불 기준에 따릅니다. 이미 수강한 분량은 환불 금액에서 빠질 수 있습니다.</li>
                <li>환불은 서비스의 결제 내역에서 요청할 수 있습니다.</li>
                <li>강사가 직접 운영하는 강사 플랫폼에서 파는 강의는 그 강사가 판매자입니다. 대금은 운영자를 거치지 않고 강사에게 바로 가며, 청약철회·환불은 구매 화면에 표시된 강사(판매자)에게 요청합니다. 운영자는 강사 플랫폼 강의 판매의 통신판매중개자이며 그 판매의 당사자가 아닙니다. 판매자(강사) 정보는 그 강사 사이트의 구매 화면과 화면 아래쪽에 표시합니다. 강사와 운영자 사이의 조건은 <Link to="/terms/instructor">강사 서비스 이용약관</Link>에 따릅니다.</li>
              </ol></section>
          )}
          <section><h2>제{d.payments ? 11 : 10}조 (탈퇴와 이용 제한)</h2>
            <ol>
              <li>회원은 언제든지 내 계정 화면에서 탈퇴할 수 있습니다. 탈퇴하면 개인 식별 정보는 바로 지우고, 학습 기록은 개인정보 처리방침에 따라 처리합니다.</li>
              <li>제7조를 어기면 운영자나 기관은 경고, 일시 정지, 계정 해지 순으로 이용을 제한할 수 있습니다. 기관 회원의 계정은 기관이 정지·해지할 수 있습니다.</li>
              <li>기관의 이용 계약이 끝나면 그 기관 회원의 계정과 학습 기록은 기관과 운영자 사이의 계약에 따라 처리합니다.</li>
            </ol></section>
          <section><h2>제{d.payments ? 12 : 11}조 (책임의 제한)</h2>
            <ol>
              <li>운영자는 천재지변, 회원의 잘못, 운영자가 통제할 수 없는 통신 장애로 생긴 손해에는 책임을 지지 않습니다. 다만 운영자의 고의나 중대한 과실이 있으면 그렇지 않습니다.</li>
              <li>기관이 올린 콘텐츠의 내용과 기관이 정한 이수 기준에 대한 책임은 그 기관에 있습니다.</li>
              <li>AI 기능의 답변은 학습을 돕는 참고 자료이며 틀릴 수 있습니다. 성적·이수 판단은 기관 담당자가 합니다.</li>
            </ol></section>
          <section><h2>제{d.payments ? 13 : 12}조 (분쟁 해결)</h2>
            <p>서비스 이용과 관련한 분쟁은 서로 협의해 해결하고, 협의가 되지 않으면 「민사소송법」에 따른 관할 법원에서 해결합니다. 이 약관은 대한민국 법에 따릅니다.</p></section>
          <Extra title={`${d.tenant?.name || "기관"} 추가 안내`} text={d.tenant?.terms_extra} />
          <section><h2>부칙</h2><p>이 약관은 {d.effective_date}부터 시행합니다.{d.revised_date && d.payments ? ` ${d.revised_date} 개정: 제10조에 운영자가 강사 플랫폼 강의 판매의 통신판매중개자라는 고지와 판매자 정보를 보는 곳을 더했습니다.` : ""}</p><OperatorBox d={d} /></section>
        </>
      )}
    </Shell>
  );
}

// 강사 서비스 이용약관(/terms/instructor): 연회비를 내고 강사 플랫폼을 운영하는 강사와 운영자 사이의 약속.
// 숫자(유예·환불 기준)는 서버가 실제 계산에 쓰는 값(services/saas.py)을 그대로 받아 넣는다.
export function InstructorTerms() {
  return (
    <Shell title="강사 서비스 이용약관">
      {(d) => {
        const s = d.saas || { grace_days: 14, renew_window_days: 60, notice_days: [30, 7, 1], refund_full_days: 7, refund_fee_pct: 10 };
        let n = 0;
        const H = (text) => <h2>제{++n}조 ({text})</h2>;
        return (
          <>
            <p className="muted">시행일: {d.instructor_effective_date || d.effective_date}{d.revised_date ? ` · 개정 ${d.revised_date}` : ""}</p>
            <p>이 약관은 <Link to="/terms">이용약관</Link>에 더해, 연회비를 내고 자기 강의 플랫폼을 운영하는 강사에게 적용됩니다. 두 약관이 다르면 강사에게는 이 약관이 먼저입니다.</p>
            <section>{H("목적")}
              <p>이 약관은 {opName(d)}(이하 &quot;운영자&quot;)가 {svc(d)}에서 제공하는 강사 플랫폼 서비스(이하 &quot;서비스&quot;)의 이용 조건, 연회비와 환불, 강의 판매에 관한 운영자와 강사의 권리·의무를 정합니다.</p></section>
            <section>{H("용어")}
              <ol>
                <li>&quot;강사&quot;란 이 약관에 동의하고 강사 플랫폼을 만든 개인 또는 사업자를 말합니다.</li>
                <li>&quot;강사 플랫폼&quot;이란 강사가 자기 이름과 주소로 강의를 올리고 학습자를 받는 공간(서비스 안의 기관 1개)을 말합니다.</li>
                <li>&quot;연회비&quot;란 강사 플랫폼을 1년 동안 쓰는 이용료를, &quot;부가 기능&quot;이란 저장공간 추가·사이트 꾸미기처럼 따로 사는 기능을 말합니다.</li>
                <li>&quot;학습자&quot;란 강사 플랫폼에 가입해 강의를 듣는 회원을 말합니다.</li>
              </ol></section>
            <section>{H("계약의 성립")}
              <ol>
                <li>강사가 시작 화면에서 정보를 적고 이 약관에 동의하면 이용 계약이 성립합니다.</li>
                <li>다른 사람의 정보를 쓴 경우, 이전에 이 약관을 어겨 이용이 제한된 경우 운영자는 가입을 거절하거나 나중에 계약을 해지할 수 있습니다.</li>
              </ol></section>
            <section>{H("무료 체험")}
              <ol>
                <li>요금표에 체험 기간이 있으면 결제 없이 체험할 수 있습니다. 체험 중에는 회원 수·저장공간이 요금표에 적힌 만큼으로 제한됩니다.</li>
                <li>체험이 끝나도 자동으로 결제되지 않습니다. 연회비를 결제하기 전까지 관리 기능 변경과 새 판매가 잠기며, 만든 강의와 회원은 그대로 남습니다.</li>
              </ol></section>
            <section>{H("연회비와 부가 기능")}
              <ol>
                <li>연회비·부가 기능의 가격과 포함 내용은 요금 화면과 결제 화면에 표시한 대로입니다.</li>
                <li>연회비 기간은 결제한 날부터 1년입니다. 부가 기능은 연회비 기간이 끝날 때 함께 끝나며, 기간 중간에 사면 남은 기간만큼만 계산합니다.</li>
                <li>자동 갱신·자동 결제는 없습니다. 기간이 끝나기 {s.renew_window_days}일 전부터 다음 해를 미리 결제할 수 있고, 미리 결제한 기간은 지금 기간이 끝난 때부터 이어집니다.</li>
                <li>운영자가 가격을 바꾸면 적어도 30일 전에 알리며, 바뀐 가격은 그 뒤 새로 결제하는 것부터 적용합니다.</li>
              </ol></section>
            <section>{H("기간 만료와 잠금")}
              <ol>
                <li>운영자는 기간이 끝나기 {s.notice_days.join("일·")}일 전에 강사 플랫폼 관리자에게 알립니다.</li>
                <li>기간이 끝나도 {s.grace_days}일 동안은 모든 기능을 그대로 쓸 수 있습니다(유예). 유예가 끝나면 관리 기능 변경과 새 판매가 잠깁니다. 학습자는 이미 받은 강의를 계속 볼 수 있고, 연회비를 결제하면 바로 풀립니다.</li>
                <li>운영자는 잠긴 뒤에도 강의·회원·학습 기록을 적어도 1년 동안 보관합니다. 그 뒤 지울 때는 30일 전에 알리고, 강사는 그 전에 자료를 내려받을 수 있습니다.</li>
              </ol></section>
            <section>{H("연회비 환불")}
              <ol>
                <li>결제한 날부터 {s.refund_full_days}일 안에 요청하거나, 미리 결제한 기간이 아직 시작되지 않았으면 전액 환불합니다.</li>
                <li>그 뒤에 요청하면 남은 기간에 해당하는 금액(날짜로 나누어 계산)에서 그 금액의 {s.refund_fee_pct}%를 위약금으로 빼고 돌려드립니다.</li>
                <li>부가 기능도 같은 기준으로 환불합니다. 무료 체험은 결제가 없으므로 환불할 금액이 없습니다.</li>
                <li>운영자의 잘못(오랜 장애 등)으로 서비스를 쓰지 못했거나 운영자가 서비스를 끝내는 경우에는 위약금 없이 남은 기간 금액을 돌려드립니다.</li>
                <li>환불하면 그 결제로 생긴 이용 기간 가운데 남은 부분이 환불한 날 끝납니다. 미리 결제한 다음 기간은 그대로 남습니다. 남은 이용 기간이 없게 되면 부가 기능도 그날 함께 끝나고, 그 뒤는 &apos;기간 만료와 잠금&apos; 조항에 따릅니다.</li>
                <li>환불은 아래 운영자 연락처로 요청합니다. 카드 결제 취소는 카드사 사정에 따라 며칠 걸릴 수 있습니다.</li>
              </ol></section>
            <section>{H("강의 판매")}
              <ol>
                <li>강사 플랫폼에서 학습자에게 강의·이용권을 파는 사람은 강사입니다. 운영자는 판매 계약의 당사자가 아니며, 학습자가 낸 돈을 받거나 보관하지 않습니다. 대금은 강사가 정한 방법(강사 계좌 무통장입금 또는 강사 본인 명의 결제대행 계약)으로 강사에게 직접 갑니다.</li>
                <li>강사는 판매 설정에 상호(이름)·연락처 등 판매자 정보를 사실대로 적어야 하며, 이 정보는 구매 화면과 화면 아래에 표시됩니다.</li>
                <li>사업자등록·통신판매업 신고·세금 신고, 학습자의 청약철회와 환불, 판매에 관한 분쟁은 강사가 「전자상거래 등에서의 소비자보호에 관한 법률」 등 관련 법령에 따라 처리합니다.</li>
                <li>강사 본인 결제대행 계정의 키와 입금 계좌는 강사가 관리합니다. 운영자는 결제대행 비밀 키를 암호화해 보관하고 결제 확인·환불에만 씁니다.</li>
                <li>학습자와 강사 사이에 분쟁이 생기면 운영자는 법령이 허용하는 범위에서 판매자 정보 확인 등 해결에 협조합니다.</li>
              </ol></section>
            <section>{H("강의와 사이트 내용")}
              <ol>
                <li>강사가 올린 강의·자료와 꾸민 사이트 페이지의 권리와 책임은 강사에게 있습니다. 운영자는 서비스를 제공하는 데 필요한 범위(보관·전송·화면 표시)에서만 씁니다.</li>
                <li>강사는 다른 사람의 저작권·상표권·초상권을 침해하는 내용, 법령에 어긋나거나 음란·폭력적인 내용, 거짓·과장 광고를 올리면 안 됩니다.</li>
                <li>운영자는 이런 내용을 알게 되거나 권리자의 요청을 받으면 그 내용을 숨기고 강사에게 알릴 수 있습니다.</li>
              </ol></section>
            <section>{H("학습자의 개인정보")}
              <ol>
                <li>강사 플랫폼 학습자의 개인정보는 강사가 강의 운영을 위해 처리하며, 운영자는 강사의 위탁을 받아 서비스(보관·알림 발송 등)를 운영합니다.</li>
                <li>강사는 학습자 개인정보를 강의 운영과 판매 밖의 목적으로 쓰거나 다른 사람에게 주면 안 되고, 관리자 계정을 안전하게 관리해야 합니다.</li>
                <li>계약이 끝난 뒤 학습자 정보는 &apos;기간 만료와 잠금&apos; 조항의 보관 기간과 <Link to="/privacy">개인정보 처리방침</Link>에 따라 처리합니다.</li>
              </ol></section>
            <section>{H("서비스 변경과 종료")}
              <ol>
                <li>운영자는 점검·장애 대응 등으로 서비스를 잠시 멈출 수 있으며, 미리 알릴 수 있으면 미리 알립니다.</li>
                <li>운영자가 서비스를 끝내려면 적어도 90일 전에 알리고, 남은 기간 금액을 위약금 없이 돌려드리며, 강사가 자료를 내려받을 수 있게 합니다.</li>
              </ol></section>
            <section>{H("해지와 이용 제한")}
              <ol>
                <li>강사는 언제든 해지를 요청할 수 있습니다. 환불은 &apos;연회비 환불&apos; 조항에 따릅니다.</li>
                <li>강사가 이 약관을 크게 어기면 운영자는 고칠 기간을 주고 알린 뒤 이용을 제한하거나 해지할 수 있습니다. 다만 법령 위반이 뚜렷하거나 다른 사람에게 급한 피해가 생기면 먼저 제한하고 나중에 알릴 수 있습니다.</li>
              </ol></section>
            <section>{H("책임의 제한")}
              <ol>
                <li>운영자는 천재지변, 강사의 잘못, 운영자가 통제할 수 없는 통신 장애로 생긴 손해에는 책임을 지지 않습니다. 다만 운영자의 고의나 중대한 과실이 있으면 그렇지 않습니다.</li>
                <li>운영자는 강사와 학습자 사이의 판매와 강의 내용에 대해서는 책임을 지지 않습니다.</li>
              </ol></section>
            <section>{H("분쟁 해결")}
              <p>이 약관과 관련한 분쟁은 서로 협의해 해결하고, 협의가 되지 않으면 「민사소송법」에 따른 관할 법원에서 해결합니다. 이 약관은 대한민국 법에 따릅니다.</p></section>
            <section><h2>부칙</h2><p>이 약관은 {d.instructor_effective_date || d.effective_date}부터 시행합니다.{d.revised_date ? ` ${d.revised_date} 개정: '연회비 환불'에서 환불하면 그 결제의 남은 기간만 끝나고 미리 낸 다음 기간은 남는다는 것을 실제 처리대로 밝혔습니다.` : ""}</p><OperatorBox d={d} /></section>
          </>
        );
      }}
    </Shell>
  );
}

export function Privacy() {
  return (
    <Shell title="개인정보 처리방침">
      {(d) => {
        const t = d.tenant;
        const officerName = d.officer?.name;
        const officerContact = d.officer?.contact;
        let n = 0;
        const H = (text) => <h2>{++n}. {text}</h2>;   // 절 번호(켜진 절만 세어 매긴다)
        return (
          <>
            <p className="muted">시행일: {d.effective_date}</p>
            <p>{opName(d)}(이하 &quot;운영자&quot;)는 {svc(d)}을(를) 운영하면서 「개인정보 보호법」에 따라 회원의 개인정보를 보호하고, 관련 고충을 빠르게 처리하기 위해 다음과 같이 처리방침을 둡니다.</p>
            {t && (
              <div className="alert info"><div>
                <b>{t.name}</b> 소속 회원의 개인정보는 {t.name}이(가) 교육 운영을 위해 처리하는 정보이며, 운영자는 {t.name}의 위탁을 받아 서비스를 운영합니다.
                {(t.officer || t.contact) && <> {t.name}의 개인정보 담당: {[t.officer, t.contact].filter(Boolean).join(" · ")}</>}
              </div></div>
            )}

            <section>{H("처리하는 개인정보와 목적")}
              <table className="legal-table"><thead><tr><th>구분</th><th>항목</th><th>목적</th></tr></thead><tbody>
                <tr><td>회원가입(필수)</td><td>아이디, 이름, 비밀번호(암호화해 저장)</td><td>회원 식별, 로그인, 부정 이용 방지</td></tr>
                <tr><td>회원가입(선택)</td><td>이메일, 휴대폰 번호</td><td>알림 발송(수강 안내·마감 알림 등), 문의 답변</td></tr>
                <tr><td>기관 회원</td><td>소속 부서, 직책, 사번(기관이 등록한 경우)</td><td>기관의 교육 배정·이수 관리·보고</td></tr>
                <tr><td>학습</td><td>수강 내역, 영상 시청 구간·진도, 시험 답안·점수, 과제 제출물, 출석, 댓글·게시글·기록지, 만족도</td><td>교육 제공, 이수 판정, 성적 처리, 수료 증빙</td></tr>
                <tr><td>자동 수집</td><td>접속 IP, 브라우저·기기 정보, 접속 일시, 로그인 기록</td><td>보안, 동시 접속·기기 제한, 부정 수강 확인, 오류 확인</td></tr>
                {d.social_login?.length > 0 && <tr><td>소셜 로그인(선택)</td><td>{d.social_login.join("·")}에서 받은 고유 식별값, 이름, 이메일</td><td>간편 로그인</td></tr>}
                {d.payments && <tr><td>유료 결제</td><td>주문 내역, 결제 금액·수단, 결제 승인 정보(카드 번호는 결제 대행사가 처리하며 운영자는 보관하지 않음)</td><td>결제·환불 처리, 법령상 기록 보관</td></tr>}
              </tbody></table>
            </section>

            <section>{H("보유 기간과 파기")}
              <ol>
                <li>회원 정보는 탈퇴할 때까지 보관합니다.</li>
                <li>탈퇴하면 이름·아이디·이메일·휴대폰·비밀번호를 바로 지웁니다. 이수 증빙을 위한 학습 기록은 누구인지 알 수 없는 상태로 {d.retention_days}일 동안 보관한 뒤, 남은 식별 정보(사번·접속 기록의 IP·학습 메모 등)를 지우고 개인을 알아볼 수 없는 통계로만 남깁니다. {t ? `이 기간은 ${t.name}이(가) 정합니다.` : ""}</li>
                {d.payments && <li>결제·환불 기록은 「전자상거래 등에서의 소비자보호에 관한 법률」에 따라 5년, 소비자 불만·분쟁 처리 기록은 3년 보관합니다.</li>}
                <li>전자 파일은 되살릴 수 없는 방법으로 지웁니다. 장애 대비 백업본에 남은 정보는 백업 보관 주기가 지나면 함께 지워집니다.</li>
              </ol></section>

            <section>{H("제3자 제공")}
              <p>운영자는 회원의 개인정보를 위 목적 밖으로 쓰거나 다른 곳에 제공하지 않습니다. 다만 회원이 동의한 경우, 법령에 따라 수사기관 등이 요청한 경우는 예외입니다.
                기관 회원의 학습 기록은 소속 기관의 담당자(관리자·강사·부서 관리자)가 교육 관리를 위해 봅니다.</p></section>

            <section>{H("처리 위탁")}
              {d.processors.length ? (
                <table className="legal-table"><thead><tr><th>맡긴 곳</th><th>맡긴 일</th></tr></thead><tbody>
                  {d.processors.map((x) => <tr key={x.name + x.task}><td>{x.name}</td><td>{x.task}</td></tr>)}
                </tbody></table>
              ) : <p>지금은 개인정보 처리를 다른 업체에 맡기지 않습니다.</p>}
              <p className="small muted">위탁 업체가 바뀌면 이 처리방침에 바로 반영합니다.</p></section>

            {d.overseas.length > 0 && (
              <section>{H("국외 이전")}
                <p>AI 기능 등을 위해 아래와 같이 개인정보가 국외로 전송됩니다. 기관이 AI 기능을 끄면 전송되지 않으며, 원하지 않으면 AI 기능을 쓰지 않으면 됩니다(다른 서비스 이용에는 영향이 없습니다).</p>
                <table className="legal-table"><thead><tr><th>받는 곳(나라)</th><th>목적</th><th>항목</th><th>시기·방법</th><th>보유</th></tr></thead><tbody>
                  {d.overseas.map((x) => <tr key={x.name}><td>{x.name} ({x.country})</td><td>{x.task}</td><td>{x.items}</td><td>{x.when}</td><td>{x.keep}</td></tr>)}
                </tbody></table></section>
            )}

            <section>{H("회원의 권리와 행사 방법")}
              <ol>
                <li>회원은 언제든지 자기 개인정보를 보거나 고치거나 지우거나 처리를 멈추라고 요청할 수 있습니다.</li>
                <li>로그인 뒤 <b>내 계정 → 정보</b>에서 고칠 수 있고, <b>내 계정 → 개인정보</b>에서 내 정보와 학습 기록을 내려받거나 삭제를 요청할 수 있습니다. 탈퇴도 내 계정에서 할 수 있습니다.</li>
                <li>기관 회원의 요청은 소속 기관 담당자가 처리하며, 이수 기록처럼 기관이 법령·내부 규정에 따라 보관해야 하는 정보는 바로 지우지 못할 수 있습니다.</li>
                <li>대리인을 통해서도 요청할 수 있으며, 이때는 위임 사실을 확인합니다.</li>
              </ol></section>

            <section>{H("안전성 확보 조치")}
              <ul>
                <li>비밀번호는 되돌릴 수 없는 방식(bcrypt)으로 암호화해 저장합니다.</li>
                <li>모든 통신은 암호화(HTTPS)합니다.</li>
                <li>기관마다 데이터를 분리하고, 담당자에게 필요한 권한만 줍니다. 관리자가 개인정보를 다룬 기록(감사 기록)을 남깁니다.</li>
                <li>비밀번호를 여러 번 틀리면 로그인을 잠시 막고, 동시 로그인·기기 수를 제한할 수 있습니다.</li>
                <li>데이터는 정기적으로 백업합니다.</li>
              </ul></section>

            <section>{H("쿠키 등 자동 수집 장치")}
              <p>서비스는 광고·추적용 쿠키나 외부 분석 도구를 쓰지 않습니다. 로그인 상태와 고른 기관을 기억하기 위해 브라우저 저장소(localStorage)에 로그인 토큰·기기 구분값을 둡니다. 로그아웃하면 로그인 토큰이 지워지고, 브라우저에서 사이트 데이터를 지우면 모두 사라집니다.</p></section>

            <section>{H("만 14세 미만 아동")}
              <p>만 14세 미만 아동의 개인정보는 법정대리인의 동의를 받아 처리합니다. 학교 등 기관을 통해 가입하는 경우 기관이 법정대리인의 동의를 받습니다.</p></section>

            <section>{H("개인정보 보호책임자")}
              {(officerName || officerContact) ? (
                <dl className="kv legal-kv">
                  {officerName && <><dt>보호책임자</dt><dd>{officerName}</dd></>}
                  {officerContact && <><dt>연락처</dt><dd>{officerContact}</dd></>}
                </dl>
              ) : <p>개인정보 관련 문의는 운영자에게 해 주세요.</p>}
              {t && (t.officer || t.contact) && <p>{t.name} 소속 회원은 {t.name}의 담당자({[t.officer, t.contact].filter(Boolean).join(" · ")})에게 먼저 문의하면 더 빨리 처리됩니다.</p>}
            </section>

            <section>{H("권익 침해 구제")}
              <p>개인정보 침해로 상담이나 구제가 필요하면 아래 기관에 문의할 수 있습니다.</p>
              <ul>
                <li>개인정보침해 신고센터: privacy.kisa.or.kr / 국번 없이 118</li>
                <li>개인정보 분쟁조정위원회: www.kopico.go.kr / 1833-6972</li>
                <li>대검찰청: www.spo.go.kr / 국번 없이 1301</li>
                <li>경찰청: ecrm.police.go.kr / 국번 없이 182</li>
              </ul></section>

            <Extra title={`${t?.name || "기관"} 추가 안내`} text={t?.privacy_extra} />

            <section>{H("처리방침의 변경")}
              <p>이 처리방침은 {d.effective_date}부터 시행합니다. 내용이 바뀌면 시행 7일 전부터 서비스에 알립니다.</p>
              <OperatorBox d={d} /></section>
          </>
        );
      }}
    </Shell>
  );
}
