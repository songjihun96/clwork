import { useState } from "react";
import Modal from "./Modal";
import "./PlanCompare.css";

/** 노출 플랜 비교표 (학교 관리 → 노출 플랜).
 *
 * 무료·베이직·프리미엄을 한 표에 나란히 놓고 기능마다 켜짐/꺼짐을 보여 준다.
 * 기능 옆 '설명'을 누르면 그 기능이 사이트에서 **어디에 어떻게** 보이는지를
 * 세 플랜 그림으로 동시에 보여 준다(2026-11-29 강승구 선생님 요청 — 글로만
 * 적혀 있으면 차이를 알기 어렵다).
 *
 * 켜짐/꺼짐은 서버가 준 플랜별 perk_keys(관리자 혜택 설정 반영)로만 그린다.
 * 그림은 실제 화면을 줄여 그린 예시이고, 학교 이름·숫자는 모두 가상이다.
 * 그림 설명은 실제 동작과 맞춰야 한다 — 예: 카드 강조는 학생에게는 진로 적성 검사
 * 결과에서만 보이고, 학교 찾기 목록 카드는 모든 학교가 똑같다(SchoolCard.jsx).
 */

// 기능별 설명과 그림 종류. 키는 서버의 BASE_FEATURES / PERK_CATALOG 와 같다.
const INFO = {
  // ── 모든 플랜 기본 제공 ──
  listing: { where: "학교 찾기", preview: "listing",
    desc: "학생·학부모가 지역·계열로 학교를 찾을 때 우리 학교가 목록에 나옵니다." },
  basic_info: { where: "학교 상세", preview: "info",
    desc: "주소·전화·홈페이지 같은 기본 정보를 학교가 직접 고칠 수 있습니다." },
  intro: { where: "학교 상세", preview: "intro",
    desc: "학교 상세 화면 위쪽에 학교가 쓴 소개 글이 나옵니다." },
  profile_detail: { where: "학교 상세", preview: "dept",
    desc: "학과와 시설을 하나씩 등록해 학교 상세에 보여 줄 수 있습니다." },
  hero_image: { where: "학교 찾기 · 학교 상세", preview: "photo",
    desc: "학교 카드와 상세 화면에 대표 사진이 들어갑니다. 사진이 없으면 계열 아이콘이 나옵니다." },
  inquiry_mail: { where: "학생 메일함", preview: "mail_inquiry",
    desc: "학생이 남긴 문의에 학교가 답하면 그 학생에게 메일로 알려 줍니다." },
  material_mail: { where: "학생 메일함", preview: "mail_material",
    desc: "'안내 자료 받기'에 동의한 학생에게 포털이 대신 자료 메일을 보냅니다. 학교에는 받는 사람 수만 보입니다." },
  quick_inquiry: { where: "학교 찾기", preview: "quick",
    desc: "학교 계정이 있는 학교 카드에 '빠른 문의 가능' 표시가 붙습니다." },
  stats: { where: "학교 관리 · 학교 미리보기 운영 현황", preview: "stats",
    desc: "검색에 보인 횟수, 우리 학교 방문(같은 사람 하루 한 번), 즐겨찾기, 노출 순서, 월별 방문을 볼 수 있습니다." },

  // ── 플랜 혜택 ──
  // 세 노출 혜택은 '몇 번째 묶음에 들어가느냐'만 다르다. 설명 창에 네 단계 순서표(OrderLadder)를
  // 함께 보여 준다(2026-11-29 사용자 요청 — 세 설명이 구분되지 않는다).
  search_upper: { where: "학교 찾기 · 추천순", preview: "order",
    desc: "학교 찾기 목록을 추천순으로 볼 때 3번째 묶음에 들어갑니다. 최상단 고정·상위 고정 학교보다는 아래지만, 혜택이 없는 일반 학교보다는 먼저 나옵니다." },
  search_pin: { where: "학교 찾기 · 추천순", preview: "order",
    desc: "학교 찾기 목록을 추천순으로 볼 때 2번째 묶음에 들어갑니다. 최상단 고정 학교들 바로 다음이고, 상단 노출 학교와 일반 학교보다는 먼저 나옵니다." },
  search_top: { where: "학교 찾기 · 추천순", preview: "order",
    desc: "학교 찾기 목록을 추천순으로 볼 때 맨 첫 묶음에 들어갑니다. 상위 고정·상단 노출 학교를 포함해 다른 모든 학교보다 먼저 나옵니다." },
  card_highlight: { where: "진로 적성 검사 결과", preview: "highlight",
    onCap: "'추천' 표시와 강조 테두리", offCap: "표시 없이 다른 학교와 같은 카드",
    desc: "학생이 진로 적성 검사를 마치면 나오는 추천 학교 카드에 '추천' 표시와 강조 테두리가 붙습니다." },
  // 2026-11-29 설명회·참가 행사를 혜택 하나로 합쳤다(서버 PERK_CATALOG 의 events).
  events: { where: "학교 상세 · 학교 일정", preview: "events",
    desc: "학교 설명회(날짜·장소·신청 링크)와 학교가 참가하는 박람회·체험 행사 일정을 올리면 학교 상세와 학교 일정 화면에 나옵니다." },
  article_priority: { where: "메인 화면 · 학교 소식", preview: "article",
    onCap: "맨 앞자리에 먼저", offCap: "기사는 나오지만 다른 기사들과 같은 순서",
    desc: "메인 화면 학교 소식 맨 앞자리에 이 혜택이 있는 학교의 기사 중 하나가 먼저 나옵니다." },
  admission_stats: { where: "학교 상세 · 취업/진학 정보", preview: "admission",
    desc: "졸업생 취업·진학 숫자를 입력하면 그래프로 정리된 공개 페이지가 생깁니다." },

  // ── 학교 미리보기(2026-12-01 최종판 명세서 1-1장). 플랜에 없는 칸은 중학생 화면에서 아예 숨긴다. ──
  pv_career: { where: "학교 상세 · 학교 정보", preview: "pv_career",
    desc: "학교 상세 두 번째 칸에 졸업 후 진로(취업·진학·군대·기타)가 학교 전체와 학과별로 나옵니다. 취업/진학 정보에서 정한 공개 범위를 따릅니다." },
  pv_session: { where: "학교 상세 · 학교설명회", preview: "pv_session",
    desc: "학교설명회 탭에서 중학생·학부모가 바로 신청하고, 신청자 명단과 하루 전 안내 메일이 저절로 갑니다." },
  pv_content: { where: "학교 상세 · 자료실·영상·테스트", preview: "pv_content",
    desc: "자료실(입학 안내·서식 내려받기), 학교·학과 영상 칸, 우리 학교 학과 중 맞는 학과를 찾는 테스트 탭이 생깁니다." },
  pv_faq: { where: "학교 상세 · 문의하기", preview: "pv_faq",
    desc: "답한 문의 중 선생님이 고른 것을 이름 없이 '자주 묻는 문의'로 보여 주고, 3일 넘게 답이 없는 문의는 담당 선생님께 다시 알려 줍니다." },
  pv_story: { where: "학교 상세 · 선배 이야기", preview: "pv_story",
    desc: "재학생·졸업생이 학교가 준 공용 아이디로 쓴 '중학교 때 → 지금' 이야기가 선생님 확인 뒤 공개됩니다(작성자 이름은 보이지 않습니다)." },
  pv_interest: { where: "학교 관리 · 운영 현황", preview: "pv_interest",
    desc: "우리 학교에 온 중학생 중 즐겨찾기·자료 받기·설명회 신청·문의·학과 찾기 테스트를 한 사람의 비율을 보여 줍니다(방문 30명부터)." },
  pv_report: { where: "학교 관리 · 운영 현황", preview: "pv_report",
    desc: "학과별 관심도와 많이 본 콘텐츠를 보고, 매년 12월 1일 저절로 만들어지는 입학 홍보 성과 리포트를 PDF로 내려받습니다." },
  pv_link: { where: "학교 전용 주소 · QR", preview: "pv_link",
    desc: "우동직 메뉴·다른 학교 없이 우리 학교만 보이는 짧은 주소와 QR(PNG·SVG)을 드립니다. 안내문·포스터·학교 홈페이지 링크에 쓰세요." },
};

