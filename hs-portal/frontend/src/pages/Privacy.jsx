import { useState } from "react";
import { ORG } from "../org";
import { IS_DEV_SITE } from "../devsite";

const cellHead = { border: "1px solid var(--line)", padding: "8px 10px", textAlign: "left", fontWeight: 700 };
const cell = { border: "1px solid var(--line)", padding: "8px 10px", verticalAlign: "top" };

// 2026-12-28 시행 개정(2026-11-26 대표님 확인, 11-27 공지): AI 기능 범위, 기록해 이용권 결제·도입 신청·
// 개발자 문의 정보와 보관 기간, 위탁(메일 직접 발송·토스페이먼츠·Apple), 보호책임자.
// 시행일 전에는 지금 방침 위에 '바뀌는 방침 보기'가 나오고, 시행일이 되면 저절로 새 방침이 나간다.
const NEXT_DATE = "2026-12-28";
// 학교 미리보기 개정(2026-12-01 대표 결정 4: 12-28 개정과 따로, 오픈 7일 전 공지).
// 오픈일이 정해지면 여기에 넣는다 → 그날 7일 전부터 '바뀌는 방침' 안내가 뜨고, 그날부터 저절로 적용된다.
// 2026-12-01 사용자: "오픈일은 오늘이야" → 오늘 바로 적용(7일 전 공지 없이). 12-28 개정(v2)과는 따로 켜진다.
// 비워 두면 화면에 아무것도 안 보인다. 검토용으로는 /privacy?draft=preview 로 개정안을 볼 수 있다.
const PV_DATE = "2026-12-01";
// 패밀리 사이트 통합 로그인 개정(2026-12-05 사용자 지시: 가입·로그인 화면 '계정 하나로 패밀리 사이트' 안내와 함께).
// 공지하는 날 + 7일을 넣는다(불리한 변경 아님). 비워 두면 운영엔 안 보이고, 개발 서버·/privacy?draft=family 에서만 미리 본다.
const FAM_DATE = "2026-12-12";
function kstToday() {
  return new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

// 개인정보보호법 제30조에 따른 개인정보처리방침.
// 운영 기관 정보는 src/org.js 에서 가져온다. 오픈 전 그 파일의 [ ] 값을 채우면 된다.
export default function Privacy() {
  const live = kstToday() >= NEXT_DATE;
  const [preview, setPreview] = useState(false);
  const draft = typeof window !== "undefined" && new URLSearchParams(window.location.search).get("draft") === "preview";
  const pvLive = !!PV_DATE && kstToday() >= PV_DATE;
  const [preview3, setPreview3] = useState(draft);
  const v3 = pvLive || preview3;
  const v2 = live || preview;
  // 두 개정은 따로 켜진다: 학교 미리보기(v3) 내용은 지금 방침에도, 12-28 개정에도 덧붙는다.
  const v3Date = PV_DATE || "미정(학교 미리보기 오픈일)";
  const effective = v2 && v3 ? (PV_DATE && PV_DATE > NEXT_DATE ? PV_DATE : NEXT_DATE) : v3 ? v3Date : v2 ? NEXT_DATE : ORG.privacyEffectiveDate;
  // 바로 앞 방침이 시작된 날(맨 아래 '이전 방침' 문구용)
  const prevStart = v2 && v3 ? (PV_DATE && PV_DATE <= NEXT_DATE ? PV_DATE : NEXT_DATE) : ORG.privacyEffectiveDate;
  const officer = v2 ? ORG.privacyOfficer2 : null;
  const draftFam = typeof window !== "undefined" && new URLSearchParams(window.location.search).get("draft") === "family";
  const famLive = !!FAM_DATE && kstToday() >= FAM_DATE;
  const [preview4, setPreview4] = useState(draftFam);
  const v4 = famLive || preview4;
  const famDateText = FAM_DATE || "공지일부터 7일 뒤";
  return (
    <div className="wrap" style={{ maxWidth: 820, padding: "40px 0 70px" }}>
      <span className="label" style={{ color: "var(--signal-deep)" }}>개인정보처리방침</span>
      <h1 style={{ fontSize: 28, margin: "8px 0 6px" }}>{ORG.serviceName} 개인정보처리방침</h1>
      <p style={{ color: "var(--steel)", fontSize: 14, marginTop: 0 }}>
        시행일: {v4 && !famLive ? famDateText : effective}{(preview && !live) || (preview3 && !pvLive) || (preview4 && !famLive) ? " (시행 예정)" : ""} · 운영: {ORG.operator}
      </p>

      {!famLive && (FAM_DATE || draftFam || IS_DEV_SITE) && (
        <div style={{ marginTop: 18, padding: "14px 16px", border: "1px solid var(--signal-deep)", borderRadius: 10, fontSize: 14.5, lineHeight: 1.7 }}>
          <b>개인정보처리방침이 {famDateText}부터 바뀝니다(패밀리 사이트 통합 로그인).</b>
          <p style={{ margin: "4px 0 10px" }}>
            우리동네 직업계고 계정으로 같은 운영자의 패밀리 사이트(기록해·준비해·출근해)에 로그인하는 것과,
            이때 함께 쓰는 회원 정보를 밝힙니다. 시행일 전까지는 지금 방침이 적용됩니다.
          </p>
          <button type="button" className="btn btn-sm" onClick={() => setPreview4((v) => !v)}>
            {preview4 ? "지금 방침 보기" : "바뀌는 방침 보기"}
          </button>
        </div>
      )}

      {!pvLive && (PV_DATE || draft) && (
        <div style={{ marginTop: 18, padding: "14px 16px", border: "1px solid var(--signal-deep)", borderRadius: 10, fontSize: 14.5, lineHeight: 1.7 }}>
          <b>개인정보처리방침이 {PV_DATE || "학교 미리보기 오픈일"}부터 바뀝니다(학교 미리보기).</b>
          <p style={{ margin: "4px 0 10px" }}>
            학교 미리보기의 학교·학과 문의, 학교 설명회 신청(비회원·만 14세 미만 보호자 휴대폰 인증 포함), 선배 이야기,
            방문 통계에서 다루는 개인정보와 학교 제공·보관 기간을 추가합니다. 시행일 전까지는 지금 방침이 적용됩니다.
          </p>
          <button type="button" className="btn btn-sm" onClick={() => setPreview3((v) => !v)}>
            {preview3 ? "지금 방침 보기" : "바뀌는 방침 보기"}
          </button>
        </div>
      )}

      {!live && (
        <div style={{ marginTop: 18, padding: "14px 16px", border: "1px solid var(--signal-deep)", borderRadius: 10, fontSize: 14.5, lineHeight: 1.7 }}>
          <b>개인정보처리방침이 {NEXT_DATE}부터 바뀝니다.</b>
          <p style={{ margin: "4px 0 10px" }}>
            AI 기능(면접 질문·하루 일기 돌아보기·AI 도우미), 기록해 이용권 결제·학교 도입 신청·개발자 문의 정보와
            보관 기간, 처리 위탁 업체, 개인정보 보호책임자를 실제대로 고칩니다. 시행일 전까지는 지금 방침이 적용됩니다.
          </p>
          <button type="button" className="btn btn-sm" onClick={() => setPreview((v) => !v)}>
            {preview ? "지금 방침 보기" : "바뀌는 방침 보기"}
          </button>
        </div>
      )}

      <div style={{ display: "grid", gap: 26, marginTop: 28, fontSize: 14.5, lineHeight: 1.75, color: "var(--ink-soft)" }}>
        <Section title="1. 총칙">
          <p>
            {ORG.operator}(이하 ‘운영자’)은(는) {ORG.serviceName} 서비스(이하 ‘서비스’)를 운영하며,
            「개인정보 보호법」 등 관계 법령을 준수하고 이용자의 개인정보를 보호하기 위해
            본 개인정보처리방침을 수립·공개합니다.
          </p>
        </Section>

        <Section title="2. 수집하는 개인정보 항목과 방법">
          <p>서비스는 다음의 개인정보를 수집합니다.</p>
          <ul>
            <li>
              <b>회원가입(학생·학교 계정):</b> 이메일, 비밀번호, 이름, 생년월일, 휴대폰번호<br />휴대폰번호는 본인확인(SMS 인증)과 아이디·비밀번호 찾기에 사용되는 필수 항목입니다.<br />만 14세 미만 아동의 경우 법정대리인의 전자우편 주소를 추가로 수집합니다.
              {v4 && <><br />이 계정으로 운영자가 함께 운영하는 패밀리 사이트(기록해·준비해·출근해)에 따로 가입하지 않고 로그인할 수 있습니다(아래 3·5번).</>}
            </li>
            <li>
              <b>학교 문의하기:</b> 문의 내용, 그리고 답변을 받기 위한 연락처로
              이메일 또는 전화번호 중 이용자가 입력한 항목. 성명은 선택 사항입니다.
            </li>
            <li>
              <b>기록해 전국·지역 게시판:</b> 학생이 쓴 글·댓글(답글 포함)의 내용과 작성 일시, 말머리,
              공감(글·댓글)·스크랩·신고·차단 기록, 글 조회 기록(조회수를 한 사람에 한 번만 세기 위해 본 글과 회원을 기록),
              게시판 알림 기록, 글을 쓸 때의 학교(지역 게시판의 시·도를 정하는 데 씁니다).
              앱 알림을 받는 경우 휴대폰의 알림 토큰.
            </li>
            {v2 && (
              <>
                <li>
                  <b>기록해 개인 이용권 구매:</b> 신청자 이름, 휴대폰 번호, 입금자명(계좌 입금),
                  보호자 연락처와 보호자 동의 여부, 주문·결제 기록(이용권 종류, 금액, 결제 수단, 결제·환불 일시),
                  환불받을 계좌(환불을 요청한 경우). 카드 번호는 결제대행사가 처리하며 서비스는 보관하지 않습니다.
                </li>
                <li>
                  <b>기록해 학교 단체 도입 신청(로그인 없이):</b> 학교명, 담당자 이름, 전화번호, 이메일, 문의 내용
                </li>
                <li>
                  <b>개발자에게 보내기(선생님·학교 계정):</b> 문의 내용, 답장 받을 이메일, 연락처(선택)
                </li>
                <li>
                  <b>AI 기능을 쓰는 경우:</b> AI에 요청한 글과 그 결과, AI 도우미에 쓴 질문, 하루 이용 횟수
                </li>
              </>
            )}
            {v3 && (
              <>
                <li>
                  <b>학교 미리보기 학교·학과 문의(만 14세 이상 회원):</b> 이름, 이메일(우동직 계정), 문의 내용,
                  문의할 곳(학교·학과)과 유형, 민감한 내용인지 여부
                </li>
                <li>
                  <b>학교 미리보기 설명회 신청:</b> (계정 신청) 이름, 이메일 / (비회원 신청) 신청자 이름, 보호자 휴대폰번호,
                  이메일 · 공통으로 구분(중학생·학부모)·학년·참석 인원·관심 학과·궁금한 점 · 신청하는 학생이 만 14세
                  미만이면 보호자 휴대폰 인증 일시
                </li>
                <li>
                  <b>학교 미리보기 선배 이야기(재학생·졸업생):</b> 작성자 이름, 연도·학년(또는 졸업 연도)·학과·성별(선택),
                  글 내용, 글 비밀번호(암호화해 저장)
                </li>
                <li>
                  <b>학교 선생님 계정(학교 미리보기 담당):</b> 이름, 학교 이메일, 담당(입학·학과)
                </li>
              </>
            )}
            <li>
              <b>본인확인(SMS·이메일 인증):</b> 휴대폰번호, 인증번호 발급·확인 일시,
              요청 IP 주소를 수집합니다.
            </li>
            <li>
              <b>자동 수집:</b> 서비스 이용 과정에서 접속 로그와 학교 조회 기록이 생성됩니다.
              또한 관리자 계정이 개인정보를 처리한 경우, 「개인정보의 안전성 확보조치 기준」
              제8조에 따라 처리자의 계정·IP 주소·브라우저 정보·처리 일시가 기록됩니다.
              {v3 && (
                <> 학교 미리보기 방문 통계를 위해 브라우저에 저장한 임의 식별값(없으면 IP 주소·브라우저 정보)을
                  학교·날짜와 함께 <b>되돌릴 수 없게 바꾼 값</b>과 들어온 경로(배너·QR 등)를 기록하며, 원래 값은
                  저장하지 않습니다. 민감한 문의를 선생님이 열어 본 경우 열어 본 사람과 일시를 기록합니다.</>
              )}
            </li>
          </ul>
          <p>
            개인정보는 이용자가 회원가입·문의 등 서비스 이용 과정에서 직접 입력하는 방식으로 수집합니다.
          </p>
        </Section>

        <Section title="3. 개인정보의 수집·이용 목적">
          <ul>
            <li>회원 식별 및 로그인, 서비스 제공</li>
            <li>휴대폰·이메일을 통한 본인확인, 아이디·비밀번호 찾기, 부정가입 방지</li>
            <li>만 14세 미만 아동의 법정대리인 동의 확인</li>
            <li>학교 문의에 대한 답변 발송</li>
            <li>즐겨찾기 등 이용자 요청 기능 제공</li>
            <li>
              학교 안내 자료 발송 (이용자가 학교 상세 페이지에서 그 학교의 &lsquo;안내 자료 받기&rsquo;에
              따로 동의한 경우에만, 가입한 이메일로 서비스가 대신 발송)
            </li>
            {v2 ? (
              <>
                <li>
                  AI 기능 제공 (이용자가 동의하고 요청한 경우에만): 자기소개서 문장 정제·경험 분석·초안,
                  면접 질문 만들기, 하루 일기 돌아보기, AI 도우미 답변
                </li>
                <li>기록해 이용권 판매·결제·환불, 무료 체험 종료 안내(화면·앱 알림)</li>
                <li>학교 도입 상담, 선생님·학교의 문의 답변</li>
              </>
            ) : (
              <li>
                자기소개서 작성 지원 (이용자가 동의하고 요청한 경우에만,
                작성한 글의 문장 정제·경험 분석)
              </li>
            )}
            <li>
              기록해 전국·지역 게시판 운영(다른 학생에게 익명 표시, 같은 시·도 학생만 지역 게시판 보기,
              신고 처리, 내 글에 달린 댓글 알림)
            </li>
            {v3 && (
              <li>
                학교 미리보기: 학교·학과 문의 답변과 요청 자료 전달, 학교 설명회 신청 관리·안내, 선배 이야기 게시,
                방문 통계
              </li>
            )}
            {v4 && (
              <li>
                패밀리 사이트 통합 로그인: 같은 이메일·비밀번호로 기록해·준비해·출근해에 로그인하고, 회원을 알아보는 데
                회원 정보(이메일, 이름, 휴대폰번호, 생년월일, 회원 종류, 소속 학교·학과·학년·반, 재학생 인증 상태)를 함께 씁니다.
                비밀번호는 우리동네 직업계고에만 암호화해 저장합니다. 각 사이트에서 따로 수집·이용하는 정보는 그 사이트의
                개인정보처리방침을 따릅니다.
              </li>
            )}
            <li>서비스 운영·개선 및 통계</li>
          </ul>
        </Section>

        <Section title="4. 개인정보의 보유·이용 기간 및 파기">
          <ul>
            <li>
              <b>회원 정보:</b> 회원 탈퇴 시 지체 없이 파기합니다. 탈퇴 시 즐겨찾기·
              학교생활 일지·재학생 인증 기록·진로테스트 결과·본인확인 기록·학교 안내 자료 받기 동의
              기록을 함께 삭제합니다.
            </li>
            <li>
              <b>학교 안내 자료 받기 동의 기록:</b> 동의를 철회(학교 상세 페이지 또는 메일의
              &lsquo;그만 받기&rsquo;)하거나 탈퇴할 때 지체 없이 파기합니다. 이 기능에서 학교에는 받는
              사람 수만 보이며, 이메일·이름은 학교에 제공하지 않습니다.
            </li>
            <li>
              <b>기록해 게시판 글·댓글:</b> 작성자가 지우면 화면에서 바로 사라지며, 신고·권리침해 대응을
              위해 보관하다가 회원 탈퇴 시 공감·스크랩·조회·신고·차단·알림 기록과 함께 파기합니다.
            </li>
            <li>
              <b>본인확인 기록:</b> 인증번호 발급 후 24시간 이내에 파기합니다.
            </li>
            <li>
              <b>법정대리인 동의 기록:</b> 동의 사실을 입증하기 위해 아동 회원이 탈퇴할 때까지
              보관하며, 동의 없이 만료된 요청은 즉시 파기합니다.
            </li>
            <li>
              <b>관리자 처리 기록:</b> 「개인정보의 안전성 확보조치 기준」 제8조에 따라
              1년간 보관 후 파기합니다. 이는 법령상 보존 의무가 있는 정보로, 회원 탈퇴 시에도
              계정 연결만 끊고 기록 자체는 보존 기간까지 유지합니다(개인정보 보호법 제21조 제1항 단서).
            </li>
            <li>
              <b>학교 문의:</b> 접수일로부터 365일 보관 후 파기하며, 해당 학교가 문의를
              삭제하거나 이용자가 삭제를 요청하면 즉시 파기합니다. 답변 완료 후 연락처는
              보유기간 내에서 답변 발송 목적으로만 이용됩니다.
            </li>
            {v2 && (
              <>
                <li>
                  <b>결제·환불 기록:</b> 「전자상거래 등에서의 소비자보호에 관한 법률」에 따라 계약·결제 기록은
                  5년, 소비자 불만·분쟁 처리 기록은 3년 보관합니다. 탈퇴해도 이 기간 동안은 다른 정보와 분리해
                  보관하고, 기간이 지나면 파기합니다.
                </li>
                <li>
                  <b>환불받을 계좌:</b> 환불을 마치면 지체 없이 파기합니다.
                </li>
                <li>
                  <b>학교 도입 신청·개발자에게 보내기:</b> 처리를 마친 날부터 1년 보관 후 파기합니다.
                  학교 계약·입금으로 이어진 기록은 위 결제 기록과 같이 5년 보관합니다.
                </li>
              </>
            )}
            {v3 && (
              <>
                <li>
                  <b>학교 미리보기 설명회 신청:</b> 설명회 날로부터 30일 뒤 이름·연락처·이메일·궁금한 점·보호자
                  인증 일시를 자동으로 파기합니다(신청 인원 등 통계만 남김).
                </li>
                <li>
                  <b>학교 미리보기 자료 요청으로 받은 파일:</b> 보낸 날로부터 30일 뒤 자동으로 파기합니다.
                </li>
                <li>
                  <b>선배 이야기:</b> 글이 게시되어 있는 동안 보관하고, 작성자나 학교가 글을 지우면 작성자 이름을
                  함께 파기합니다.
                </li>
                <li>
                  <b>민감한 문의 열람 기록:</b> 「개인정보의 안전성 확보조치 기준」 제8조에 따라 2년 보관 후 파기하며,
                  문의를 지우면 함께 파기합니다.
                </li>
                <li>
                  <b>학교 미리보기 방문 통계:</b> 13개월 보관 후 파기합니다.
                </li>
              </>
            )}
          </ul>
          <p>
            파기 시 전자적 파일은 복구할 수 없는 방법으로 삭제합니다.
          </p>
        </Section>

        <Section title="5. 개인정보의 제3자 제공">
          <p>
            서비스는 원칙적으로 이용자의 개인정보를 외부에 제공하지 않습니다. 다만
            <b> 학교 문의하기</b> 기능의 경우, 답변을 위해 이용자가 남긴 문의 내용과 연락처가
            <b> 문의 대상 학교(학교 계정)</b>에 제공됩니다. 이는 이용자가 문의를 남길 때
            별도로 동의한 범위에서만 이루어지며, 답변 발송 외의 목적으로 이용되지 않습니다.
          </p>
          {v4 && (
            <p style={{ marginTop: 10 }}>
              패밀리 사이트(기록해·준비해·출근해)는 같은 운영자({ORG.operator})가 운영하므로, 통합 로그인을 위해 회원 정보를
              함께 쓰는 것은 제3자 제공이 아닙니다.
            </p>
          )}
          {v3 && (
            <>
              <p style={{ marginTop: 10 }}>
                학교 미리보기에서는 이용자가 문의·신청할 때 따로 동의한 경우에만 아래와 같이 해당 학교에 제공합니다.
              </p>
              <table style={{ width: "100%", borderCollapse: "collapse", marginTop: 10, fontSize: 14 }}>
                <thead>
                  <tr style={{ background: "var(--surface)" }}>
                    <th style={cellHead}>받는 자</th>
                    <th style={cellHead}>목적</th>
                    <th style={cellHead}>항목</th>
                    <th style={cellHead}>보유·이용 기간</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td style={cell}>문의한 학교(담당 선생님)</td>
                    <td style={cell}>학교·학과 문의 답변, 요청 자료 보내기</td>
                    <td style={cell}>이름, 문의 내용(이메일은 제공하지 않음)</td>
                    <td style={cell}>접수일로부터 1년</td>
                  </tr>
                  <tr>
                    <td style={cell}>신청한 설명회를 여는 학교</td>
                    <td style={cell}>설명회 운영(명단 확인, 당일 안내)</td>
                    <td style={cell}>
                      (계정) 이름, 이메일 / (비회원) 신청자 이름, 보호자 휴대폰번호, 이메일 · 구분·학년·인원·관심 학과·궁금한 점
                    </td>
                    <td style={cell}>설명회 날로부터 30일</td>
                  </tr>
                </tbody>
              </table>
            </>
          )}
        </Section>

        <Section title="6. 개인정보 처리업무의 위탁">
          <p>
            서비스는 원활한 운영을 위해 아래와 같이 개인정보 처리업무를 위탁하고 있습니다.
            위탁계약 시 개인정보 보호법 제26조에 따라 목적 외 처리 금지, 안전성 확보조치,
            재위탁 제한, 관리·감독, 손해배상 등 책임에 관한 사항을 계약서에 명시하고 있습니다.
          </p>
          <table style={{ width: "100%", borderCollapse: "collapse", marginTop: 10, fontSize: 14 }}>
            <thead>
              <tr style={{ background: "var(--surface)" }}>
                <th style={cellHead}>수탁자</th>
                <th style={cellHead}>위탁업무 내용</th>
                <th style={cellHead}>보유·이용 기간</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={cell}>{ORG.hostingProvider}</td>
                <td style={cell}>서버 운영 및 데이터 보관(클라우드 인프라 제공)</td>
                <td style={cell}>위탁계약 종료 시까지</td>
              </tr>
              <tr>
                <td style={cell}>우리동네소프트</td>
                <td style={cell}>시스템 개발 및 유지보수(서버·데이터베이스 접근 포함)</td>
                <td style={cell}>위탁계약 종료 시까지</td>
              </tr>
              {/* 메일은 운영 서버(네이버클라우드)의 자체 메일 서버로 직접 보낸다(2026-11-12부터) — 개정판에선 이 줄을 뺀다 */}
              {!v2 && (
                <tr>
                  <td style={cell}>메일 발송 서비스 제공자</td>
                  <td style={cell}>문의 답변·비밀번호 재설정·학교 안내 자료 등 메일 발송</td>
                  <td style={cell}>발송 목적 달성 시까지</td>
                </tr>
              )}
              {v2 && (
                <tr>
                  <td style={cell}>토스페이먼츠 주식회사</td>
                  <td style={cell}>기록해 개인 이용권 카드 결제 처리(카드 결제를 쓰는 경우)</td>
                  <td style={cell}>관련 법령이 정한 기간</td>
                </tr>
              )}
              {/* 실제 발송 업체는 backend/.env 의 SMS_PROVIDER 로 정해진다
                  (현재 sens = 네이버 클라우드 SENS). 업체를 바꾸면 이 줄도
                  반드시 같이 고쳐야 한다 — 수탁자는 사실과 달라선 안 된다.
                  서버 호스팅과 같은 법인이지만 보유 기간이 달라 줄을 나눈다. */}
              <tr>
                <td style={cell}>{ORG.hostingProvider} (SENS)</td>
                <td style={cell}>본인확인 인증번호 및 계정 알림 문자메시지(SMS) 발송</td>
                <td style={cell}>발송 목적 달성 시까지</td>
              </tr>
              <tr>
                <td style={cell}>Google LLC (Firebase Cloud Messaging)</td>
                <td style={cell}>기록해·준비해 앱 알림 발송(알림 토큰, 알림 문구)</td>
                <td style={cell}>발송 목적 달성 시까지</td>
              </tr>
              {v2 && (
                <tr>
                  <td style={cell}>Apple Inc. (Apple 푸시 알림 서비스)</td>
                  <td style={cell}>기록해·준비해 iPhone 앱 알림 전달(알림 토큰, 알림 문구)</td>
                  <td style={cell}>발송 목적 달성 시까지</td>
                </tr>
              )}
              <tr>
                <td style={cell}>Anthropic PBC</td>
                <td style={cell}>
                  {v2
                    ? "AI 기능 제공: 자기소개서 문장 정제·경험 분석·초안, 면접 질문 만들기, 하루 일기 돌아보기, AI 도우미 답변 (이용자가 AI 기능 이용에 동의하고 직접 요청한 경우에만)"
                    : "자기소개서 작성 지원을 위한 문장 정제·경험 분석 (이용자가 AI 기능 이용에 동의하고 직접 요청한 경우에만)"}
                </td>
                <td style={cell}>처리 완료 시까지</td>
              </tr>
            </tbody>
          </table>
          {v2 && (
            <p style={{ marginTop: 10 }}>
              메일은 운영자가 {ORG.hostingProvider} 서버에서 직접 운영하는 메일 서버로 보내며, 별도 업체에 맡기지 않습니다.
            </p>
          )}
          <p style={{ marginTop: 10 }}>
            위탁업무의 내용이나 수탁자가 변경될 경우, 지체 없이 본 방침을 통하여 공개합니다.
          </p>
        </Section>

        <Section title="7. 개인정보의 국외 이전">
          <p>
            서비스는 {v2 ? "AI 기능(자기소개서 문장 정제·경험 분석·초안, 면접 질문, 하루 일기 돌아보기, AI 도우미)" : "자기소개서 작성 지원 기능(AI 문장 정제·경험 분석)"}을 제공하기 위해
            아래와 같이 개인정보를 국외로 이전합니다. 이 기능은{" "}
            <b>이용자가 별도로 동의하고 직접 요청한 경우에만</b> 동작하며,
            {v2
              ? " 처음 AI 기능을 쓸 때 동의 여부를 묻습니다. 동의하지 않아도 AI 기능만 쓸 수 없을 뿐 서비스의 다른 기능은 그대로 이용할 수 있습니다."
              : " 동의하지 않아도 일지 작성·자기소개서 작성 등 서비스의 다른 기능은 제한 없이 이용할 수 있습니다."}
          </p>
          <table style={{ width: "100%", borderCollapse: "collapse", marginTop: 10, fontSize: 14 }}>
            <thead>
              <tr style={{ background: "var(--surface)" }}>
                <th style={cellHead}>구분</th>
                <th style={cellHead}>내용</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={cell}>이전받는 자</td>
                <td style={cell}>Anthropic PBC (미국)</td>
              </tr>
              <tr>
                <td style={cell}>연락처</td>
                <td style={cell}>privacy@anthropic.com</td>
              </tr>
              <tr>
                <td style={cell}>이전 국가</td>
                <td style={cell}>미국</td>
              </tr>
              <tr>
                <td style={cell}>이전 일시 및 방법</td>
                <td style={cell}>
                  이용자가 AI 기능을 요청하는 시점에 암호화된 통신(HTTPS)으로 전송
                </td>
              </tr>
              <tr>
                <td style={cell}>이전 항목</td>
                <td style={cell}>
                  {v2
                    ? "이용자가 AI 기능을 요청한 일지·하루 일기·자기소개서·면접 질문 재료의 본문과 AI 도우미에 쓴 질문"
                    : "이용자가 AI 분석을 요청한 일지·자기소개서의 본문"}
                  <br />
                  <b>
                    이름, 학교명, 이메일, 전화번호 등 개인을 알아볼 수 있는 정보는
                    전송 전에 서비스가 가명으로 바꾸어 처리하므로 이전되지 않습니다.
                  </b>
                </td>
              </tr>
              <tr>
                <td style={cell}>이전 목적</td>
                <td style={cell}>
                  {v2
                    ? "문장 정제, 경험 분석, 자기소개서 초안 작성 지원, 면접 질문 만들기, 하루 일기 돌아보기, AI 도우미 답변"
                    : "문장 정제, 경험 분석, 자기소개서 초안 작성 지원"}
                </td>
              </tr>
              <tr>
                <td style={cell}>보유·이용 기간</td>
                <td style={cell}>
                  처리 완료 시까지. 이전받는 자는 전송된 내용을 인공지능 모델의
                  학습에 이용하지 않습니다.
                </td>
              </tr>
            </tbody>
          </table>
          <p style={{ marginTop: 10 }}>
            또한 기록해·준비해 <b>앱 알림</b>(무료 체험 종료 안내, 내 글에 달린 댓글 등)은
            Google LLC(미국, Firebase Cloud Messaging)를 거쳐 보냅니다. 알림을 보낼 때마다 휴대폰의
            알림 토큰과 알림 문구(댓글 앞부분 등)를 암호화된 통신(HTTPS)으로 전송하며, 발송이 끝나면
            보관하지 않습니다. 휴대폰 설정이나 앱에서 알림을 끄면 전송하지 않습니다.
            {v2 && (
              <> iPhone으로 가는 알림은 같은 정보가 Google을 거쳐 Apple Inc.(미국, Apple 푸시 알림 서비스)로
                전달됩니다. 연락처는 각 회사의 개인정보 문의 창구(Google: policies.google.com/privacy,
                Apple: apple.com/legal/privacy)입니다.</>
            )}
          </p>
          <p style={{ marginTop: 10 }}>
            이용자는 개인정보의 국외 이전을 거부할 수 있습니다. 거부하시더라도
            AI 기능만 이용할 수 없을 뿐, 서비스 이용에 다른 불이익은 없습니다.
            동의는 <b>내 정보</b> 화면에서 언제든지 철회할 수 있습니다.
          </p>
        </Section>

        <Section title="8. 학교생활 일지·일기의 열람 범위">
          <p>
            서비스(기록해, diary.ggm.kr)에서 학생이 작성한 학교생활 일기와 수업 일지는
            <b> 학생이 직접 &lsquo;제출&rsquo;한 경우에만</b> 아래 계정이 열람할 수 있습니다.
            제출하지 않은 기록은 작성자 본인 외에 누구도 볼 수 없습니다.
          </p>
          <ul>
            <li>
              <b>담당 선생님:</b> 재학생 인증을 승인한 학생의 제출 기록.
              소속 학교 전체 학생의 제출 기록도 확인할 수 있습니다.
            </li>
            <li>
              <b>학교 계정:</b> 해당 학교 소속으로 인증된 학생의 제출 기록.
            </li>
            <li>
              <b>포털 관리자:</b> 문의 처리·오류 확인 등 운영에 필요한 경우에 한하여,
              학교를 특정하여 열람합니다. 전체 학생의 기록을 일괄 조회할 수 없도록
              제한하고 있습니다.
            </li>
          </ul>
          <p>
            담당 선생님이 아닌 계정(학교·포털 관리자)이 학생의 기록을 열람한 경우,
            「개인정보의 안전성 확보조치 기준」 제8조에 따라 열람자·열람 대상·일시·
            접속 IP가 기록되며 1년간 보관됩니다.
          </p>
          <p>
            학생은 언제든지 자신이 작성한 기록을 수정하거나 삭제할 수 있으며,
            삭제한 기록은 열람 대상에서도 즉시 제외됩니다.
          </p>
        </Section>

        <Section title="8-2. 기록해 게시판 작성자 확인">
          <p>
            기록해 전국·지역 게시판의 글과 댓글은 다른 학생에게 <b>익명</b>으로 보입니다.
            서비스 운영자는 신고 처리, 권리침해 대응, 수사기관 등의 법령에 따른 요청이 있을 때에만
            작성자(이름·학교·이메일)를 확인하며, 확인한 사실(확인자·일시·접속 IP)을 기록합니다.
            학교·선생님 계정은 기록해 게시판의 작성자를 볼 수 없습니다.
          </p>
        </Section>

        <Section title="9. 만 14세 미만 아동의 개인정보">
          <p>
            서비스는 회원가입 시 생년월일을 확인하여 만 14세 미만 아동 여부를 확인합니다.
            만 14세 미만 아동이 회원가입을 신청하는 경우, 개인정보 보호법 제22조의2에 따라
            <b> 법정대리인의 동의를 받은 후에만 가입이 완료</b>됩니다.
          </p>
          <ul>
            <li>
              가입 신청 시 법정대리인의 전자우편 주소를 입력받아, 해당 주소로 수집 항목·이용
              목적·보유 기간을 안내한 동의 요청 메일을 발송합니다.
              (개인정보 보호법 시행령 제17조의2에 따른 동의 방법)
            </li>
            <li>
              법정대리인이 동의하기 전까지 아동의 계정은 활성화되지 않으며, 서비스를 이용할
              수 없습니다. 동의 요청 링크는 발송일로부터 7일간 유효합니다.
            </li>
            <li>
              법정대리인의 동의를 확인하기 위한 최소한의 정보(법정대리인의 전자우편 주소,
              동의 일시)만 수집하며, 이는 동의 확인 외의 목적으로 이용하지 않습니다.
            </li>
            <li>
              법정대리인은 언제든지 아동의 개인정보에 대한 열람·정정·삭제 및 처리정지를
              요구할 수 있으며, 동의를 철회할 수 있습니다.
            </li>
          </ul>
          <p>
            서비스의 학교 문의하기 기능은 만 14세 이상만 이용할 수 있습니다.
            만 14세 미만 아동으로부터는 문의 목적의 개인정보를 수집하지 않습니다.
          </p>
          {v3 && (
            <ul>
              <li>
                학교 미리보기의 학교·학과 문의와 계정 설명회 신청도 만 14세 이상만 이용할 수 있습니다. 만 14세 미만
                학생은 보호자 계정으로 문의하거나, 보호자가 비회원으로 설명회를 신청할 수 있습니다.
              </li>
              <li>
                비회원 설명회 신청에서 신청하는 학생이 만 14세 미만이면, 「개인정보 보호법 시행령」 제17조의2에 따라
                보호자 휴대폰으로 인증번호 문자를 보내 보호자의 동의를 확인한 뒤에만 접수합니다. 인증 일시는 신청 정보와
                함께 설명회 날로부터 30일 뒤 파기합니다.
              </li>
            </ul>
          )}
        </Section>

        <Section title="10. 이용자와 법정대리인의 권리와 행사 방법">
          <p>
            이용자는 언제든지 자신의 개인정보에 대해 열람·정정·삭제·처리정지를 요청할 수 있습니다.
            회원은 계정 설정에서 직접 정보를 수정하거나 탈퇴할 수 있으며, 문의로 남긴 개인정보의
            삭제는 아래 개인정보 보호책임자에게 요청할 수 있습니다.
          </p>
        </Section>

        <Section title="11. 개인정보의 안전성 확보 조치">
          <ul>
            <li>비밀번호 등 인증정보의 암호화 저장</li>
            <li>통신 구간 암호화(HTTPS) 적용</li>
            <li>개인정보 처리 시스템에 대한 접근 권한 관리</li>
            <li>보유기간이 지난 문의 정보의 자동 파기</li>
          </ul>
        </Section>

        <Section title="12. 개인정보 보호책임자">
          <p>
            서비스는 개인정보 처리에 관한 업무를 총괄하고 이용자의 문의에 대응하기 위해
            아래와 같이 개인정보 보호책임자를 지정하고 있습니다.
          </p>
          {officer ? (
            <div style={{ background: "var(--paper)", border: "1px solid var(--line)", borderRadius: "var(--radius)", padding: "16px 18px", marginTop: 8 }}>
              <div>· 개인정보 보호책임자: {officer.name} · {officer.email} · {officer.phone}</div>
              <div>· 개인정보 보호 담당자(실무): {officer.staffName} · {officer.staffEmail}</div>
            </div>
          ) : (
            <div style={{ background: "var(--paper)", border: "1px solid var(--line)", borderRadius: "var(--radius)", padding: "16px 18px", marginTop: 8 }}>
              <div>· 성명: {ORG.privacyOfficerName}</div>
              <div>· 직책: {ORG.privacyOfficerTitle}</div>
              <div>· 이메일: {ORG.privacyOfficerEmail}</div>
              <div>· 전화: {ORG.privacyOfficerPhone}</div>
            </div>
          )}
          <p style={{ marginTop: 10 }}>
            운영 기관: {ORG.operator} · {ORG.address} · {ORG.contactEmail} · {ORG.contactPhone}
          </p>
        </Section>

        <Section title="13. 권익침해 구제 방법">
          <p>
            개인정보 침해로 인한 상담·신고가 필요한 경우 아래 기관에 문의할 수 있습니다.
          </p>
          <ul>
            <li>개인정보분쟁조정위원회 (privacy.go.kr / 국번없이 1833-6972)</li>
            <li>개인정보침해신고센터 (privacy.kisa.or.kr / 국번없이 118)</li>
            <li>대검찰청 사이버수사과 (spo.go.kr / 1301)</li>
            <li>경찰청 사이버수사국 (ecrm.police.go.kr / 182)</li>
          </ul>
        </Section>

        <Section title="14. 개인정보처리방침의 변경">
          <p>
            본 방침은 법령·서비스 변경에 따라 개정될 수 있으며, 변경 시 서비스 내 공지를 통해
            알립니다.
          </p>
        </Section>

        <p style={{ color: "var(--steel-light)", fontSize: 13, marginTop: 10 }}>
          시행일: {effective}{v2 || v3 ? ` (이전 방침: ${prevStart}부터 ${PV_DATE || v2 ? `${effective} 전날` : "이 개정 시행일 전날"}까지)` : ""}
        </p>
      </div>
    </div>
  );
}

function Section({ title, children }) {
  return (
    <section>
      <h2 style={{ fontSize: 17, marginBottom: 10 }}>{title}</h2>
      <div>{children}</div>
    </section>
  );
}
