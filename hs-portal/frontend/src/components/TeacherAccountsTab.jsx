// 학교 관리 > 선생님 계정(총괄=학교 계정만). 2026-12-01 사용자 요청: 선생님 권한 주는 곳을 찾기 쉽게 따로 메뉴로.
// 예전엔 '학교 미리보기 > 선생님 계정'과 '취업/진학 정보 > 선생님 계정'(프리미엄) 안에 숨어 있었다.
// 화면 내용은 학교 미리보기의 AdminAccounts 를 그대로 쓴다(초대 메일·이미 가입한 계정에 권한·담당·사용 중지).
import { useCallback, useEffect, useState } from "react";
import { pv } from "../previewApi";
import AdminAccounts from "./preview/AdminAccounts";
import { Loading } from "./preview/AdminCommon";
import "../preview.css";
import "../preview-admin.css";

export default function TeacherAccountsTab() {
  const [summary, setSummary] = useState(null);
  const [err, setErr] = useState("");
  const refresh = useCallback(() => pv.summary().then((s) => { setSummary(s); setErr(""); })
    .catch((e) => setErr(e.message)), []);
  useEffect(() => { refresh(); }, [refresh]);

  if (err && !summary) return <div className="pva" style={{ marginTop: 16 }}><div className="notice notice-error">{err}</div></div>;
  if (!summary) return <div className="pva" style={{ marginTop: 16 }}><Loading /></div>;
  return (
    <div className="pva" style={{ marginTop: 16 }}>
      <div className="pva-top">
        <div className="grow">
          <span className="label">선생님 계정</span>
          <p className="pva-muted" style={{ margin: "4px 0 0" }}>
            우리 학교 선생님에게 권한을 주고 담당(입학 담당·학과 담당)을 정해요. 여기서 준 권한은 기록해 선생님 권한과 같아요.
          </p>
        </div>
      </div>
      <div className="pva-body"><AdminAccounts summary={summary} refresh={refresh} /></div>
    </div>
  );
}