const ORDER_KEYS = ["search_top", "search_pin", "search_upper"];

// 검색 노출 순서 등급(서버 plan_order_sql 과 같은 규칙): 최상단 3 > 상위 고정 2 > 상단 1 > 기본 0
function orderRank(keys) {
  if (keys.has("search_top")) return 3;
  if (keys.has("search_pin")) return 2;
  if (keys.has("search_upper")) return 1;
  return 0;
}

const ORDER_CAPTION = {
  3: "1번째 묶음(최상단 고정) — 모든 학교보다 먼저",
  2: "2번째 묶음(상위 고정) — 최상단 고정 다음",
  1: "3번째 묶음(상단 노출) — 일반 학교보다 먼저",
  0: "4번째 묶음(일반) — 혜택 있는 학교들 다음",
};

// 추천순 목록의 네 묶음. 위에서부터 차례로 나오고, 같은 묶음 안은 학교 이름 가나다순.
const ORDER_TIERS = [
  { rank: 3, key: "search_top", name: "최상단 고정", label: "학교검색 탭 최상단 고정",
    text: "목록 맨 처음. 다른 모든 학교보다 먼저 나옵니다." },
  { rank: 2, key: "search_pin", name: "상위 고정", label: "학교검색 탭 상위 고정",
    text: "최상단 고정 학교들 바로 다음에 나옵니다." },
  { rank: 1, key: "search_upper", name: "상단 노출", label: "일반 학교보다 상단 노출",
    text: "두 고정 묶음 다음, 일반 학교보다는 먼저 나옵니다." },
  { rank: 0, key: null, name: "일반", label: "혜택 없음",
    text: "위 세 묶음이 모두 나온 뒤에 나옵니다." },
];

