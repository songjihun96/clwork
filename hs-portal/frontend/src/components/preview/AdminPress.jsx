// 보도자료: 특성화고신문 안내 영상 + 바로가기. 이 학교로 태그된 기사는 「언론에 보도된 우리학교」에 저절로 실린다.
const VIDEO = "https://youtu.be/G4rMQp9Ztps";
const SINMOON = "https://www.sinmoon.net";

export default function AdminPress() {
  return (
    <>
      <div className="panel">
        <div className="pv-head">
          <h3>특성화고신문에 보도자료 올리기</h3>
          <a className="btn btn-signal" href={SINMOON} target="_blank" rel="noopener noreferrer">특성화고신문 바로가기</a>
        </div>
        <p className="pva-muted">
          학교 행사·수상·취업·진학 소식을 특성화고신문(sinmoon.net)에 보도자료로 올려 주세요. 버튼을 누르면 새 창으로 열려요.
          특성화고신문에 실린 기사 중 우리 학교로 태그된 기사는 학교 미리보기 「언론에 보도된 우리학교」에 저절로 실려요
          (최신 기사부터, 한 페이지에 5개씩). 기사가 없으면 그 칸은 보이지 않아요.
        </p>
      </div>

      <div className="panel">
        <div className="pva-guide">
          <a className="thumb" href={VIDEO} target="_blank" rel="noopener noreferrer" aria-label="보도자료 올리는 방법 영상 보기"
            style={{ backgroundImage: "url(https://img.youtube.com/vi/G4rMQp9Ztps/mqdefault.jpg)" }} />
          <div className="pva-stack">
            <span className="badge badge-cat" style={{ justifySelf: "start" }}>안내 영상</span>
            <b style={{ fontSize: 16, lineHeight: 1.5 }}>특성화고신문에 보도자료를 직접 올리는 방법</b>
            <p className="pva-small">영상을 누르면 유튜브에서 바로 재생돼요.</p>
            <div><a className="btn btn-ghost btn-sm" href={VIDEO} target="_blank" rel="noopener noreferrer">영상 보기</a></div>
          </div>
        </div>
      </div>

      <div className="panel">
        <h3>좋은 보도자료 체크리스트</h3>
        <ul className="pv-guide">
          <li>언제·어디서·누가·무엇을 했는지 첫 문단에</li>
          <li>숫자 넣기(참가 학생 수, 합격 인원, 수상 등급)</li>
          <li>학생 소감 한 줄(이름은 학생 동의를 받은 뒤에)</li>
          <li>사진 2~3장, 얼굴이 나온 학생의 동의 받기</li>
          <li>「선배 이야기」 중 &lsquo;신문 인용 동의&rsquo; 표시가 있는 글은 기사 소재로 써도 돼요</li>
        </ul>
      </div>
    </>
  );
}
