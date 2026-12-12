"""개발용: 기록해 운영실 창구(/api/ops-bridge/inquiries/…)를 흉내 낸다(2026-11-30). 지어낸 문의만 담는다.

  .venv\Scripts\python dev\fake_bridge.py      # 127.0.0.1:8799, 토큰 devbridgedevbridgedevbridgedev1
run_dev.bat 이 OPS_BRIDGE 로 기록해를 이 주소에 잇는다.
"""
import json
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "devbridgedevbridgedevbridgedev1"
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
STORE = {
    1: {"id": 1, "category": "bug", "category_label": "오류 신고", "title": "(예시) 일지 저장이 안 돼요",
        "body": "(예시) 2학년 학생들이 일지를 저장하면 오류가 납니다.\n어제부터 그렇습니다.", "name": "(예시)김선생",
        "school_name": "(예시)한빛공고", "role_label": "선생님", "reply_email": "teacher@example.com", "phone": ""},
    2: {"id": 2, "category": "pub_pay", "category_label": "문의하기 · 이용권·결제", "title": "(예시) 1년권 환불",
        "body": "(예시) 1년권 샀는데 환불 되나요? 전화 주세요.", "name": "(예시)박학부모", "school_name": "",
        "role_label": "비회원", "reply_email": "", "phone": "010-0000-0000"},
}
for v in STORE.values():
    v.update(status="new", status_label="접수", reply="", replied_at=None, reply_mail_status="", created_at=NOW,
             public=v["category"].startswith("pub_"), mail_ready=True)
LABEL = {"new": "접수", "answered": "답변 완료", "closed": "처리 완료"}


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _go(self, method):
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self._send(401, {"detail": "토큰이 맞지 않습니다"})
        parts = self.path.split("/")
        try:
            d = STORE[int(parts[4])]
        except (IndexError, ValueError, KeyError):
            return self._send(404, {"detail": "문의를 찾을 수 없습니다."})
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if method == "POST":
            d.update(reply=body.get("reply", ""), status="answered", replied_at=NOW,
                     reply_mail_status="sent" if d["reply_email"] else "skipped")
            d["status_label"] = LABEL[d["status"]]
            return self._send(200, {**d, "mail_will_send": bool(d["reply_email"])})
        if method == "PATCH":
            d["status"] = body.get("status", d["status"])
            d["status_label"] = LABEL[d["status"]]
        return self._send(200, d)

    def do_GET(self):
        self._go("GET")

    def do_POST(self):
        self._go("POST")

    def do_PATCH(self):
        self._go("PATCH")


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8799), H).serve_forever()