/** 노출 혜택 설명 창 위쪽의 네 단계 순서표. 지금 보고 있는 혜택의 단계를 강조한다. */
function OrderLadder({ current }) {
  return (
    <div className="pc-ladder">
      <div className="pc-ladder-title">학교 찾기 추천순 목록은 이 순서로 나옵니다</div>
      <ol>
        {ORDER_TIERS.map((t, i) => (
          <li key={t.rank} className={t.key === current ? "is-current" : ""}>
            <span className="pc-ladder-no">{i + 1}</span>
            <div>
              <b>{t.label}</b>
              {t.key === current && <span className="pc-ladder-tag">지금 보는 혜택</span>}
              <p>{t.text}</p>
            </div>
          </li>
        ))}
      </ol>
      <ul className="pc-ladder-notes">
        <li>같은 묶음 안에서는 학교 이름 가나다순입니다. 같은 혜택을 받는 학교가 여럿이면 그 학교들끼리 이름순으로 섞입니다.</li>
        <li>학생이 고른 지역·계열 같은 검색 조건에 맞는 학교들 안에서만 순서가 바뀝니다. 조건에 맞지 않으면 나오지 않습니다.</li>
        <li>추천순(기본 정렬)에만 적용됩니다. 학생이 이름순·조회순으로 바꾸면 적용되지 않습니다.</li>
        <li>여러 개를 함께 받으면 가장 높은 단계 하나만 적용됩니다. 플랜이 기간 정지 중이면 일반 묶음으로 나옵니다.</li>
      </ul>
    </div>
  );
}

// 기능에 설명 그림이 있는지(관리자 화면 혜택 토글 옆 '설명' 버튼에도 쓴다).
export const hasFeatureInfo = (key) => !!INFO[key];

function planHelpers(plans) {
  const keysOf = Object.fromEntries(plans.map((p) => [p.plan, new Set(p.perk_keys || [])]));
  const has = (plan, key) => keysOf[plan]?.has(key) || (plans.find((p) => p.plan === plan)?.perks || []).includes(key);
  return { keysOf, has };
}

/** 기능 하나의 설명 창(세 플랜 그림 나란히). 관리자 화면에서 혼자 쓸 때를 위해 따로 낸다.
 *  feature = { key, label, base }  base 가 참이면 모든 플랜 기본 기능. */
export function FeatureExplainModal({ feature, plans, onClose }) {
  const { keysOf, has } = planHelpers(plans || []);
  return (
    <Modal title={feature.label} onClose={onClose} maxWidth={860}>
      <ExplainBody f={feature} plans={plans || []} keysOf={keysOf} has={has} />
    </Modal>
  );
}

