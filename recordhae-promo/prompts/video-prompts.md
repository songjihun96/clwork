# 장면별 영상 생성 프롬프트 (이미지→영상)

## 공통 설정

| 항목 | 값 |
|---|---|
| 입력 | `image-prompts.md`의 승인된 키프레임(시작 프레임). S05-B만 시작+끝 프레임 |
| 비율 | 9:16 세로 |
| 길이 | 도구 최소 단위(5초 또는 4·6·8초) — 필요한 부분만 잘라 씀 |
| 해상도 | 도구가 주는 최고(1080p 이상). 720p만 되면 편집에서 업스케일 후 검수 |
| 소리 | 소리를 만드는 도구(예: Veo 3 계열)라도 **음악 없이**: `Audio: natural ambient sound only, no music, no voice-over.` 대사는 아래 "입 모양 방침"대로 |
| 끝에 항상 붙임 | `Realistic physics and natural motion blur, stable consistent face and hands, no morphing. No text, no subtitles, no logos, no watermark.` |
| 파일 이름 | `assets/generated-videos/<샷>/<샷>_take<n>_<도구>.mp4` + 같은 이름 `.json`(프롬프트·시드·설정) |

### 입 모양 방침
1. CHIEF는 수염이 입을 덮도록 설정했다 → 대사 샷은 "speaking slowly" 동작만 생성하고, 음성은 편집에서 맞춘다(입 움직임 시작·끝만 대사에 맞게 자름).
2. HERO의 "우가!"는 짧아서 입 모양만 맞으면 된다 → 생성 시 `he says a short guttural word twice` 정도로 입을 움직이게 하고 소리는 따로.
3. 그래도 어색하면 ① 대사 시작 시점에 상대 반응 샷으로 넘기거나(오프 화면 대사) ② 립싱크 기능(도구에 있을 때, 유료)을 쓴다. 이건 사용자 승인 뒤.

## 샷별 프롬프트

| 샷 | 사용 | 프롬프트 |
|---|---|---|
| S01-A | 4.8s | `Slow forward aerial drone glide over the misty prehistoric valley with a gentle rise; river glints in golden light; mist drifts slowly; birds far away. Majestic nature-documentary feel.` |
| S01-B | 1.2s | `The flint strike throws a burst of sparks; the dry grass catches and a small flame blooms and grows; smoke curls up. Locked-off camera, macro.` |
| S01-C | 1.2s | `The hammerstone strikes the flint once; a sharp flake splits off cleanly and stone chips scatter. Locked-off macro, hands move naturally with five fingers.` |
| S01-D | 2.3s | `Slow dolly-in from the low-angle wide shot toward a medium close-up of the man's face. He stays almost still; only his hair and deerskin tunic move in the wind; he blinks once and keeps a solemn gaze toward the horizon.` |
| S02-A | 1.5s | `Very slow push-in toward the kneeling man and the chief on the throne; torch flames flicker; smoke drifts; the tribe members stand motionless.` |
| S02-B | 3.5s | `The old chief speaks slowly and calmly like a strict interviewer, his beard moving slightly as he talks; minimal head movement; steady gaze down at the camera. Very slow push-in. Torchlight flickers.` |
| S02-C | 1.3s | `The young man thumps his fist once on his chest and says a short guttural word twice with earnest confidence; eyes locked upward on the chief. Locked-off camera.` |
| S02-D | 2.4s | `The chief leans forward a few centimeters and speaks a short question slowly; eyes narrow slightly; torchlight flickers on his face. Locked-off camera.` |
| S02-E | 1.2s | `Extreme close-up: the man's eyes dart left and right in silent panic; a single bead of sweat slides down his temple; he swallows. Locked-off camera.` |
| S02-F | 4.1s | `Slow pull-back from behind the kneeling man revealing the whole tribe silently staring at him; nobody moves; torches flicker; heavy silence.` |
| S03-A1 | 1.2s | `The chief pushes a huge rolled hide parchment; it unrolls across the cave floor toward the camera and lands flat with a puff of dust. The parchment stays completely blank.` |
| S03-A2 | 0.8s | `Top-down locked-off shot of the blank parchment; dust settles; the bone staff tip taps it once.` |
| S03-B | 2.5s | `The chief points the bone staff at the parchment and speaks one calm sentence like a routine administrative instruction; minimal movement.` |
| S03-C | 1.3s | `The young man looks up from the parchment to the chief and mutters a hesitant short sound, tilting his head slightly in confusion.` |
| S03-D | 1.0s | `Extreme close-up of the chief's eyes; he says two short words without blinking; a tiny flicker of torchlight.` |
| S03-E | 2.2s | `Extreme close-up of the young man's face frozen in silent shock; eyes widen slightly; almost no movement. Very slow dolly-in. Dim single torchlight.` |
| S04-A | 2.5s | `Side tracking shot moving alongside the man as he walks slowly and heavily through the misty moonlit forest, head down; mist swirls around his legs; natural walking motion.` |
| S04-B | 1.8s | `The man stops walking; ahead, the golden glow between the roots pulses softly; slight push-in over his shoulder; mist glows.` |
| S04-C | 2.2s | `Slow orbit around the smartphone lying in the roots; golden light rays shimmer; glowing dust drifts upward; the phone stays perfectly still with a dark blank screen. Mystical, reverent.` |
| S04-D | 1.8s | `Two hands carefully lift the smartphone from the roots and raise it toward the camera; its screen glows solid pure green; golden light intensifies. Steady hands, five fingers each, fingers off the screen.` |
| S04-E | 1.7s | `Close-up from below; the man stares at the glowing screen in awe; light flickers softly on his face; his lips part and he whispers a short sound.` |
| S05-B | 3.0s | (시작: S04-D 끝 프레임 / 끝: S05-B 끝 키프레임) `A swirling burst of golden energy envelops the man; the deerskin tunic dissolves into a white short-sleeve school shirt and navy trousers; his shaggy hair shortens and the stubble vanishes; the cave walls morph into a bright modern school workshop; the camera slowly orbits. His face and the scar above his left eyebrow stay exactly the same throughout.` |
| S05-C | 3.0s | `Slow arc around the student at the workbench as he types on the phone with both thumbs, glances at the circuit board, then back to the phone with a small satisfied nod. Daylight, dust in sunbeams. Screens are not visible to the camera.` |
| S06-A | 4.0s | `Slow-motion: the camera slowly orbits the young man in the summer field as wind ripples through the tall grass and his hair and shirt; he gently turns his head toward the horizon. Dreamy, nostalgic, sun flare.` |
| S06-B | 2.5s | `Slow-motion side profile; his hair moves in the wind; a faint smile forms; the river-stone pendant glints once in the sunlight. Locked-off.` |
| S06-C | 3.5s | `Extremely slow crane-up over the vast field as the grass waves in the wind; clouds drift slowly; the small figure stands still.` |

S04-D'(대체) · S05-A · S05-D · S07 전부는 생성하지 않는다 → Remotion(`editing/remotion`)에서 실제 화면으로 만든다.

## 검수 기준 (take 채택 조건)

1. 얼굴이 키프레임과 같은 사람인가(특히 S05-B 변신 전후)
2. 손가락·손 모양, 물체가 녹아내리거나 늘어나지 않는가
3. 글자·로고가 생기지 않았는가(양피지·폰·노트북)
4. 필요한 구간(“사용” 길이)에 흠이 없으면 나머지 구간 흠은 무시
5. 채택본은 `docs/production-log.md`에 take 번호·이유를 적는다
