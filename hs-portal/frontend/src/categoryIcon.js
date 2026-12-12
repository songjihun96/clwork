/** 학교 계열마다 쓰는 아이콘(Material Symbols 이름).
 *
 * 예전에는 홈·검색·진로 테스트가 저마다 이모지(🏫 ⚙️ 🔬 …)를 따로 들고 있었다. 이모지는
 * 기기마다 모양·색이 달라 화면 색과 따로 놀고, 사진 자리에 크게 띄우면 장난감처럼 보였다.
 * 한 벌의 선 아이콘으로 모아 세 곳이 같은 표를 쓴다.
 */
const ICONS = {
  특성화고: "school",
  마이스터고: "precision_manufacturing",
  과학고: "science",
  외국어고: "translate",
  국제고: "public",
  예술고: "palette",
  체육고: "sports_soccer",
  자율고: "menu_book",
  일반고: "local_library",
  중학교: "backpack",
};

export function categoryIcon(category) {
  return ICONS[category] || "school";
}
