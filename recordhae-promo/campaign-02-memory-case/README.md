# 기록해 광고 2편 — THE MEMORY CASE (기억나지 않는 3년)

면접 → 기억 재판 → 기록해 → 다시 면접. 9:16 · 1080×1920 · 30fps.

| 결과물 | 위치 |
|---|---|
| 본편(약 84초) | `exports/previews/master.mp4` |
| 15초 시험본(로봇 증인, 가녹음) | `exports/previews/sample-robot.mp4` |
| 기획 문서 | `planning/` (콘셉트·대본·스토리보드·캐릭터·샷 리스트·제작 계획) |
| 프롬프트 | `prompts/` (AI 실사 영상으로 다시 만들 때용) |
| 제작 일지·라이선스·검수표 | `docs/` |

## 만드는 방식 (2026-11-29)

유료 AI 영상 대신 **Remotion 으로 직접 그린 '법정 스케치' 애니메이션**(비용 0). 사람은 얼굴 없이 역광·뒷모습 실루엣, 물건 증인(로봇·마이크·안전모)은 자세히 그림. 실제 서비스 화면은 App Store 등록용 원본 캡처. 대사는 타입캐스트(사용자 결제), 효과음·음악은 numpy 로 직접 합성.

## 다시 만들기

```
cd recordhae-promo/campaign-02-memory-case
python -I editing/split_typecast.py     # 타입캐스트 원본 → assets/audio/recorded/<줄ID>.wav
python editing/build_audio.py           # 음성 가공·효과음·음악·타임라인(editing/remotion/src/timeline.json)
cd editing/remotion
npm install                             # 처음 한 번
node render.mjs master                  # → exports/previews/master.mp4
node render.mjs master --stills 100 900 # 검수용 정지 화면
```

- 대사 한 줄만 바꾸기: 타입캐스트에서 그 줄을 다시 만들어 `assets/audio/recorded/<줄ID>.wav` 로 덮어쓰고 `build_audio.py` → 렌더. 줄 ID·문장은 `editing/build_audio.py` 의 `LINES`.
- 장면 그림·움직임: `editing/remotion/src/Master.tsx`(샷별 컴포넌트), 공용 그림은 `src/components/`.
- 샷 순서·길이는 `build_audio.py` 의 `main()` 에서 정한다(대사 길이에 맞춰 자동 계산).
- `editing/remotion/public/app/` 화면을 바꾸려면 원본 캡처만 넣는다(재생성·편집 금지).
