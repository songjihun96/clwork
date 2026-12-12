import { categoryIcon } from "./categoryIcon";

/** 학교 사진이 없을 때 학교 상세 상단에 까는 계열별 기본 그림(대표 점검 3-7, 2026-12-02).
 *  학과 이름으로 나눈 계열(dept_fields.py 의 14개 키) 가운데 가장 많은 계열의 색·아이콘을 쓴다.
 *  사진 파일을 따로 두지 않고 색과 아이콘으로 그려서 가볍고, 학교가 사진을 올리면 그 사진이 이긴다. */
const ART = {
  it:           { icons: ["computer", "code", "memory"], from: "#1d3557", to: "#2f6690" },
  electronic:   { icons: ["bolt", "electrical_services", "memory"], from: "#2b2d42", to: "#5a4fcf" },
  machine:      { icons: ["precision_manufacturing", "settings", "directions_car"], from: "#2f3e46", to: "#52796f" },
  construction: { icons: ["architecture", "foundation", "construction"], from: "#3d2c1e", to: "#8a5a32" },
  chemical:     { icons: ["science", "biotech", "experiment"], from: "#123c3a", to: "#1f7a74" },
  design:       { icons: ["palette", "brush", "draw"], from: "#4a1942", to: "#a23b72" },
  fashion:      { icons: ["checkroom", "content_cut", "face_retouching_natural"], from: "#4a1d3f", to: "#b5457a" },
  food:         { icons: ["restaurant", "bakery_dining", "skillet"], from: "#5a2a12", to: "#c4621d" },
  business:     { icons: ["storefront", "monitoring", "account_balance"], from: "#1f2d3d", to: "#3b6b8f" },
  tourism:      { icons: ["flight", "hotel", "luggage"], from: "#0f3b57", to: "#1c7fa6" },
  media:        { icons: ["movie", "videocam", "photo_camera"], from: "#24163f", to: "#6b3fa0" },
  agri:         { icons: ["agriculture", "eco", "sailing"], from: "#1e3d1a", to: "#4f7f2e" },
  health:       { icons: ["health_and_safety", "medical_services", "volunteer_activism"], from: "#173f3f", to: "#2e8b78" },
  edu:          { icons: ["translate", "menu_book", "school"], from: "#2a2f5a", to: "#4d5bb0" },
};

export function heroArt(depts, category) {
  const count = {};
  for (const d of depts || []) for (const f of d.fields || []) count[f] = (count[f] || 0) + 1;
  const top = Object.keys(count).filter((k) => ART[k]).sort((a, b) => count[b] - count[a])[0];
  if (top) return ART[top];
  const icon = categoryIcon(category);
  return { icons: [icon, "school", "menu_book"], from: "#2a2522", to: "#7a3b16" };
}
