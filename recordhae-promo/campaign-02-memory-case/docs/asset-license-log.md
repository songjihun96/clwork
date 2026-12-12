# 자산 라이선스 기록

모든 외부·생성 자산을 쓰기 전에 한 줄씩 적는다. 근거(약관 링크·캡처 파일)가 없으면 최종본에 넣지 않는다.

| 자산 | 파일 | 종류 | 출처/도구 | 라이선스·상업 이용 근거 | 확인 날짜 | 비고 |
|---|---|---|---|---|---|---|
| 기록해 아이콘 | assets/logo/favicon.svg (복사 예정) | 로고 | 자사(hs-portal/frontend-journal/public/favicon.svg) | 자사 소유 | 2026-11-29 | 원본 파일 수정 금지, 복사본 사용 |
| 기록해 실제 화면 | assets/screenshots/ (예정) | 캡처 | 자사 서비스, 가상 학생 데모 데이터 | 자사 소유 | — | 개인정보 없음 확인 후 기록 |
| App Store 배지 | (예정) | 배지 | Apple 공식 배지 | Apple 마케팅 가이드라인 준수 | — | 공식 파일만, 변형 금지 |
| Pretendard 글꼴 | editing/remotion/public/fonts/PretendardVariable.woff2 | 글꼴 | hs-portal/video/src/public/fonts 에서 복사 | SIL OFL 1.1(상업 이용 가능, LICENSE-Pretendard.txt 함께 복사) | 2026-11-29 | |
| 효과음·현악 스팅·룸톤 | editing/remotion/public/audio/sfx/*.wav | 소리 | editing/build_audio.py 로 numpy 합성 | 직접 만듦(외부 음원 없음) | 2026-11-29 | |
| 시험 장면 음성(가녹음) | (본편에서는 타입캐스트 음성으로 교체됨) | 음성 | edge-tts | 상업 이용 근거 불분명 — 본편 미사용 | 2026-11-29 | assets/audio/recorded 가 없을 때만 쓰임 |
| 본편 대사 35줄 | assets/audio/recorded/*.wav (원본: assets/audio/typecast_raw_v2) | 음성 | 타입캐스트(studio.typecast.ai) 프로젝트 '기록해 광고2 기억나지 않는 3년', 성우 진헌·권일·혜진·종대·덕환·다보나 기자·병훈·셰인 | 유료 플랜(Basic) 생성물 상업 이용 가능으로 안내됨. **단, 기업·에이전시는 비즈니스 요금제를 쓰라는 안내가 있어 회사 광고 사용 전 약관 확인 필요** | 2026-11-29 | 1차 다운로드(typecast_raw_2026-11-29)는 줄 경계 문제로 안 씀 |
| 실제 앱 화면 5장 | editing/remotion/public/app/*.png (= assets/screenshots/ios_*.png) | 캡처 | hs-portal/diary-app/store/ios_screenshots (App Store 등록용 원본, 가상 학생 '김준비'·가상산업고등학교) | 자사 소유 | 2026-11-29 | 1.0.0 화면 — 아래 탭 바(현재 앱과 다름)는 잘라 보이지 않게 함 |
| 기록해 아이콘 | editing/remotion/public/logo/recordhae-icon.svg | 로고 | hs-portal/frontend-journal/public/favicon.svg 복사 | 자사 소유 | 2026-11-29 | 원본 수정 없음 |
| 그림(법정·로봇·의사봉·실루엣) | editing/remotion/src/components/*.tsx | 벡터 그림 | 코드로 직접 그림 | 직접 만듦 | 2026-11-29 | |

## 아직 정하지 않은 것

- 영상·이미지 생성 도구 결과물의 상업 이용 조건(도구 확정 후 약관 확인)
- 최종 음성 도구(Azure AI Speech / 상업 라이선스 TTS / 사람 성우 — 성우면 동의서)
- 음악·효과음 라이브러리를 쓸 경우 곡별 라이선스
- edge-tts: 상업 이용 근거 불분명 → **가녹음 전용, 최종본 사용 금지**
