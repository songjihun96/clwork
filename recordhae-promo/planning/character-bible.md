# 캐릭터 바이블

모든 인물은 AI로 새로 만드는 **가상 인물**이다. 실존 배우·유명인 이름이나 "~를 닮은"을 프롬프트에 넣지 않는다.
일관성 유지 방법: ① 인물마다 기준 이미지(정면·45°·옆·전신) 4장을 먼저 만들어 승인 → ② 모든 장면은 그 이미지를 **참조 이미지(image reference / character reference / elements)**로 넣는 이미지→영상 방식으로 만든다 → ③ 아래 "고정 문구(anchor)"를 프롬프트마다 그대로 붙인다.

---

## HERO — 주인공 '우가' (원시인 A → 현대 주인공)

### 성격
과묵하고 진지하다. 자기가 웃긴 상황에 있다는 걸 모른다. 표정은 작게, 눈으로 연기한다. 손짓·몸짓은 최소.

### 원시인 모습
| 항목 | 고정값 |
|---|---|
| 나이·인상 | 20대 초반 한국인 남성, 동아시아인 얼굴, 마른 근육형, 햇볕에 그을린 피부 |
| 얼굴 | 짙고 굵은 일자 눈썹, 쌍꺼풀 없는 눈, **왼쪽 눈썹 위 작은 흉터(1.5cm, 비스듬)** ← 변신 뒤에도 남는 동일 인물 표시 |
| 머리 | 덥수룩한 검은 머리, 어깨 위 길이, 엉키고 결이 거침 |
| 수염 | 짧고 듬성듬성한 턱수염·콧수염(입이 가려지지 않을 정도) |
| 옷 | 갈색 사슴 가죽 튜닉, **오른쪽 어깨만 덮는 한쪽 어깨 형태**, 허리에 꼰 가죽끈 |
| 소품 | **목에 가죽끈 + 작은 회색 조약돌 펜던트(가운데 구멍)** ← 마지막 여름 장면에서 셔츠 안으로 보이는 복선 |
| 맨발 | 흙 묻은 맨발 |

**고정 문구(EN)**
`HERO: a Korean man in his early 20s, East Asian features, lean and sun-tanned, thick straight black eyebrows, monolid eyes, a small diagonal scar above his left eyebrow, shaggy shoulder-length tangled black hair, sparse short stubble beard, wearing a one-shouldered brown deerskin tunic covering his right shoulder, braided leather belt, a small grey river-stone pendant with a hole on a leather cord around his neck, barefoot`

### 현대 모습 (S05 변신 이후)
| 항목 | 고정값 |
|---|---|
| 얼굴 | **원시인과 같은 얼굴 그대로**(눈썹·눈·흉터 동일), 수염 없음 |
| 머리 | 자연스러운 짧은 검은 머리, 앞머리가 이마를 살짝 덮음(흉터는 보이게) |
| 옷 | 한국 고등학교 **여름 교복**: 흰 반팔 셔츠(왼쪽 가슴 주머니, 학교 마크 없음), 남색 바지. 넥타이 없음 |
| 소품 | 셔츠 옷깃 사이로 **같은 조약돌 펜던트**, 스마트폰(무늬 없는 검은색 일반 폰, 로고 없음), 실습실 장면에선 노트북(로고 없음) |

**고정 문구(EN)**
`HERO (modern): the same young Korean man with identical face, thick straight eyebrows and the small diagonal scar above his left eyebrow, clean-shaven, natural short black hair with a soft fringe, wearing a Korean high school summer uniform — plain white short-sleeve shirt with a chest pocket and no logo, navy trousers — the same grey river-stone pendant visible at his collar`

> 나이 표현: 대상이 고등학생이라 "학생"으로 보이되, 생성은 성인(20대 초반) 얼굴로 한다.

---

## CHIEF — 부족장

### 성격
권위적이지만 화내지 않는다. 처음부터 끝까지 무표정에 가깝다. 행정 담당자처럼 담담하게 "자기소개서를 제출하게"를 말하는 것이 웃음 포인트.

| 항목 | 고정값 |
|---|---|
| 나이·인상 | 60대 한국인 남성, 깊은 주름, 매서운 눈 |
| 머리 | 희끗한 긴 머리를 뒤로 묶음 |
| 수염 | **입을 거의 덮는 길고 무성한 잿빛 수염** ← 입 모양 불일치를 가리는 연출용 설정 |
| 얼굴 칠 | 양 볼을 가로지르는 황토색 줄 한 줄 |
| 옷 | 어깨를 덮는 짙은 갈색 곰 털 망토, 안에 가죽 옷 |
| 소품 | 뼈와 나무로 만든 지팡이, 돌 왕좌, **양피지 두루마리(S03)** |

**고정 문구(EN)**
`CHIEF: a stern Korean man in his 60s, deep wrinkles, piercing eyes, long grey-streaked hair tied back, a very long thick grey beard that covers most of his mouth, a single horizontal ochre paint stripe across both cheeks, a heavy dark-brown bear-fur mantle over leather garments, holding a staff of bone and wood, seated on a rough stone throne`

---

## TRIBE — 부족 사람들 (배경 6~8명)

초점 밖에 두는 군중. 남녀노소 섞임, 가죽 옷, 횃불 빛. 얼굴이 크게 나오지 않게 한다(일관성 관리 대상에서 제외).
`TRIBE: six to eight prehistoric tribe members of mixed ages and genders in hide clothing, standing in the background out of focus, watching silently`

---

## 소품 바이블

| 소품 | 고정값 | 금지 |
|---|---|---|
| 스마트폰 | 무늬·로고 없는 검은 직사각형 폰, 얇은 테두리, 카메라 섬 없음이 이상적. **화면은 꺼져 있거나 단색 초록(#00FF00)**으로 생성 → 실제 화면은 편집에서 합성 | Apple·Samsung 등 실제 제품 디자인·로고, AI가 그린 가짜 UI |
| 양피지 | 커다란 누런 가죽 두루마리, **완전히 빈 면** | 글자·문양 |
| 노트북 | 은색, 로고 없음, 화면은 뒤로 돌려 보이지 않게 | 로고, 가짜 UI |
| 조약돌 펜던트 | 회색 강돌, 가운데 구멍, 지름 2cm | — |

## 일관성 검수 체크(장면마다)

- [ ] 흉터 위치(왼쪽 눈썹 위) · 눈썹 모양 · 펜던트가 그대로인가
- [ ] 튜닉이 오른쪽 어깨를 덮는가(좌우 뒤바뀜 주의 — 좌우 반전 컷 금지)
- [ ] 족장 수염 길이·얼굴 칠 줄 수
- [ ] 손가락 수 5개, 폰을 쥐는 손 모양 자연스러운가
- [ ] 폰에 로고·가짜 글자가 생기지 않았는가
