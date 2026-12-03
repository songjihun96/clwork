/** 법정 고지 항목을 갖춘 동의 체크(개인정보 보호법 제15조 제2항·제17조 제2항·제23조).
 *  수집·이용, 제3자 제공, 민감정보 동의는 각각 따로 받는다(제22조 제1항). 문구는 docs/학교미리보기_법률검토.md 1·4번. */
export function ConsentCheck({ checked, onChange, title, rows, refuse, id }) {
  return (
    <div className="pv-consent-item">
      <label htmlFor={id}>
        <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span><b>[필수]</b> {title}</span>
      </label>
      <details>
        <summary>내용 보기</summary>
        <dl>
          {rows.map(([k, v]) => (<div key={k}><dt>{k}</dt><dd>{v}</dd></div>))}
          <div><dt>거부할 권리</dt><dd>{refuse}</dd></div>
        </dl>
      </details>
    </div>
  );
}

/** 문의하기 — 수집·이용 / 학교 제공. */
export function askConsents(short) {
  return {
    collect: {
      title: "개인정보 수집·이용에 동의해요",
      rows: [["목적", "문의 접수와 답변 알림"], ["항목", "이름, 이메일(우동직 계정), 문의 내용"],
        ["보유기간", "접수일로부터 1년(학교가 문의를 지우거나 삭제를 요청하면 바로 파기)"]],
      refuse: "동의하지 않을 수 있어요. 다만 동의하지 않으면 문의를 남길 수 없어요.",
    },
    provide: {
      title: `문의 내용을 ${short}에 전달하는 데(제3자 제공) 동의해요`,
      rows: [["받는 곳", `${short}(문의를 받는 담당 선생님)`], ["목적", "문의 답변, 자료 보내기"],
        ["항목", "이름, 문의 내용 (이메일은 학교에 주지 않아요)"], ["보유기간", "접수일로부터 1년"]],
      refuse: "동의하지 않을 수 있어요. 다만 동의하지 않으면 문의를 남길 수 없어요.",
    },
    sensitive: {
      title: "민감정보(건강 등) 처리에 동의해요",
      rows: [["목적", "문의 답변"], ["항목", "문의에 적은 건강 등 민감한 내용"],
        ["보는 사람", "담당 선생님과 총괄 선생님만 열어 볼 수 있고, 열어 볼 때마다 기록이 남아요"],
        ["보유기간", "접수일로부터 1년"]],
      refuse: "동의하지 않을 수 있어요. 동의하지 않으면 건강 정보는 빼고 남겨 주세요.",
    },
  };
}

/** 설명회 신청 — 수집·이용 / 학교 제공. */
export function applyConsents(short, guest) {
  const items = guest
    ? "신청자 이름, 보호자 휴대폰, 이메일, 구분·학년·인원·관심 학과·궁금한 점 (만 14세 미만이면 보호자 인증 일시)"
    : "이름, 이메일(우동직 계정), 구분·학년·인원·관심 학과·궁금한 점";
  return {
    collect: {
      title: "개인정보 수집·이용에 동의해요",
      rows: [["목적", "설명회 신청 접수, 안내·변경 연락"], ["항목", items], ["보유기간", "설명회 날로부터 30일"]],
      refuse: "동의하지 않을 수 있어요. 다만 동의하지 않으면 신청할 수 없어요.",
    },
    provide: {
      title: `신청 정보를 ${short}에 전달하는 데(제3자 제공) 동의해요`,
      rows: [["받는 곳", short], ["목적", "설명회 운영(명단 확인, 당일 안내)"], ["항목", items],
        ["보유기간", "설명회 날로부터 30일"]],
      refuse: "동의하지 않을 수 있어요. 다만 동의하지 않으면 신청할 수 없어요.",
    },
  };
}
