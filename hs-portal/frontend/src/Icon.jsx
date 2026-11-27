/** 화면 곳곳에서 글자(☰ ✕ 🔔 ☆ ★ ✓)로 대신 그리던 아이콘을 한 벌의 선 아이콘으로 모은다.
 *
 * 글꼴 아이콘(Material Symbols)은 글꼴을 받기 전 잠깐 "notifications" 같은 이름이 글자로
 * 보이므로, 헤더처럼 첫 화면에 늘 보이는 자리는 SVG 로 그린다. 선 굵기는 1.8 로 맞춘다.
 * 장식용이라 기본은 aria-hidden — 뜻은 버튼의 aria-label 이 전한다.
 */
const PATHS = {
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  bell: (
    <>
      <path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15L6 16z" />
      <path d="M10 20.5a2.2 2.2 0 0 0 4 0" />
    </>
  ),
  star: <path d="M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8L12 3.6z" />,
  check: <path d="M5 12.5l4.2 4.2L19 7" />,
  alert: (
    <>
      <path d="M12 7.5v6" />
      <path d="M12 16.8v.2" />
    </>
  ),
  chevronDown: <path d="M6 9l6 6 6-6" />,
};

export default function Icon({ name, size = 20, filled = false, className = "", title }) {
  const body = PATHS[name];
  if (!body) return null;
  return (
    <svg
      className={`icon icon-${name} ${className}`.trim()}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={filled ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={title ? undefined : "true"}
      role={title ? "img" : undefined}
      focusable="false"
    >
      {title && <title>{title}</title>}
      {body}
    </svg>
  );
}
