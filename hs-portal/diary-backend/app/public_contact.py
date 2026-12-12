"""누구나 쓰는 '문의하기'(2026-11-29) 공용 도구 — 기록해·우리동네 직업계고에 같은 파일을 둔다.

- 연락처 한 칸(전화 또는 이메일)을 나눠 읽는다.
- 같은 주소(IP)에서 몰아 보내는 것을 막는다(일꾼 프로세스마다 메모리로 센다 — DB 쪽 하루 한도와 같이 쓴다).
- 들어온 문의를 운영실(ops.ggm.kr)에 바로 알린다. 운영실 주소·토큰이 없으면 아무것도 안 한다.
  운영실 수집기도 10분마다 DB 의 '접수' 문의를 읽으므로, 여기서 알리지 못해도 늦게나마 뜬다.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.request
from collections import deque
from typing import Deque, Dict, Optional, Tuple

log = logging.getLogger("public_contact")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def split_contact(raw: str) -> Tuple[str, str]:
    """'010-1234-5678' 또는 'a@b.kr' → (메일, 전화). 둘 다 아니면 ('', '')."""
    s = (raw or "").strip()
    if "@" in s:
        return (s[:120], "") if EMAIL_RE.match(s) else ("", "")
    digits = re.sub(r"[^0-9]", "", s)
    if 9 <= len(digits) <= 12 and digits.startswith("0"):
        if len(digits) == 11:
            return "", f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"
        if len(digits) == 10 and digits.startswith("02"):
            return "", f"02-{digits[2:6]}-{digits[6:]}"
        if len(digits) == 10:
            return "", f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
        return "", digits[:20]
    return "", ""


def client_ip(request) -> str:
    """nginx 뒤에 있으므로 X-Real-IP·X-Forwarded-For 를 먼저 본다."""
    if request is None:
        return ""
    h = request.headers
    ip = (h.get("x-real-ip") or "").strip() or (h.get("x-forwarded-for") or "").split(",")[0].strip()
    if not ip and request.client:
        ip = request.client.host or ""
    return ip[:45]


class IpLimiter:
    """짧은 시간(10분)과 하루 두 겹으로 센다."""

    def __init__(self, per_10min: int = 5, per_day: int = 20):
        self.per_10min, self.per_day = per_10min, per_day
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        """보내도 되면 True(세고), 넘었으면 False."""
        if not key:
            return True
        now = time.time()
        with self._lock:
            if len(self._hits) > 5000:          # 오래된 주소 정리
                for k in [k for k, v in self._hits.items() if not v or now - v[-1] > 86400]:
                    self._hits.pop(k, None)
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] > 86400:
                q.popleft()
            recent = sum(1 for t in q if now - t <= 600)
            if recent >= self.per_10min or len(q) >= self.per_day:
                return False
            q.append(now)
            return True


def notify_ops(platform_kind: str, ext_id, label: str, title: str, sub: str, body: str,
               link: str, sms: str, created_at: Optional[str] = None) -> None:
    """운영실에 새 문의를 바로 알린다(백그라운드에서 부른다). 실패해도 문의 저장엔 영향 없음."""
    url = (os.getenv("OPS_EVENT_URL", "") or "http://127.0.0.1:8600/api/event/task").split("#", 1)[0].strip()
    token = (os.getenv("OPS_EVENT_TOKEN", "") or "").split("#", 1)[0].strip()
    if not url or len(token) < 24:
        return
    data = json.dumps({"kind": platform_kind, "id": str(ext_id), "label": label, "title": title[:200],
                       "sub": sub[:300], "body": body[:3000], "link": link, "sms": sms[:80],
                       "created_at": created_at}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            r.read(200)
    except Exception as e:  # noqa: BLE001
        log.warning("운영실 알림 실패: %s", e)
