# 캐릭터 프롬프트 (기준 이미지용)

도구 공통으로 쓸 수 있게 영어로 쓴다. 생성된 기준 이미지는 `assets/characters/<인물>/<번호>_<각도>_v<n>.png`로 저장하고, **승인한 한 벌만** `approved/`에 둔다. 이후 모든 샷은 승인본을 참조 이미지로 넣는다.

## 공통 블록

### {STYLE}
```
photorealistic live-action film still, shot on a large-format cinema camera with a 35mm-equivalent lens, shallow depth of field, natural skin texture with pores and fine imperfections, subtle film grain, high-end cinematic color grading, realistic lighting and shadows, 9:16 vertical composition
```

### {NEGATIVE} (네거티브 입력란이 있는 도구용)
```
text, letters, subtitles, captions, watermark, logo, brand name, signature, user interface, cartoon, anime, 3D render look, plastic skin, airbrushed, extra fingers, missing fingers, fused fingers, deformed hands, distorted face, asymmetrical eyes, cross-eyed, mirrored scar, duplicated person, modern objects in prehistoric scenes (except the smartphone), lens distortion artifacts, oversaturated
```
네거티브 칸이 없는 도구(Veo 등)는 프롬프트 끝에 `Avoid: text, logos, watermarks, cartoon look, distorted hands or faces.`만 붙인다.

## HERO — 원시인

### 고정 문구 {HERO}
```
a Korean man in his early 20s, East Asian features, lean and sun-tanned, thick straight black eyebrows, monolid eyes, a small diagonal scar above his left eyebrow, shaggy shoulder-length tangled black hair, sparse short stubble beard, wearing a one-shouldered brown deerskin tunic covering his right shoulder, braided leather belt, a small grey river-stone pendant with a hole on a leather cord around his neck, barefoot
```

### 기준 이미지 4장
| 번호 | 프롬프트 |
|---|---|
| H-01 정면 | `Character reference portrait, front view, head and shoulders, of {HERO}. Neutral serious expression, looking straight into the camera. Plain mid-grey studio backdrop, soft even key light with gentle fill. {STYLE}. No text.` |
| H-02 45° | `Character reference portrait, three-quarter view facing left, head and shoulders, of {HERO}. Calm, slightly wary expression. Plain mid-grey studio backdrop, soft key light. {STYLE}. No text.` |
| H-03 옆 | `Character reference portrait, right-side profile, head and shoulders, of {HERO}. Plain mid-grey backdrop, soft rim light outlining the profile. {STYLE}. No text.` |
| H-04 전신 | `Full-body character reference, standing upright, front view, of {HERO}, arms relaxed at his sides, bare feet on the ground, the one-shouldered tunic covering his right shoulder clearly visible. Plain mid-grey studio backdrop, even light. {STYLE}. No text.` |

## HERO — 현대

### 고정 문구 {HERO_MODERN}
```
the same young Korean man with an identical face, thick straight black eyebrows, monolid eyes and the small diagonal scar above his left eyebrow, clean-shaven, natural short black hair with a soft fringe, wearing a Korean high school summer uniform — a plain white short-sleeve shirt with a chest pocket and no logo, navy trousers — the same grey river-stone pendant on a leather cord visible at his open collar
```

| 번호 | 프롬프트 |
|---|---|
| M-01 정면 | `Character reference portrait, front view, head and shoulders, of {HERO_MODERN}. Calm, quietly confident expression. Plain mid-grey studio backdrop, soft key light. {STYLE}. No text.` — **H-01을 참조 이미지로 함께 넣는다(같은 얼굴 유지)** |
| M-02 45° | `…three-quarter view facing left… of {HERO_MODERN}…` (H-02 참조) |
| M-03 옆 | `…right-side profile… of {HERO_MODERN}…` (H-03 참조) |
| M-04 전신 | `Full-body character reference, standing, front view, of {HERO_MODERN}, black sneakers, holding a plain black smartphone with no logo in his right hand. Plain mid-grey backdrop. {STYLE}. No text.` (H-04 참조) |

검수: H-01과 M-01을 나란히 놓고 같은 사람으로 보이는지(눈썹·눈·코·턱선·흉터 위치) 확인한 뒤에만 승인.

## CHIEF — 부족장

### 고정 문구 {CHIEF}
```
a stern Korean man in his 60s, deep wrinkles, piercing dark eyes, long grey-streaked hair tied back, a very long thick grey beard that covers most of his mouth, a single horizontal ochre paint stripe across both cheeks, a heavy dark-brown bear-fur mantle over leather garments
```

| 번호 | 프롬프트 |
|---|---|
| C-01 정면 | `Character reference portrait, front view, head and shoulders, of {CHIEF}. Expressionless, authoritative gaze into the camera. Plain mid-grey backdrop, soft top-side key light. {STYLE}. No text.` |
| C-02 45° | `…three-quarter view facing right… of {CHIEF}…` |
| C-03 로우앵글 | `Low-angle character reference, seated on a rough stone throne, holding a staff of bone and wood upright in his right hand, of {CHIEF}. Plain dark backdrop, warm side light. {STYLE}. No text.` |
| C-04 전신 | `Full-body character reference, seated on a rough stone throne, front view, of {CHIEF}, a rolled-up blank yellowed hide parchment resting at his feet. Plain dark backdrop. {STYLE}. No text.` |

## TRIBE {TRIBE}
```
six to eight prehistoric tribe members of mixed ages and genders in hide clothing, standing in the background out of focus, faces in shadow, watching silently
```
군중은 기준 이미지를 만들지 않는다(얼굴을 흐리게 두어 일관성 관리 대상에서 뺀다).
