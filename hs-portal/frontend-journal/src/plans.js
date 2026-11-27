// 개인 이용권 이름. 지금 상품은 1·2·3년 이용권(12·24·36개월), 예전 주문은 1·6개월도 있다.
export const planLabel = (months) =>
  months >= 12 && months % 12 === 0 ? `${months / 12}년 이용권` : `${months}개월`;
