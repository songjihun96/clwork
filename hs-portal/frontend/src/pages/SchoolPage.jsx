import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import SchoolPreview from "../components/preview/SchoolPreview";
import { useSeo } from "../seo";

/** 학교 상세 페이지 = 학교 미리보기(2026-11-30). 우동직 검색에서 누르든, 학교 홈페이지의
 *  「학교 미리보기」 링크·배너·QR로 들어오든 같은 주소(/schools/:id)의 같은 화면이다.
 *  검색·즐겨찾기·진로 테스트에서 학교를 누르면 팝업 없이 바로 이 화면으로 온다(?from=udj). */
export default function SchoolPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [school, setSchool] = useState(null);

  useSeo({
    title: school ? `${school.name} 학교 미리보기` : "학교 정보",
    description: school
      ? `${school.name}${school.category ? " · " + school.category : ""}${school.region ? " · " + school.region : ""} — 학과·졸업 후 진로·선배 이야기·학교설명회 신청·문의를 한 화면에서 확인하세요.`
      : undefined,
    path: `/schools/${id}`,
  });

  const goBack = () => {
    // 이전 페이지가 있으면 뒤로, 없으면(새 탭·학교 홈페이지 링크) 검색으로
    if (window.history.length > 1) navigate(-1);
    else navigate("/search");
  };

  return (
    <div className="wrap" style={{ padding: "24px 0 60px" }}>
      <button onClick={goBack} className="btn btn-ghost btn-sm" style={{ marginBottom: 14 }}>← 뒤로</button>
      <SchoolPreview key={id} schoolId={Number(id)} onLoaded={setSchool} />
    </div>
  );
}
