# 장면별 키프레임·배경 이미지 프롬프트

- 모든 키프레임은 **9:16(1080×1920 이상, 가능하면 1440×2560)**으로 만든다.
- 인물이 나오는 샷은 `assets/characters/*/approved/` 기준 이미지를 참조로 넣는다(도구별 이름: character reference / image reference / elements / ingredients).
- 블록 `{HERO}` `{HERO_MODERN}` `{CHIEF}` `{TRIBE}` `{STYLE}` `{NEGATIVE}`는 `character-prompts.md`의 문장으로 바꾼다.
- 저장: `assets/backgrounds/BG-xx_v<n>.png`, 키프레임은 `assets/backgrounds/keyframes/<샷>_v<n>.png`.

## 배경 기준(BG) — 같은 장소가 여러 샷에 나오므로 먼저 만든다

| 번호 | 장소 | 프롬프트 |
|---|---|---|
| BG-01 | 원시 계곡 | `Vertical 9:16 cinematic landscape. A vast untouched prehistoric valley in summer, lush green forests, a winding river, layered mountains fading into mist, late-afternoon golden sunlight with god rays. No people, no buildings. {STYLE}. No text.` |
| BG-02 | 절벽 | `Vertical 9:16. A high rocky cliff edge covered in sparse grass overlooking the same misty summer valley, golden side light, wind-swept atmosphere. No people. {STYLE}. No text.` |
| BG-03 | 동굴 | `Vertical 9:16. Interior of a large prehistoric cave, rough stone walls with a few simple ochre handprints, a rough stone throne at the back, three burning torches on the walls, smoke haze, packed dirt floor, deep shadows, warm orange light. No people. {STYLE}. No text, no letters.` |
| BG-04 | 밤 숲 | `Vertical 9:16. A dark ancient forest at night, enormous gnarled trees with tangled exposed roots, thick ground mist, cold blue moonlight filtering through the canopy. No people. {STYLE}. No text.` |
| BG-05 | 실습실 | `Vertical 9:16. A bright, clean Korean vocational high school electronics workshop, rows of workbenches with soldering stations, multimeters and green circuit boards, large windows with daylight, light-grey walls, a few stools. No people, no logos, no posters with writing. {STYLE}. No text.` |
| BG-06 | 여름 들판 | `Vertical 9:16. A vast green Korean summer field of tall waving grass, gentle hills in the distance, bright blue sky with towering white cumulus clouds, strong warm backlight from a low sun, soft lens flare, pastel nostalgic tones. No people. {STYLE}. No text.` |

## 샷 키프레임

