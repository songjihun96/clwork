// 개발 서버(udjschool-dev.ggm.kr)에서 열렸는지. 개발 서버는 운영 API·DB 를 그대로 쓰므로
// 방문자 수·학교 조회수·미리보기 유입은 세지 않는다(운영 통계에 섞이지 않게).
export const IS_DEV_SITE = typeof window !== "undefined" && /(^|\.)udjschool-dev\./.test(window.location.hostname);
