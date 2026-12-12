# 음성 프롬프트 · 녹음 지시

대사·내레이션 원문과 시간은 `planning/script.md`가 기준이다. 여기엔 **목소리를 어떻게 만들지**만 적는다.

## 음성 만드는 방법 (사용자 결정 필요)

| 안 | 방법 | 비용 | 장점 | 주의 |
|---|---|---|---|---|
| A | **edge-tts**(이 PC에 7.3.1 설치됨) 한국어 남성 `ko-KR-InJoonNeural` · `ko-KR-HyunsuMultilingualNeural` | 무료 | 지금 바로 가편집(애니매틱) 가능 | 감정 연기가 약함. Microsoft 온라인 음성의 **상업 광고 이용 조건이 분명하지 않음** → 기존 UDJ 영상 README도 송출 전 성우 교체를 권함. **가편집용으로만 권장** |
| B | 유료 한국어 AI 음성(감정·톤 조절 되는 서비스) | 유료(사용자 승인) | 다큐 톤·노인 목소리 표현이 A보다 좋음 | 요금제의 **상업 이용·광고 송출 허용** 조항 확인 후 `asset-license-log.md`에 기록 |
| C | 성우 녹음(내레이션 1인 + 족장 1인) | 유료 | 가장 자연스러움, 저작인접권 계약 명확 | 일정·계약 필요 |
| 공통 | **"우가" 소리**는 사람이 직접 녹음(사용자·지인, 휴대폰으로도 충분) | 무료 | TTS로는 "우가"가 어색함 | 녹음자 이용 동의 한 줄 받아 두기 |

권장: **A로 애니매틱 → 타이밍 확정 → B 또는 C로 최종 교체.**

## 목소리 설계

### N · 내레이터
- 30~40대 남성, 낮고 진중한 자연 다큐 톤. 숨소리 조금, 끝을 내려 닫는다.
- 속도: 초당 약 5음절(기본 TTS보다 10~15% 느리게).
- 톤 변화 3단계: ① S01~S05 다큐(웅장·진지) ② S06 청춘 영화(부드럽고 아련하게, 속삭임에 가깝게) ③ S07 반전(담백, 살짝 어이없음) → "기록해."만 또렷하고 크게.
- edge-tts 가편집 설정: `voice=ko-KR-InJoonNeural, rate=-12%, pitch=-6Hz` (S06은 `rate=-18%, volume=-10%`, S07은 `rate=-5%`)
- 유료 AI 음성용 지시문:
  `Korean male narrator, 35 years old, deep and calm documentary voice like a serious nature documentary, slow pace, low pitch, slight breathiness, ends sentences with a falling tone. No humor in the voice.`

### 족장
- 60대 남성, 낮고 쉰 목소리, 권위적이지만 **소리치지 않음**. 면접관·행정 담당자처럼 평평하게.
- "자네의 자기소개서를 제출하게"는 아주 사무적으로 — 이 대비가 웃음 포인트.
- edge-tts 가편집: `voice=ko-KR-HyunsuMultilingualNeural, rate=-15%` → 편집에서 피치 -3반음 + 동굴 잔향(RT60 약 1.2초, 프리딜레이 30ms)
- 유료 AI 음성용 지시문:
  `Korean man in his 60s, low gravelly authoritative voice, slow and flat delivery like a strict interviewer reading a routine form, never shouting, slight rasp.`

### 우가(HERO)
- 짧은 감탄사만. 만화식 과장 금지 — 진심으로 대답하는 사람처럼.
- 녹음 목록(각 3번씩, 조용한 방, 입에서 20cm):

| 번호 | 소리 | 지시 |
|---|---|---|
| V-01 | 우가! 우가! | 자신 있게, 짧게 두 번. 두 번째가 조금 더 셈 |
| V-02 | (침 삼킴) | 실제로 침 삼키기 |
| V-03 | 우... 우가? | 작게, 끝을 올려 되묻기 |
| V-04 | ...우가? | 경외, 숨 섞인 속삭임 |

## 후처리(편집 단계)
- 전부 48kHz/24bit WAV, 대사 -18 LUFS 근처로 맞춘 뒤 믹스에서 최종 -14 LUFS.
- 동굴 장면(족장·우가)에만 동굴 잔향, 내레이션은 건조하게(가까운 마이크 느낌).
- 대사 자막은 음성 확정 후 실제 파형에 맞춰 SRT 생성(`editing/subtitles/`).
