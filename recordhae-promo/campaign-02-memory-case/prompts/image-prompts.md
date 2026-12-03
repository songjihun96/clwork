# 이미지 생성 프롬프트 — 배경 · 샷 키프레임

키프레임 = 각 샷의 **첫 장면 이미지**. 캐릭터 참조(assets/characters)와 배경 참조(assets/backgrounds)를 함께 넣어 만든 뒤, 이 이미지로 이미지 투 비디오를 돌린다.
모두 **9:16 세로(1080×1920 이상)**. 공통 꼬리말은 [character-prompts.md](character-prompts.md)와 같다(`no text, no letters, no logos…`).
`@CH01` 처럼 쓴 곳은 그 캐릭터 참조 이미지를 입력으로 넣는다는 뜻.

색 지정 꼬리말:
- 면접실: `cool white daylight, soft flat light, muted teal-grey palette, low contrast`
- 법정: `warm amber tungsten top light, cold window backlight, light haze, deep walnut wood, high contrast, deep blacks`
- 면접실(S07): 면접실 꼬리말 + `slightly warmer color temperature`

---

## 배경 참조

| ID | KO | EN |
|---|---|---|
| IMG-BG01 면접실 | 깨끗한 회사 면접실, 흰 벽, 밝은 원목 긴 테이블, 반쯤 내린 블라인드, 벽시계, 물컵 두 개, 로고 없음, 사람 없음 | Clean modern corporate interview room, white walls, long light oak table, half-lowered window blinds, plain wall clock, two glasses of water, no logos, empty, vertical 9:16 |
| IMG-BG02 법정 | 한국식 현대 법정, 호두나무 판넬, 높은 판사석, 왼쪽 검사석, 오른쪽 피고인석과 작은 서기 책상, 가운데 증인석, 뒤쪽 방청석, 휘장·국기·글자 없음 | Modern Korean-style courtroom, walnut wood panels, elevated judge's bench, prosecutor's desk on the left, defendant's desk with a small clerk's desk on the right, witness stand in the center, public gallery seats at the back, no emblems, no flags, no text, vertical 9:16 |
| IMG-BG02W 증인석 | 증인석 클로즈업: 원목 받침대, 작은 탁상 마이크, 빈 원목 명패, 어두운 배경 위 단독 스포트 | Close view of a wooden witness stand with a small desk microphone and a blank wooden nameplate, single spotlight, dark background |
| IMG-BG03 실습실 | 직업계고 전자 실습실, 작업대, 납땜 인두, 부품 상자, 오실로스코프, 낮 창빛 | Vocational high school electronics workshop, workbenches, soldering irons, parts bins, oscilloscope, daylight through windows |
| IMG-BG04 복도 | 한국 고등학교 복도와 강당 입구, 오후 햇살 | Korean high school hallway leading to an auditorium entrance, afternoon sunlight |
| IMG-BG05 밤 책상 | 학생 방 밤, 책상 스탠드, 만들다 만 로봇 부품, 창밖 어둠 | Student's bedroom desk at night, desk lamp, half-assembled robot parts, dark window |

---

## SCENE 01

| ID | KO | EN |
|---|---|---|
| IMG-01A | 위 45°에서 본 원목 테이블 위 자기소개서 서류(글자 흐림)와 은색 노크식 볼펜, 면접관 손(@CH02 시계)이 볼펜 위에 | 45-degree top view of a light oak table with a résumé document (text unreadable, blurred) and a silver click pen, a middle-aged man's hand with a silver watch resting on the pen, interview room light |
| IMG-01B | @CH01 도윤이 의자에 반듯이 앉아 정면을 봄, 무릎 위 두 손 꽉, 자신 있는 척하는 표정, 배경 흐린 면접실 | @CH01 sitting upright facing camera, hands clenched on his knees, rehearsed confident expression, blurred interview room behind, close-up 85mm |
| IMG-01C | @CH02 면접관 뒤통수와 어깨 너머로 보이는 도윤(작게, 테이블 건너편), 면접관 얼굴 안 보임 | Over-the-shoulder from behind @CH02 (back of head and shoulder only, face not visible), @CH01 seated across the table in the background |
| IMG-01D | @CH01 눈~입 익스트림 클로즈업, 굳은 얼굴, 입술 살짝 벌어짐 | Extreme close-up of @CH01 from eyes to mouth, frozen, lips slightly parted |

