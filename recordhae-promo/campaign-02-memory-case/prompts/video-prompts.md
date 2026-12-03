# 영상 생성 프롬프트 (한국어 · 영어)

방식: 해당 키프레임(IMG-xx)을 첫 장면으로 넣는 **이미지 투 비디오**. 프롬프트는 "움직임·카메라·소리"만 짧게 적는다(외형은 이미지가 정한다).
공통: 9:16, 1080p, 30fps 출력(모델 기본이 24fps면 편집에서 변환), 길이는 [shot-list.md](../planning/shot-list.md)의 "생성" 칸.

공통 꼬리말
- EN: `cinematic, photorealistic, deadpan serious tone, no one smiles, subtle natural motion, stable face, no text on screen`
- 부정: `smiling, laughing, cartoon, morphing face, extra fingers, warping objects, subtitles, text`

대사 처리: 영어 프롬프트에 한국어 대사를 따옴표로 넣으면 모델이 입 모양을 맞추려 한다(지원 모델만). **파일럿 결과로 방식 결정** — 상세는 [voice-prompts.md](voice-prompts.md). 아래 `대사:` 줄은 A안(모델 음성)일 때만 넣고, B안(후시 녹음)이면 빼고 `mouth moves naturally as if speaking` 로 바꾼다.

---

## SCENE 01 · 면접

**VID-01A** (IMG-01A, 4s)
- KO: 고정 카메라. 남자 손이 은색 볼펜을 한 번 딸깍 누른다. 조용한 사무실 공조음.
- EN: `Static camera. A man's hand clicks the silver pen once. Quiet office air-conditioning hum.`

**VID-01B** (IMG-01B, 4s)
- KO: 아주 느린 푸시인. 학생이 또박또박 말한다, 무릎 위 손에 힘이 들어간다. 대사: "여러 가지 활동을 했습니다."
- EN: `Very slow push-in. The student speaks clearly and rehearsed, hands tightening on his knees. He says in Korean: "여러 가지 활동을 했습니다."`

**VID-01C** (IMG-01C, 4s)
- KO: 고정. 면접관 머리가 아주 살짝 기운다(얼굴은 끝까지 안 보임). 대사: "예를 들면요?"
- EN: `Static over-the-shoulder. The interviewer's head tilts very slightly; his face stays hidden. He says in Korean: "예를 들면요?"`

**VID-01D** (IMG-01D, 4s)
- KO: 고정. 학생 입이 열렸다 닫히고, 눈만 한 번 흔들린다. 완전한 정적, 벽시계 째깍.
- EN: `Static extreme close-up. His lips part, then close; his eyes flicker once. Total silence except a ticking wall clock.`

## SCENE 02 · 법정

**VID-02A** (IMG-02A1 → 2A2, 4s×2)
- KO: 눈을 천천히 감는다 / (두 번째 클립) 눈을 번쩍 뜬다, 빛이 앰버로.
- EN: `(1) He slowly closes his eyes. (2) His eyes snap open under warm amber light.`

**VID-02B** (IMG-02B, 6s)
- KO: 높은 곳에서 크레인 하강. 방청객이 조용히 앉아 있고 헤이즈 속 빛줄기. 웅성임이 멎는다.
- EN: `Crane shot descending from high above the courtroom. Gallery sits still, light shafts through haze. Murmuring fades to silence.`

**VID-02C** (IMG-02C, 6s)
- KO: 느린 푸시인. 판사가 무표정하게 내려다보며 말한다. 대사: "피고인은 3년간 다양한 활동을 했다고 주장합니다."
- EN: `Slow push-in, low angle. The judge looks down, expressionless, and says in Korean: "피고인은 3년간 다양한 활동을 했다고 주장합니다."`

**VID-02D** (IMG-02D, 4s)
- KO: 검사가 일어서며 서류철을 탁 덮는다. 카메라 살짝 따라감. 대사: "하지만, 구체적인 증거가 없습니다."
- EN: `The prosecutor stands and snaps her folder shut; camera pans slightly with her. She says in Korean: "하지만, 구체적인 증거가 없습니다."`

**VID-02E** (IMG-02E, 4s)
- KO: 고정. 학생이 몸을 앞으로 내밀며 억울하게. 대사: "아니, 진짜 했는데요?"
- EN: `Static. The student leans forward, indignant but restrained, and says in Korean: "아니, 진짜 했는데요?"`

**VID-02F** (IMG-02F, 4s)
- KO: 판사가 의사봉을 든다. 대사: "증인을 부르겠습니다."
- EN: `The judge lifts the gavel and says in Korean: "증인을 부르겠습니다."`

**VID-02G** (IMG-02G, 4s)
- KO: 의사봉이 한 번 세게 내려쳐진다. 먼지 한 줄 튐.
- EN: `The gavel strikes the block once, hard. A small puff of dust.`