| 샷 | 참조 | 프롬프트 |
|---|---|---|
| S01-A | BG-01 | `Vertical 9:16 aerial establishing shot high above the prehistoric summer valley, river reflecting golden sunlight, mist between forested hills, a thin line of campfire smoke rising far away. {STYLE}. No text.` |
| S01-B | — | `Vertical 9:16 extreme close-up of weathered hands striking two flint stones together, bright sparks falling onto a nest of dry grass that is just catching a small flame, dark background, warm glow. {STYLE}. No text.` |
| S01-C | — | `Vertical 9:16 extreme close-up of rough hands knapping a dark flint stone with a hammerstone, a sharp flake breaking off, stone chips flying, warm side light, shallow depth of field. Exactly five fingers on each hand. {STYLE}. No text.` |
| S01-D | H-04, BG-02 | `Vertical 9:16 low-angle wide shot of {HERO} standing at the edge of the high cliff, small against the sky and the vast misty valley, wind moving his hair and tunic, golden side light, solemn expression. {STYLE}. No text.` |
| S02-A | H-04, C-04, BG-03 | `Vertical 9:16 wide shot inside the torch-lit cave: {CHIEF} sits on the stone throne at the back; {HERO} kneels on the dirt floor before him, seen from behind at three-quarter angle; {TRIBE} along the cave walls. Warm torchlight, smoke haze, deep shadows. {STYLE}. No text.` |
| S02-B | C-03, BG-03 | `Vertical 9:16 low-angle medium close-up of {CHIEF} on the stone throne, looking down at the camera with a stern unreadable expression, warm torchlight from upper left, smoke haze. {STYLE}. No text.` |
| S02-C | H-01, BG-03 | `Vertical 9:16 close-up of {HERO} kneeling, looking up with earnest confidence, right fist raised to his chest, warm torchlight on half his face. {STYLE}. No text.` |
| S02-D | C-01, BG-03 | `Vertical 9:16 close-up of {CHIEF} leaning forward slightly, eyes narrowed, torchlight flickering on his wrinkles and beard. {STYLE}. No text.` |
| S02-E | H-01 | `Vertical 9:16 extreme close-up of the eyes and upper face of {HERO}, eyes darting sideways in panic, a single bead of sweat on his temple near the scar, warm torchlight, dark background. {STYLE}. No text.` |
| S02-F | H-04, BG-03 | `Vertical 9:16 wide over-the-shoulder shot from behind the kneeling {HERO}, the chief on the throne ahead and {TRIBE} on both sides all staring silently at him, torchlight, oppressive silence. {STYLE}. No text.` |
| S03-A1 | C-04, BG-03 | `Vertical 9:16 medium shot of {CHIEF} rising slightly from his throne and unrolling a huge blank yellowed hide parchment across the cave floor toward the camera, dust lifting, torchlight. {STYLE}. No text on the parchment.` |
| S03-A2 | — | `Vertical 9:16 top-down shot of the huge unrolled yellowed hide parchment on the dusty cave floor, completely blank, the tip of a bone staff resting on its edge, warm torchlight, dramatic shadows. {STYLE}. No text, no letters, no symbols.` |
| S03-B | C-01, BG-03 | `Vertical 9:16 medium close-up of {CHIEF} seated, pointing his bone staff down at the parchment, calm bureaucratic expression, torchlight. {STYLE}. No text.` |
| S03-C | H-01 | `Vertical 9:16 close-up of {HERO} looking up from the blank parchment with a confused, uncertain expression, mouth slightly open, torchlight. {STYLE}. No text.` |
| S03-D | C-01 | `Vertical 9:16 extreme close-up of the eyes of {CHIEF}, stern and cold, ochre paint stripe visible, torchlight reflection in the pupils. {STYLE}. No text.` |
| S03-E | H-01 | `Vertical 9:16 extreme close-up of the face of {HERO} frozen in silent shock, single dim torchlight, tiny catchlights in his eyes, the rest falling into darkness. {STYLE}. No text.` |
| S04-A | H-04, BG-04 | `Vertical 9:16 side medium shot of {HERO} walking slowly through the dark misty forest at night, shoulders slumped, head down, cold blue moonlight. {STYLE}. No text.` |
| S04-B | H-02, BG-04 | `Vertical 9:16 over-the-shoulder shot from behind {HERO}, who has stopped walking; ahead, a warm golden light glows from between the tangled roots of a giant tree, mist illuminated. {STYLE}. No text.` |
| S04-C | BG-04 | `Vertical 9:16 low-angle macro shot: a plain black smartphone with no logo and a dark blank screen lies among gnarled tree roots on moss, golden god rays pouring onto it, floating glowing dust, cold blue darkness around, like a sacred relic. {STYLE}. No text, no logo, no brand.` |
| S04-D | H-01, BG-04 | `Vertical 9:16 close-up of two rough hands of {HERO} lifting a plain black smartphone with reverence, its screen glowing solid pure green (#00FF00) for later compositing, golden light, moonlit forest blur behind. Exactly five fingers per hand, fingers not covering the screen. {STYLE}. No text, no logo.` |
| S04-E | H-01 | `Vertical 9:16 close-up from slightly below of the awestruck face of {HERO}, lit from below by a soft cool-white screen glow mixed with golden light, moonlit forest blurred behind. {STYLE}. No text.` |
| S05-B 시작 | S04-D 결과 | (S04-D의 마지막 프레임을 그대로 시작 프레임으로 쓴다) |
| S05-B 끝 | M-04, BG-05 | `Vertical 9:16 medium-full shot of {HERO_MODERN} standing in the bright vocational school electronics workshop, holding the plain black smartphone, fading golden sparkles in the air around him, daylight from windows. {STYLE}. No text, no logo.` |
| S05-C | M-02, BG-05 | `Vertical 9:16 medium shot of {HERO_MODERN} sitting at a workbench with a circuit board and soldering iron stand, typing on a plain black smartphone held in both hands, a silver laptop with no logo beside him turned away from camera, focused calm expression, warm daylight. {STYLE}. No text, no logo, screens not visible.` |
| S06-A | M-04, BG-06 | `Vertical 9:16 wide shot of {HERO_MODERN} standing alone in the middle of the vast green summer field, strong backlight, wind blowing his hair and shirt and the tall grass, lens flare, nostalgic Korean youth film mood. {STYLE}. No text.` |
| S06-B | M-03, BG-06 | `Vertical 9:16 medium close-up side profile of {HERO_MODERN} in the summer field looking toward the horizon with a faint gentle smile, hair moving in the wind, the river-stone pendant catching a glint of sunlight at his collar, warm backlight. {STYLE}. No text.` |
| S06-C | BG-06 | `Vertical 9:16 extreme wide shot: the tiny figure of a young man in a white shirt standing in the middle of the endless green field under an enormous blue sky with towering white clouds, lots of empty sky in the upper half for a title. {STYLE}. No text.` |

## 검수 (이미지 승인 전)

- 글자·로고·가짜 UI가 생기지 않았는가(양피지·폰·노트북·실습실 벽)
- 손가락 5개, 펜던트·흉터 위치, 튜닉 방향(오른쪽 어깨)
- 쇼츠 UI 안전 영역: 인물 얼굴이 **위 150px·아래 380px** 안에 들어가지 않게