## SCENE 02

| ID | KO | EN |
|---|---|---|
| IMG-02A1 | 도윤 눈 ECU, 면접실 빛(차가움) | Extreme close-up of @CH01's eyes, cool white light |
| IMG-02A2 | 같은 눈 ECU, 법정 빛(앰버, 대비 강함) | Same extreme close-up of @CH01's eyes, warm amber courtroom light, high contrast |
| IMG-02B | @BG02 법정 높은 곳에서 내려다본 익스트림 와이드, 피고인석에 작은 도윤, 판사석에 판사, 방청석 가득 | Extreme wide high-angle view of @BG02, tiny @CH01 at the defendant's desk, @CH03 at the bench, gallery full of people |
| IMG-02C | @CH03 판사 로우앵글 MCU, 판사석 위, 의사봉 옆 | Low-angle medium close-up of @CH03 at the elevated bench, gavel beside him |
| IMG-02D | @CH04 검사가 검사석에서 일어나는 중, 서류철을 덮는 손 | @CH04 rising from the prosecutor's desk, closing her thick folder |
| IMG-02E | @CH01 피고인석에서 억울한 표정, 몸을 살짝 앞으로 | @CH01 at the defendant's desk, leaning forward slightly, indignant but restrained |
| IMG-02F | @CH03 MCU 정면, 의사봉을 든 손 | @CH03 medium close-up, hand raising the gavel |
| IMG-02G | 의사봉과 받침 ECU, 앰버 스포트 | Extreme close-up of a wooden gavel above its sound block, amber spotlight |

## SCENE 03

| ID | KO | EN |
|---|---|---|
| IMG-03A | 법정 출입문 축 와이드, 문 열리는 중, @CH06 경위가 흰 장갑 낀 두 손으로 @CH08 로봇을 증거물처럼 받쳐 듦 | Wide shot toward courtroom double doors opening, @CH06 carrying @CH08 on both white-gloved palms like evidence |
| IMG-03B | @BG02W 증인석 위 @CH08 로봇, 로봇 높이 눈높이 MCU, 인터뷰 조명(키+림) | @CH08 on @BG02W, camera at the robot's eye level, interview lighting with key and rim light, dark background |
| IMG-03C | @CH01 CU, 반가움+당황 | Close-up of @CH01, surprised recognition |
| IMG-03D | @CH04 MS, 증인석 쪽을 보며 질문 | Medium shot of @CH04 questioning toward the witness stand |
| IMG-03E | @CH08 정면 CU, 센서가 살짝 아래를 향함 | Close-up of @CH08 front, ultrasonic sensor tilted slightly down |
| IMG-03F | @BG02W 위 @CH09 마이크(스탠드), LED 켜짐 | @CH09 on its stand on @BG02W, blue LED on |
| IMG-03H | @CH09 LED 클로즈업 | Close-up of @CH09's small blue LED |
| IMG-03I | @BG02W 위 @CH10 안전모 | @CH10 resting on @BG02W, interview lighting |
| IMG-03J | @CH04 CU, 한 단어씩 눌러 묻는 표정 | Close-up of @CH04, pointed and deliberate |
| IMG-03K | @CH10 CU, 턱끈이 늘어져 있음 | Close-up of @CH10, chin strap hanging |
| IMG-03L | 증인석 쪽에서 피고인석 쪽으로 본 와이드, 앞에 증인 셋(로봇·마이크·안전모)이 나란히, 멀리 도윤 | Wide shot from behind the witness stand toward the defendant's desk, @CH08 @CH09 @CH10 lined up in the foreground, @CH01 in the distance |
| IMG-03M | @CH01 CU, 배신감 | Close-up of @CH01, genuinely betrayed |

