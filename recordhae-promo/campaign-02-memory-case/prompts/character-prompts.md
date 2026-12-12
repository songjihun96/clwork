# 캐릭터 참조 이미지 프롬프트

용도: 영상 생성 전에 **캐릭터 참조 시트**를 만든다. 결과는 `assets/characters/<ID>/` 에 저장하고 [../docs/asset-license-log.md](../docs/asset-license-log.md) 에 도구·날짜·프롬프트 해시를 적는다.

공통 꼬리말(모든 프롬프트 끝에 붙임):

- EN: `photorealistic, cinematic still, 35mm film look, natural skin texture, neutral grey studio background, soft key light from left, no text, no letters, no logos, no watermark, fictional person, not resembling any celebrity`
- 부정(지원하는 도구만): `cartoon, anime, 3D render, plastic skin, extra fingers, distorted hands, text, watermark, logo, smiling`

시트 구성: ① 정면 상반신 ② 3/4 ③ 옆모습 ④ 전신 ⑤ 표정 A ⑥ 표정 B — 같은 시드/같은 참조로 연속 생성.

---

## CH01 한도윤

**KO** 19세 한국 청년(고3 학생 외형), 갸름한 얼굴, 쌍꺼풀 없는 눈, 짙은 일자 눈썹, 왼쪽 눈썹 끝에 작은 점. 짧은 검은 머리, 앞머리가 이마를 반쯤 덮음. 남색 교복 재킷(금색 단추 2개), 흰 셔츠, 남색 바탕 은색 사선 줄무늬 넥타이, 회색 바지, 왼쪽 가슴에 빈 명찰. 진지하고 약간 긴장한 표정.

**EN** 19-year-old young Korean man, final-year vocational high school senior, slim oval face, monolid eyes, thick straight dark eyebrows, small mole at the outer end of his left eyebrow, short black hair with bangs half covering the forehead. Navy school blazer with two gold buttons, white shirt, navy tie with thin silver diagonal stripes, grey trousers, blank name badge on left chest. Serious, slightly nervous expression.

- 표정 A(S01 굳음): `frozen, lips slightly parted, eyes wide, holding breath`
- 표정 B(S07 자신감): `calm confident gaze, relaxed shoulders, subtle composure, not smiling`
- 의상 변형(S06): `grey workshop uniform jacket with white safety helmet` / `grey hoodie at night desk`

## CH02 면접관 / CH03 판사

**KO** 50대 초반 한국 남성, 각진 턱, 옆 가르마의 짧은 반백 머리, 얇은 무테 안경, 무표정. 짙은 회색 정장, 흰 셔츠, 무지 남색 넥타이, 왼손 은색 손목시계.

**EN** Korean man in his early 50s, square jaw, short salt-and-pepper hair with a side part, thin rimless glasses, completely expressionless. Charcoal grey suit, white shirt, plain navy tie, silver wristwatch on left wrist.

- 판사 변형(**CH02 참조 이미지를 입력**으로): `same man, same face, same glasses and hair, now wearing a black judge's robe with wide sleeves and a dark burgundy band on the front, no emblem, no insignia`

## CH04 검사

**KO** 40대 초반 한국 여성, 턱선 길이 검은 단발(안쪽으로 말림), 날카로운 눈매, 옅은 화장, 작은 진주 귀걸이, 검은 정장 재킷과 흰 블라우스, 두꺼운 검은 서류철을 든 모습. 냉정한 표정.

**EN** Korean woman in her early 40s, chin-length black bob curled inward, sharp eyes, minimal makeup, small pearl earrings, black suit jacket over white blouse, holding a thick black document folder. Cold, precise expression.

## CH05 법정 서기

**KO** 30대 중반 한국 남성, 둥근 뿔테 안경, 단정한 가르마, 순한 인상, 흰 셔츠, 남색 니트 조끼, 검은 팔토시. 심드렁하고 사무적인 표정.

**EN** Korean man in his mid 30s, round tortoiseshell glasses, neat side-parted hair, gentle face, white shirt, navy knit vest, black sleeve protectors. Bored, matter-of-fact expression.

## CH06 법정 경위

**KO** 40대 한국 남성, 짧은 머리, 배지·문장 없는 짙은 남색 제복형 상의, 흰 장갑, 엄숙한 표정.

**EN** Korean man in his 40s, short hair, dark navy uniform-style jacket with no badges or insignia, white gloves, solemn expression.

---

## 물건 증인 (참조는 정면·3/4·옆·증인석 위 4장)

공통 EN 꼬리말: `real physical object, product photography realism, no face, no cartoon eyes, no mouth, no arms`

### CH08 라인트레이서 로봇

**KO** 손수 만든 약 20cm 크기의 라인트레이서 로봇. 투명 아크릴 판 2층, 노란 기어모터 바퀴 2개, 앞쪽에 은색 원통 두 개가 달린 파란 초음파 센서, 초록색 회로 보드, 알록달록한 점퍼선, 글자 없는 흰 마스킹테이프 한 줄, 손때 묻은 흔적.

**EN** Handmade line-following robot about 20 cm long, two stacked clear acrylic plates, two yellow geared-motor wheels, a blue ultrasonic sensor module with two silver cylinders at the front, green circuit board, colorful jumper wires, a strip of blank white masking tape, slightly worn from use.

### CH09 강당 무선 마이크

**KO** 은색 그릴의 검은 무선 핸드마이크, 손잡이 아래 작은 파란 LED, 작은 탁상 마이크 스탠드에 꽂혀 있음. 학교 강당에서 오래 쓴 듯한 작은 긁힘.

**EN** Black wireless handheld microphone with a silver mesh grille, small blue LED below the grille, mounted on a short desktop mic stand, small scratches from years of school auditorium use.

### CH10 실습실 안전모

**KO** 흰색 산업용 안전모, 앞 챙에 긁힘 몇 개, 검은 턱끈, 옆면에 글자 없는 흰 스티커.

**EN** White industrial safety helmet, a few scratches on the front brim, black chin strap, blank white sticker on the side.

---

## 검수

- 같은 캐릭터 6장의 얼굴이 같은가(눈썹 점·안경·머리 가르마)
- 실존 인물 닮은꼴 없음(사내 2명 이상 확인)
- 글자·로고가 생기지 않았는가 — 생겼으면 다시 생성
