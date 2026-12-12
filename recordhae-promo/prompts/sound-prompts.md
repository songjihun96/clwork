# 음악·효과음 설계

**원칙: 저작권이 분명한 소리만 쓴다.** 모든 음원은 출처·라이선스·다운로드 날짜를 `docs/asset-license-log.md`에 적는다. 출처를 못 적는 소리는 쓰지 않는다.

## 음악 만드는 방법 (사용자 결정 필요)

| 안 | 방법 | 비용 | 메모 |
|---|---|---|---|
| A | 직접 합성(기존 `hs-portal/video/src/script/build_bgm.py`처럼 코드로 생성) | 무료 | 저작권 문제 없음. 다만 **웅장한 오케스트라·합창은 품질 한계** → 피아노(M5)·브랜드 사운드(M6)·드론(M2)에 적합 |
| B | 상업 이용 가능한 음원 구독 서비스(광고·SNS 송출 라이선스 포함 요금제) | 유료 | 오케스트라(M1·M3·M4)에 적합. 유튜브 오디오 보관함은 **유튜브 밖(틱톡·릴스)** 이용 조건을 꼭 확인 |
| C | AI 음악 생성 서비스(유료 요금제의 상업 이용권) | 유료 | 요금제별 소유권·상업 이용 조항 확인 필수 |

권장: **M2·M5·M6은 A(직접 합성), M1·M3·M4는 B 또는 C** (사용자 승인 뒤).

## 음악 큐 시트

| 큐 | 시간 | 분위기 | 악기·구성 | 템포 | 생성/검색 프롬프트(B·C용) |
|---|---|---|---|---|---|
| M1 | 0:00–0:09.5 | 웅장한 역사 다큐 | 낮은 현악 지속음 → 호른 선율, 7.2초 팀파니 한 번 | 70bpm | `Epic orchestral nature documentary opening, low sustained strings, noble French horn melody, single timpani hit, awe-inspiring, no vocals, 10 seconds` |
| M2 | 0:09.5–0:30.3 | 긴장(법정극) | 첼로 지속음 + 저음 타악 맥박, "구체적으로" 뒤 한 박 쉼, 0:30.3 **뚝 끊김** | 60bpm | `Tense minimal cinematic drone, low cello pedal, slow heartbeat-like sub percussion, interrogation mood, no melody, no vocals, 21 seconds, hard stop at end` |
| — | 0:30.3–0:32.5 | 정적 | 무음(물방울 효과음만) | — | — |
| M3 | 0:32.5–0:42.5 | 신비·종교화 | 높은 현악 하모닉스 → 합창 "아—" 크레셴도, 0:39 정점 | 자유 | `Mystical sacred discovery cue, shimmering high string harmonics, wordless choir swelling to a radiant climax, celestial, 10 seconds` |
| M4 | 0:42.5–0:52.5 | 변신·블록버스터 | 브라스 + 합창 + 큰 타악(44초 정점) → 47초부터 가벼운 현악 오스티나토 | 120bpm | `Triumphant orchestral transformation hit, brass and choir with big drums, then transitions into a light hopeful string ostinato, 10 seconds` |
| M5 | 0:52.5–0:59.0 | 청춘 영화 | 피아노 솔로, 밝은 장조, 느린 4/4, 59.0초 마지막 화음 → 2초 정적 | 72bpm | `Nostalgic solo piano, gentle bright major key, Korean youth film summer mood, slow, sparse, ending on a held chord, 7 seconds` |
| M6 | 1:03.0–1:10.0 | 브랜드 | 짧은 피아노 두 음 + 가벼운 베이스 → 1:06.1 "기록해"에 3음 로고 사운드 | 100bpm | `Short modern brand sting, two soft piano notes, light bass pulse, ending with a clean three-note logo motif, 7 seconds` |

## 효과음 목록

| ID | 시간 | 소리 | 메모 |
|---|---|---|---|
| FX-01 | 0:00–0:04.8 | 바람, 먼 새, 강물 | 앰비언스 |
| FX-02 | 0:04.8 | 부싯돌 "딱" + 불 붙는 "화르르" | |
| FX-03 | 0:06.0 | 돌 깨지는 "탁" | |
| FX-04 | 0:07.2–0:09.5 | 바람에 가죽 펄럭 | |
| FX-05 | 0:09.2–0:30.3 | 횃불 타닥, 동굴 물방울 | J-cut으로 0.3초 먼저 |
| FX-06 | 0:14.6 | 가슴 치는 "퍽" | |
| FX-07 | 0:18.6 | 침 삼킴 | V-02 녹음 |
| FX-08 | 0:23.3–0:24.8 | 두루마리 "촤르륵 — 쿵" + 먼지 | |
| FX-09 | 0:31.4 | 정적 속 물방울 한 번(잔향 길게) | 웃음 포인트 |
| FX-10 | 0:32.5–0:36.8 | 밤벌레, 마른 잎 밟기 | |
| FX-11 | 0:35.0 | 빛이 울리는 "웅—" | |
| FX-12 | 0:36.8 | 반짝이는 차임 | |
| FX-13 | 0:39.0 | 화면 켜지는 부드러운 "띵" | 실제 앱 효과음 아님 → 일반 UI음 |
| FX-14 | 0:42.5 | 화면 터치 "톡" | |
| FX-15 | 0:44.0 | 에너지 "우우웅—쾅" + 바람 휘몰아침 | |
| FX-16 | 0:47.0–0:52.5 | 실습실 환풍기·키보드, 카드 등장 "슉"×3 | |
| FX-17 | 0:52.5–1:02.5 | 바람, 풀잎, 먼 매미 | 0:59.0–1:01.5는 바람만 |
| FX-18 | 1:02.5 | **완전 무음 0.5초** | |
| FX-19 | 1:03.0 / 1:04.5 | 목업 "슉", 화면 전환 "톡" | |

효과음 출처 후보: 직접 녹음·합성(무료), 퍼블릭 도메인(CC0) 효과음, 유료 효과음 라이브러리(상업 라이선스). CC-BY 같은 표기 의무가 있는 소리는 설명란 표기 계획까지 적은 뒤에만 쓴다.

## 믹스 기준
- 최종 -14 LUFS, true peak -1 dBTP.
- 내레이션·대사가 나올 땐 음악 -10~-12dB 덕킹.
- 정적 구간(0:30.3–0:32.5, 0:59–1:01.5, 1:02.5–1:03.0)은 진짜로 조용하게 — 음악 잔향도 잘라 낸다.