## SCENE 04

| ID | KO | EN |
|---|---|---|
| IMG-04C | @CH03 MCU, 앞으로 살짝 숙임, 안경 너머로 내려다봄 | @CH03 medium close-up, leaning forward, looking down over his glasses |
| IMG-04D | @CH01 정면 CU, 고개 들고 작게 대답 직전 | @CH01 frontal close-up, chin up, about to answer quietly |
| IMG-04E | 수직 탑샷: 피고인석 책상을 덮은 거대한 흰 백지(가로 3m), 그 위 끝에 작게 앉은 도윤, 주변 어두움 | Straight top-down shot: an enormous blank white sheet of paper (3 m wide) covering the defendant's desk, @CH01 seated small at its edge, surroundings dark |

## SCENE 05

| ID | KO | EN |
|---|---|---|
| IMG-05A | 04E와 같은 탑샷, 프레임 오른쪽에서 @CH05 손(팔토시)이 꺼진 휴대폰을 백지 위로 미는 중 | Same top-down shot, @CH05's hand with black sleeve protector sliding a dark smartphone across the blank paper from frame right |
| IMG-05B | @CH05 CU, 눈을 마주치지 않음 | Close-up of @CH05, eyes not meeting the camera, bored |
| IMG-05C | @CH01 CU, 휴대폰을 내려다봄 | Close-up of @CH01 looking down at the phone |
| IMG-05E | 로우앵글, 휴대폰 화면의 주황빛(#f26522)이 도윤 얼굴을 밝힘, 뒤로 주황빛 받는 방청객, 화면 내용은 안 보이는 각도 | Low angle, warm orange light (#f26522) from a smartphone screen illuminating @CH01's face, gallery behind catching orange glow, screen content not visible |

## SCENE 06 (인서트)

| ID | KO | EN |
|---|---|---|
| IMG-06A | @BG03 실습실, 실습복 입은 도윤의 손이 휴대폰에 적는 중(화면 안 보임), 작업대 위 라인트레이서 부품 | @BG03, @CH01 in grey workshop uniform typing on a phone (screen not visible), line-following robot parts on the bench |
| IMG-06B | @BG04 복도, 교복 도윤이 걸으며 휴대폰에 적음 | @BG04, @CH01 in school uniform walking and typing on his phone |
| IMG-06C | @BG05 밤 책상, 후드티 도윤이 완성된 @CH08 로봇 옆에서 기록 | @BG05, @CH01 in grey hoodie writing on his phone next to the finished @CH08 |

## SCENE 07

| ID | KO | EN |
|---|---|---|
| IMG-07A | **IMG-01C 를 입력**, 같은 구도·조명만 약간 따뜻하게 | Same composition as IMG-01C, slightly warmer color temperature |
| IMG-07B | **IMG-01B 를 입력**, 같은 구도, 두 손은 테이블 위, 차분한 자신감 | Same composition as IMG-01B, hands now resting on the table, calm confidence, slightly warmer |
| IMG-07C1 | 도윤 MS, 손으로 크기를 설명하는 동작 | @CH01 medium shot, gesturing with hands to explain size |
| IMG-07C2 | 면접관 손이 서류에 메모 | @CH02's hand writing notes on the document |
| IMG-07D | @CH02 MCU 정면(처음 얼굴 공개), 무표정 | @CH02 frontal medium close-up, expressionless |
| IMG-07E | 테이블 측면 투샷, 왼쪽 도윤·오른쪽 면접관 | Side two-shot across the table, @CH01 left, @CH02 right |
| IMG-07F | @CH01 CU, 휴대폰을 가슴 높이로 살짝 들어 올림(화면 안 보임) | Close-up of @CH01 holding his phone up at chest level, screen facing away |