## SCENE 03 · 증인

**VID-03A** (IMG-03A, 6s)
- KO: 고정. 문이 열리고 경위가 흰 장갑 위에 로봇을 받쳐 든 채 엄숙하게 걸어 들어온다.
- EN: `Static. The doors swing open; the bailiff walks in solemnly, carrying the small robot on white-gloved palms like precious evidence.`

**VID-03B** (IMG-03B, 6s)
- KO: 아주 느린 푸시인. 로봇이 바퀴로 2cm 앞으로 나오고 센서가 천천히 위를 향한다. 사람 얼굴 없음.
- EN: `Very slow push-in. The robot rolls forward 2 cm on its wheels, its ultrasonic sensor tilting slowly upward. No face, no cartoon features.`

**VID-03C** (IMG-03C, 4s)
- KO: 학생이 놀라 눈이 커진다. 대사: "어, 너…!"
- EN: `The student's eyes widen in recognition. He says in Korean: "어, 너…!"`

**VID-03D** (IMG-03D, 4s)
- KO: 검사가 증인석을 보며 차갑게. 대사: "그래서, 무엇을 만들고 무엇을 배웠습니까?"
- EN: `The prosecutor turns toward the witness stand, cold. She says in Korean: "그래서, 무엇을 만들고 무엇을 배웠습니까?"`

**VID-03E** (IMG-03E, 4s)
- KO: 고정. 로봇 센서가 천천히 아래로 숙여지고, 바퀴가 1cm 뒤로 물러난다. 무음.
- EN: `Static. The robot's sensor slowly tilts down and it rolls back 1 cm. Silence.`

**VID-03F** (IMG-03F, 4s)
- KO: 느린 푸시인. 마이크 LED가 켜지고 스탠드 목이 아주 살짝 곧게 선다.
- EN: `Slow push-in. The microphone's blue LED glows and its stand straightens very slightly, proudly.`

**VID-03H** (IMG-03H, 4s)
- KO: 고정. 파란 LED가 한 번 깜빡이다 꺼진다.
- EN: `Static. The blue LED flickers once and goes dark.`

**VID-03I** (IMG-03I, 4s)
- KO: 느린 푸시인. 안전모가 스포트 아래 미동 없이, 턱끈만 살짝 흔들린다.
- EN: `Slow push-in. The safety helmet sits under the spotlight, only its chin strap swaying slightly.`

**VID-03J** (IMG-03J, 4s)
- KO: 검사가 한 단어씩 눌러 말한다. 대사: "그럼 그 머리 안에는, 무엇이 남았습니까?"
- EN: `The prosecutor speaks slowly, word by word, in Korean: "그럼 그 머리 안에는, 무엇이 남았습니까?"`

**VID-03K** (IMG-03K, 4s)
- KO: 고정. 턱끈이 한 번 축 늘어진다.
- EN: `Static. The chin strap droops once.`

**VID-03L** (IMG-03L, 4s)
- KO: 고정. 로봇이 제자리 회전, 마이크 스탠드가 기울고, 안전모가 돌아가 셋이 동시에 멀리 있는 학생을 향한다.
- EN: `Static. In unison, the robot rotates in place, the mic stand tilts, and the helmet turns, all three facing the distant student.`

**VID-03M** (IMG-03M, 4s)
- KO: 학생이 진심으로 배신감. 대사: "아니, 너희는 왜 다 기억을 못 해?"
- EN: `The student, genuinely betrayed, says in Korean: "아니, 너희는 왜 다 기억을 못 해?"`

## SCENE 04 · 결정적 질문

**VID-04C** (IMG-04C, 6s)
- KO: 느린 푸시인. 판사가 안경 너머로 내려다보며. 대사: "마지막으로 묻겠습니다. 기록은, 있습니까?"
- EN: `Slow push-in. The judge looks down over his glasses and says in Korean: "마지막으로 묻겠습니다. 기록은, 있습니까?"`

**VID-04D** (IMG-04D, 4s)
- KO: 고정. 학생이 정면을 본 채 작게. 대사: "…없습니다."
- EN: `Static. Facing forward, the student answers quietly in Korean: "…없습니다."`

**VID-04E** (IMG-04E, 6s)
- KO: 수직 탑샷에서 아주 느리게 상승. 백지는 그대로, 학생은 점점 작아진다. 완전한 정적.
- EN: `Top-down shot, camera rising very slowly. The giant blank paper stays still; the student grows smaller. Complete silence.`

## SCENE 05 · 기록해 등장

**VID-05A** (IMG-05A, 4s)
- KO: 고정 탑샷. 손이 꺼진 휴대폰을 백지 위로 학생 앞까지 스윽 민다.
- EN: `Static top-down. A hand slides a dark smartphone across the blank paper until it stops in front of the student.`

