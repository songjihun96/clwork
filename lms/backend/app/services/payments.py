"""결제사 어댑터. 지금은 토스페이먼츠와 '모의 결제'(개발·테스트 전용) 두 가지.

결제 확정은 언제나 서버가 한다.
  1) 주문 생성: 서버가 상품·쿠폰으로 금액을 계산해 저장한다(브라우저가 보낸 금액은 쓰지 않는다).
  2) 결제창: 브라우저가 결제사 창을 띄운다.
  3) 승인: 브라우저가 받은 paymentKey 를 서버로 보내면, 서버가 저장된 금액으로 결제사 승인 API 를
     부른다. 결제사가 승인해야만 paid 가 되고 이용권이 생긴다.
  4) 웹훅: 결제사가 상태 변경을 알려 오면, 서버가 결제사 조회 API 로 다시 확인한 뒤 반영한다
     (웹훅 본문만 믿지 않는다).

모의 결제는 APP_ENV 가 production 이 아닐 때만 켜진다. 실제 돈이 오가지 않는다.
"""

import base64
import secrets
from typing import Optional, Tuple

import requests

from ..core import config

TOSS_API = "https://api.tosspayments.com/v1"


class TossAdapter:
    name = "toss"

    def ready(self) -> bool:
        return bool(config.TOSS_SECRET_KEY and config.TOSS_CLIENT_KEY)

    def test_mode(self) -> bool:
        return config.TOSS_SECRET_KEY.startswith("test_")

    def _headers(self):
        token = base64.b64encode(f"{config.TOSS_SECRET_KEY}:".encode()).decode()
        return {"Authorization": f"Basic {token}", "Content-Type": "application/json"}

    def _post(self, path: str, body: dict, idem: Optional[str] = None) -> Tuple[bool, dict, str]:
        headers = self._headers()
        if idem:
            headers["Idempotency-Key"] = idem  # 같은 승인 요청을 두 번 보내도 한 번만 처리
        try:
            r = requests.post(f"{TOSS_API}{path}", json=body, headers=headers, timeout=20)
            data = r.json() if r.content else {}
            if r.status_code == 200:
                return True, data, ""
            return False, data, data.get("message") or f"결제사 오류({r.status_code})"
        except (requests.RequestException, ValueError) as exc:
            return False, {}, f"결제사와 통신하지 못했습니다: {exc}"

    def confirm(self, payment_key: str, order_no: str, amount: int):
        return self._post("/payments/confirm", {"paymentKey": payment_key, "orderId": order_no, "amount": amount},
                          idem=f"confirm-{order_no}")

    def cancel(self, payment_key: str, reason: str, amount: Optional[int] = None, idem: Optional[str] = None):
        body = {"cancelReason": (reason or "고객 요청")[:200]}
        if amount is not None:
            body["cancelAmount"] = int(amount)
        return self._post(f"/payments/{payment_key}/cancel", body, idem=idem)

    def lookup(self, payment_key: str):
        try:
            r = requests.get(f"{TOSS_API}/payments/{payment_key}", headers=self._headers(), timeout=20)
            data = r.json() if r.content else {}
            return (r.status_code == 200), data, ("" if r.status_code == 200 else data.get("message", "조회 실패"))
        except (requests.RequestException, ValueError) as exc:
            return False, {}, str(exc)


class MockAdapter:
    """개발·테스트용. 결제창 대신 화면의 '모의 결제' 버튼이 paymentKey 를 만든다."""

    name = "mock"
    _paid = {}

    def ready(self) -> bool:
        return config.PAYMENT_MOCK_ENABLED

    def test_mode(self) -> bool:
        return True

    def new_key(self) -> str:
        return "mock_" + secrets.token_hex(12)

    def confirm(self, payment_key: str, order_no: str, amount: int):
        if not self.ready():
            return False, {}, "모의 결제는 운영 환경에서 쓸 수 없습니다."
        if not payment_key.startswith("mock_"):
            return False, {}, "잘못된 결제 키입니다."
        if payment_key.endswith("_fail"):
            return False, {"code": "REJECT_CARD_PAYMENT"}, "카드사에서 승인을 거절했습니다(모의)."
        self._paid[payment_key] = {"orderId": order_no, "totalAmount": amount, "status": "DONE"}
        return True, {"paymentKey": payment_key, "orderId": order_no, "totalAmount": amount, "status": "DONE",
                      "method": "모의결제", "receipt": {"url": None}}, ""

    def cancel(self, payment_key: str, reason: str, amount: Optional[int] = None, idem: Optional[str] = None):
        p = self._paid.get(payment_key)
        if p is not None:
            p["status"] = "CANCELED" if amount is None or amount >= p["totalAmount"] else "PARTIAL_CANCELED"
        return True, {"paymentKey": payment_key, "status": "CANCELED"}, ""

    def lookup(self, payment_key: str):
        p = self._paid.get(payment_key)
        return (p is not None), (p or {}), ("" if p else "없는 결제")


TOSS = TossAdapter()
MOCK = MockAdapter()


def adapter(name: str):
    return {"toss": TOSS, "mock": MOCK}.get(name)


def default_provider() -> Optional[str]:
    if TOSS.ready():
        return "toss"
    if MOCK.ready():
        return "mock"
    return None


def status() -> dict:
    return {
        "toss": {"ready": TOSS.ready(), "test_mode": TOSS.ready() and TOSS.test_mode(),
                 "reason": None if TOSS.ready() else "TOSS_SECRET_KEY·TOSS_CLIENT_KEY 가 필요합니다(상점 계약)."},
        "mock": {"ready": MOCK.ready(), "reason": None if MOCK.ready() else "운영 환경에서는 꺼집니다."},
        "default": default_provider(),
        "client_key": config.TOSS_CLIENT_KEY if TOSS.ready() else None,
    }