/** selectable=false 면 '이 플랜 고르기'와 고른 칸 색을 빼고 보기만 한다(관리자 미리보기).
 *  title·lead 로 머리글을 바꿀 수 있다. */
export default function PlanCompare({ plans, catalog, currentPlan, selected, onSelect,
  selectable = true, title = "플랜 한눈에 비교", lead = null }) {
  const [open, setOpen] = useState(null); // 설명 창을 연 기능 { key, label, base }

  if (!plans || plans.length === 0) return null;

  const { keysOf, has } = planHelpers(plans);
  // 예전 서버(카탈로그 없음)여도 표는 그린다 — 혜택 글자만으로.
  const base = catalog?.base?.length ? catalog.base
    : (plans[0].base_features || []).map((label) => ({ key: label, label }));
  const perks = catalog?.perks?.length ? catalog.perks
    : [...new Set(plans.flatMap((p) => p.perks || []))].map((label) => ({ key: label, label }));

  const colClass = (p) => `pc-col${selectable && selected === p.plan ? " is-picked" : ""}`;

  return (
    <div className="panel pc-panel">
      <h3>{title}</h3>
      <p className="pc-lead">
        {lead || <>기능 이름 옆 <b>설명</b>을 누르면 그 기능이 사이트에 어떻게 보이는지 세 플랜을 나란히 그림으로 볼 수 있습니다.</>}
      </p>
      <div className="pc-scroll">
        <table className="pc-table">
          <thead>
            <tr>
              <th className="pc-feat-h">기능</th>
              {plans.map((p) => (
                <th key={p.plan} className={colClass(p)}>
                  <div className="pc-plan-name">
                    {p.label}
                    {currentPlan === p.plan && <span className="badge badge-dorm">이용 중</span>}
                  </div>
                  <div className="pc-price">
                    {p.price_per_month === 0 ? "무료" : `${p.price_per_month.toLocaleString()}원`}
                    {p.price_per_month > 0 && <small> / 월</small>}
                  </div>
                  {selectable && p.plan !== "free" && (
                    <button type="button"
                      className={`btn btn-sm ${selected === p.plan ? "btn-signal" : "btn-ghost"}`}
                      onClick={() => onSelect(p.plan)}>
                      {selected === p.plan ? "선택됨" : "이 플랜 고르기"}
                    </button>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr className="pc-group"><td colSpan={plans.length + 1}>모든 플랜 기본 제공</td></tr>
            {base.map((f) => (
              <FeatureRow key={f.key} f={f} plans={plans} colClass={colClass}
                isOn={() => true} onExplain={() => setOpen({ ...f, base: true })} />
            ))}
            <tr className="pc-group"><td colSpan={plans.length + 1}>플랜 혜택</td></tr>
            {perks.map((f) => (
              <FeatureRow key={f.key} f={f} plans={plans} colClass={colClass}
                isOn={(p) => has(p.plan, f.key)} onExplain={() => setOpen({ ...f, base: false })} />
            ))}
          </tbody>
        </table>
      </div>

      {open && (
        <Modal title={open.label} onClose={() => setOpen(null)} maxWidth={860}>
          <ExplainBody f={open} plans={plans} keysOf={keysOf} has={has} />
        </Modal>
      )}
    </div>
  );
}

function FeatureRow({ f, plans, colClass, isOn, onExplain }) {
  return (
    <tr>
      <th scope="row" className="pc-feat">
        <span>{f.label}</span>
        {INFO[f.key] && (
          <button type="button" className="pc-explain" onClick={onExplain}
            aria-label={`${f.label} 설명 보기`}>
            <span className="msi" aria-hidden="true">image</span>설명
          </button>
        )}
      </th>
      {plans.map((p) => (
        <td key={p.plan} className={colClass(p)}>
          {isOn(p)
            ? <span className="pc-yes" aria-label="제공"><span className="msi" aria-hidden="true">check_circle</span></span>
            : <span className="pc-no" aria-label="제공 안 함">—</span>}
        </td>
      ))}
    </tr>
  );
}

function ExplainBody({ f, plans, keysOf, has }) {
  const info = INFO[f.key];
  const isOrder = ORDER_KEYS.includes(f.key);
  return (
    <div className="pc-explain-body">
      <p className="pc-where"><span className="msi" aria-hidden="true">place</span>{info.where}</p>
      <p className="pc-desc">{info.desc}</p>
      {isOrder && <OrderLadder current={f.key} />}
      {f.base ? (
        <>
          <p className="pc-same">무료 · 베이직 · 프리미엄 모두 똑같이 제공합니다.</p>
          <div className="pc-shots pc-shots-one">
            <Shot where={info.where}><Preview kind={info.preview} on /></Shot>
          </div>
        </>
      ) : (
        <div className="pc-shots">
          {plans.map((p) => {
            const on = has(p.plan, f.key);
            const rank = orderRank(keysOf[p.plan] || new Set());
            return (
              <figure key={p.plan} className={`pc-shot-col${on ? "" : " is-off"}`}>
                <figcaption>
                  <b>{p.label}</b>
                  <span className={on ? "pc-chip-on" : "pc-chip-off"}>{on ? "제공" : "없음"}</span>
                </figcaption>
                <Shot where={info.where}>
                  <Preview kind={info.preview} on={on} rank={rank} />
                </Shot>
                <p className="pc-shot-cap">
                  {isOrder ? (
                    <>
                      {ORDER_CAPTION[rank]}
                      {on && rank > ORDER_TIERS.find((t) => t.key === f.key).rank && (
                        <small className="pc-shot-why">
                          이 혜택도 있지만, 더 높은 '{ORDER_TIERS.find((t) => t.rank === rank).name}'이 함께 있어 그쪽이 적용됩니다.
                        </small>
                      )}
                    </>
                  )
                    : on ? (info.onCap || "이렇게 보입니다")
                    : (info.offCap || "이 플랜에서는 보이지 않습니다")}
                </p>
              </figure>
            );
          })}
        </div>
      )}
      <p className="pc-note">그림은 실제 화면을 줄인 예시입니다. 학교 이름과 숫자는 가상입니다.</p>
    </div>
  );
}

/** 작은 브라우저 창 모양 틀 */
function Shot({ where, children }) {
  return (
    <div className="pc-screen" aria-hidden="true">
      <div className="pc-screen-bar"><i /><i /><i /><em>{where}</em></div>
      <div className="pc-screen-body">{children}</div>
    </div>
  );
}

function Lines({ n = 2, w = [90, 70, 80] }) {
  return Array.from({ length: n }, (_, i) => (
    <div key={i} className="pc-line" style={{ width: `${w[i % w.length]}%` }} />
  ));
}

function MiniCard({ name = "다른 학교", ours = false, badge = null, highlight = false, photo = false, dim = false }) {
  return (
    <div className={`pc-card${ours ? " is-ours" : ""}${highlight ? " is-hl" : ""}${dim ? " is-dim" : ""}`}>
      <div className={`pc-card-photo${photo ? " has-photo" : ""}`}>
        <span className="msi">{photo ? "photo" : "school"}</span>
      </div>
      <div className="pc-card-main">
        <div className="pc-card-name">{name}{badge}</div>
        <div className="pc-line" style={{ width: "60%" }} />
      </div>
    </div>
  );
}

function Off({ text = "이 칸이 보이지 않습니다" }) {
  return (
    <div className="pc-off">
      <span className="msi">visibility_off</span>
      <span>{text}</span>
    </div>
  );
}

function Preview({ kind, on, rank = 0 }) {
  switch (kind) {
    case "listing":
      return (
        <div className="pc-stack">
          <div className="pc-search"><span className="msi">search</span>서울 · 특성화고</div>
          <MiniCard />
          <MiniCard name="우리 학교" ours />
          <MiniCard />
        </div>
      );
    case "info":
      return (
        <div className="pc-stack">
          <div className="pc-title">우리 학교</div>
          {[["location_on", "서울 ○○구 ○○로 12"], ["call", "02-000-0000"], ["language", "홈페이지"]].map(([i, t]) => (
            <div key={i} className="pc-kv"><span className="msi">{i}</span>{t}</div>
          ))}
        </div>
      );
    case "intro":
      return (
        <div className="pc-stack">
          <div className="pc-title">우리 학교</div>
          <div className="pc-sub">학교 소개</div>
          <div className="pc-box"><Lines n={3} /></div>
        </div>
      );
    case "dept":
      return (
        <div className="pc-stack">
          <div className="pc-sub">학과</div>
          <div className="pc-chips"><span>전기과</span><span>소프트웨어과</span><span>디자인과</span></div>
          <div className="pc-sub">시설</div>
          <div className="pc-kv"><span className="msi">apartment</span>실습동 · 기숙사</div>
        </div>
      );
    case "photo":
      return (
        <div className="pc-stack">
          <MiniCard name="우리 학교" ours photo />
          <MiniCard />
        </div>
      );
    case "mail_inquiry":
      return (
        <div className="pc-mail">
          <div className="pc-mail-head"><span className="msi">mail</span>우리 학교 · 문의 답변이 도착했어요</div>
          <div className="pc-box"><div className="pc-q">Q. 기숙사 신청은 언제 하나요?</div><Lines n={2} /></div>
        </div>
      );
    case "mail_material":
      return (
        <div className="pc-mail">
          <div className="pc-mail-head"><span className="msi">mail</span>우리 학교 · 입학 안내 자료</div>
          <div className="pc-box"><Lines n={2} /><div className="pc-attach"><span className="msi">attach_file</span>입학안내.pdf</div></div>
        </div>
      );
    case "quick":
      return (
        <div className="pc-stack">
          <MiniCard name="우리 학교" ours badge={<span className="pc-badge-quick"><span className="msi">bolt</span>빠른 문의 가능</span>} />
          <MiniCard />
        </div>
      );
    case "stats": {
      const bars = [3, 5, 4, 6, 5, 7, 6, 8, 7, 9, 6, 8, 10, 9];
      return (
        <div className="pc-stack">
          <div className="pc-kpis"><div><small>우리 학교 방문</small><b>1,240</b></div><div><small>즐겨찾기</small><b>86</b></div></div>
          <div className="pc-bars">{bars.slice(0, 12).map((h, i) => <i key={i} style={{ height: `${h * 9}%` }} />)}</div>
          <div className="pc-sub" style={{ textAlign: "center" }}>월별 방문</div>
        </div>
      );
    }
    case "order": {
      // 네 묶음에 다른 학교를 하나씩 두고, 우리 학교를 우리 단계 묶음 맨 끝에 넣는다.
      // 묶음 이름을 붙여 몇 번째 묶음인지 보이게 한다.
      let no = 0;
      return (
        <div className="pc-stack">
          <div className="pc-search"><span className="msi">sort</span>추천순</div>
          {ORDER_TIERS.map((t) => (
            <div key={t.rank} className="pc-rank-group">
              <div className="pc-rank-label">{t.name}</div>
              {(t.rank === rank ? [false, true] : [false]).map((ours) => {
                no += 1;
                return (
                  <div key={String(ours)} className={`pc-rank${ours ? " is-ours" : ""}`}>
                    <span className="pc-rank-no">{no}</span>
                    <span>{ours ? "우리 학교" : "다른 학교"}</span>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      );
    }
    case "highlight":
      return (
        <div className="pc-stack">
          <div className="pc-sub">진로 적성 검사 결과 · 추천 학교</div>
          <MiniCard name="우리 학교" ours={false} highlight={on}
            badge={on ? <span className="pc-badge-top">추천</span> : null} />
          <MiniCard />
        </div>
      );
    case "events":
      return (
        <div className="pc-stack">
          <div className="pc-title">우리 학교</div>
          {on ? (
            <>
              <div className="pc-sub">학교 설명회</div>
              <div className="pc-event pc-event-col">
                <div><span className="pc-date">12.20</span>입학 설명회 · 본관 강당</div>
                <span className="pc-btn">신청하기</span>
              </div>
              <div className="pc-sub">참가 행사</div>
              <div className="pc-event"><span className="pc-date">12.05</span>직업계고 진로 박람회</div>
            </>
          ) : <Off text="설명회·행사 일정을 올릴 수 없습니다" />}
        </div>
      );
    case "article":
      return (
        <div className="pc-stack">
          <div className="pc-sub">학교 소식</div>
          {(on ? ["ours", "o", "o"] : ["o", "o", "ours"]).map((k, i) => (
            <div key={i} className={`pc-news${k === "ours" ? " is-ours" : ""}`}>
              <span className="pc-news-thumb" />
              <span>{k === "ours" ? "우리 학교 기사" : "다른 학교 기사"}</span>
            </div>
          ))}
        </div>
      );
    case "admission":
      return on ? (
        <div className="pc-stack">
          <div className="pc-title">취업/진학 정보</div>
          {[["4년제", 42], ["전문대", 31], ["취업", 27]].map(([t, v]) => (
            <div key={t} className="pc-hbar"><span>{t}</span><i style={{ width: `${v * 2}%` }} /><b>{v}%</b></div>
          ))}
          <div className="pc-sub">주요 진학 대학 · 연도별 추세</div>
        </div>
      ) : (
        <div className="pc-stack">
          <div className="pc-title">우리 학교</div>
          <Off text="취업/진학 정보 페이지가 없습니다" />
        </div>
      );
    case "pv_career":
    case "pv_session":
    case "pv_content":
    case "pv_faq":
    case "pv_story":
    case "pv_interest":
    case "pv_report":
    case "pv_link": {
      const tabs = { pv_career: "학교 정보", pv_session: "학교설명회", pv_content: "자료실", pv_faq: "문의하기",
        pv_story: "선배 이야기", pv_interest: "관심 현황", pv_report: "성과 리포트", pv_link: "전용 주소" };
      const off = { pv_career: "졸업 후 진로 칸이 보이지 않습니다", pv_session: "설명회 탭과 신청 버튼이 없습니다",
        pv_content: "자료실·영상·테스트 탭이 없습니다", pv_faq: "자주 묻는 문의가 없습니다",
        pv_story: "선배 이야기 탭이 없습니다", pv_interest: "🔒 관심 행동", pv_report: "🔒 연말 리포트",
        pv_link: "일반 주소만 쓸 수 있습니다" };
      if (on && kind === "pv_interest") return (<div className="pc-stack"><div className="pc-title">우리 학교 · 관심 현황</div><div className="pc-box">방문 120명 중 <b>27명(23%)</b>이 행동했어요</div></div>);
      if (on && kind === "pv_report") return (<div className="pc-stack"><div className="pc-title">2027 성과 리포트</div><div className="pc-box"><div className="pc-attach"><span className="msi">picture_as_pdf</span>입학 홍보 성과 리포트.pdf</div><Lines n={2} /></div></div>);
      if (on && kind === "pv_link") return (<div className="pc-stack"><div className="pc-title">우리 학교 입학 안내</div><div className="pc-box"><div className="pc-attach"><span className="msi">qr_code_2</span>…/s/saebit · QR</div></div></div>);
      return (
        <div className="pc-stack">
          <div className="pc-title">우리 학교 · {tabs[kind]}</div>
          {!on ? <Off text={off[kind]} /> : kind === "pv_career" ? (
            [["취업", 57], ["진학", 29], ["군대", 10]].map(([t, v]) => (
              <div key={t} className="pc-hbar"><span>{t}</span><i style={{ width: `${v * 1.5}%` }} /><b>{v}%</b></div>
            ))
          ) : kind === "pv_session" ? (
            <div className="pc-event pc-event-col">
              <div><span className="pc-date">10.18</span>가을 입학설명회 · D-12</div>
              <span className="pc-btn">신청하기</span>
            </div>
          ) : kind === "pv_content" ? (
            <div className="pc-box">
              <div className="pc-attach"><span className="msi">description</span>입학 안내.pdf</div>
              <div className="pc-attach"><span className="msi">smart_display</span>학교 소개 영상</div>
              <div className="pc-attach"><span className="msi">quiz</span>학과 찾기 테스트</div>
            </div>
          ) : kind === "pv_faq" ? (
            <div className="pc-box"><div className="pc-q">Q. 기숙사는 몇 명까지 들어가요?</div><Lines n={2} /></div>
          ) : (
            <div className="pc-box"><div className="pc-q">기계과 2학년 선배</div><Lines n={3} /></div>
          )}
        </div>
      );
    }
    default:
      return null;
  }
}