**VID-05B** (IMG-05B, 4s)
- KO: 서기가 눈을 안 마주치고 사무적으로. 대사: "이걸 쓰셨으면 됐을 텐데요."
- EN: `The clerk, not making eye contact, says flatly in Korean: "이걸 쓰셨으면 됐을 텐데요."`

**VID-05C** (IMG-05C, 4s)
- KO: 학생이 휴대폰을 내려다보다 고개를 든다. 대사: "이게… 뭡니까?"
- EN: `The student looks down at the phone, then up. He says in Korean: "이게… 뭡니까?"`

**VID-05D** (IMG-05B 다른 테이크, 4s)
- KO: 서기가 평범하게. 대사: "기록해요."
- EN: `The clerk says plainly, without emphasis, in Korean: "기록해요."`

**VID-05E** (IMG-05E, 6s)
- KO: 느린 푸시인. 휴대폰 화면이 켜지며 주황빛이 학생 얼굴에서 법정 전체로 번져 나간다. 방청객들이 천천히 고개를 든다.
- EN: `Slow push-in. The phone screen lights up; warm orange light spreads from the student's face across the whole courtroom. Gallery members slowly raise their heads.`

## SCENE 06 · 인서트 (실제 화면은 Remotion — 생성하지 않음)

**VID-06A** (IMG-06A, 4s)
- KO: 핸드헬드 느낌 약간. 실습실, 납땜 연기 속에서 학생이 휴대폰에 적는다(화면 안 보임).
- EN: `Slight handheld. In the workshop, through faint solder smoke, the student types notes on his phone; screen not visible.`

**VID-06B** (IMG-06B, 4s)
- KO: 복도를 걸으며 휴대폰에 적는다. 오후 햇살.
- EN: `He walks down the hallway typing on his phone, afternoon sunlight.`

**VID-06C** (IMG-06C, 4s)
- KO: 밤 책상, 완성된 로봇을 옆에 두고 기록한다. 로봇 센서가 학생 쪽으로 살짝 돈다.
- EN: `Night desk. He writes on his phone beside the finished robot; the robot's sensor turns slightly toward him.`

## SCENE 07 · 다시 면접실

**VID-07A** (IMG-07A, 4s)
- KO: 고정 OTS. 대사: "지난 3년 동안, 뭘 했죠?"
- EN: `Static over-the-shoulder, same as the opening. The interviewer says in Korean: "지난 3년 동안, 뭘 했죠?"`

**VID-07B** (IMG-07B, 6s)
- KO: 고정. 학생이 차분하게, 테이블 위 손. 대사: "실습 시간에 만든 라인트레이서부터 말씀드리겠습니다."
- EN: `Static. The student, calm and steady, hands on the table, says in Korean: "실습 시간에 만든 라인트레이서부터 말씀드리겠습니다."`

**VID-07C1 / 07C2** (4s×2)
- KO: (1) 학생이 손으로 크기를 그리며 설명 (2) 면접관 손이 메모한다.
- EN: `(1) The student explains, hands outlining a small object. (2) The interviewer's hand writes notes.`

**VID-07D** (IMG-07D, 4s)
- KO: 면접관이 처음으로 고개를 한 번 끄덕인다. 대사: "좋습니다."
- EN: `For the first time the interviewer nods once and says in Korean: "좋습니다."`

**VID-07E** (IMG-07E, 4s)
- KO: 측면 투샷. 학생: "그런데, 한 가지 부탁이 있습니다." 면접관: "무엇이죠?"
- EN: `Side two-shot. Student, in Korean: "그런데, 한 가지 부탁이 있습니다." Interviewer: "무엇이죠?"`

**VID-07F** (IMG-07F, 4s)
- KO: 아주 느린 푸시인. 학생이 휴대폰을 살짝 들며 진지하게. 대사: "지금 질문부터, 기록해도 될까요?"
- EN: `Very slow push-in. The student lifts his phone slightly and asks seriously in Korean: "지금 질문부터, 기록해도 될까요?"`

**VID-07G** (IMG-07D 다른 프레임, 4s)
- KO: 고정. 면접관이 무표정으로 학생을 본다. 눈 깜빡임 한 번 없음.
- EN: `Static. The interviewer stares at the student, expressionless, not even blinking.`

---

## 테이크 운영

- 샷당 기본 2테이크. 증인 샷(사람 없음)은 저가 티어부터, 얼굴 대사 샷은 상위 티어.
- 버리는 기준: 얼굴 바뀜 · 손가락 이상 · 물건 모양 녹아내림 · 화면에 글자 생김 · 웃음.
- 채택한 테이크는 `assets/generated-videos/<샷ID>_t<번호>.mp4`, 기록은 [../docs/production-log.md](../docs/production-log.md).
