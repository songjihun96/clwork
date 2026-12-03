"""학생 사이트 미리보기 서버(LocalProvider 용). 운영 API 와 다른 프로세스·포트·도메인으로 띄운다.

    python -m uvicorn app.preview_server:app --port 8590

주소: http://<site_id>.preview.localhost:8590/ — 사이트마다 서브도메인이 달라 브라우저에서 서로 다른 출처(origin)가 되므로
한 학생의 스크립트가 다른 학생 사이트나 관제 툴(다른 포트·도메인)의 쿠키·저장소에 접근할 수 없다.
Cloudflare 운영에서는 deploy/preview-worker/worker.js 가 같은 규칙으로 동작한다. 학생 코드는 여기서도 '실행'하지 않고 파일만 내준다.
"""
from __future__ import annotations

import json
import posixpath
import re
from datetime import datetime, timezone
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, Response
from starlette.routing import Route

from .config import get_settings
from .deploy.providers import content_type

SITE_RE = re.compile(r"^[a-z0-9]{10,32}$")
HEADERS = {"X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


def _page(status: int, title: str, body: str) -> HTMLResponse:
    html = (
        "<!doctype html><html lang=ko><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{title}</title><body style='font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:90vh;color:#333'>"
        f"<div style='text-align:center'><h1 style='font-size:22px'>{title}</h1><p>{body}</p></div></body></html>"
    )
    return HTMLResponse(html, status_code=status, headers=HEADERS)


def root_dir() -> Path:
    return Path(get_settings().storage_dir) / "previews"


async def serve(request: Request) -> Response:
    host = (request.headers.get("host") or "").split(":")[0].lower()
    site = host.split(".")[0]
    if not SITE_RE.match(site):
        return _page(404, "사이트를 찾을 수 없어요", "주소를 다시 확인해 주세요.")
    base = root_dir() / site
    try:
        meta = json.loads((base / "_meta.json").read_text())
    except (OSError, ValueError):
        return _page(404, "사이트를 찾을 수 없어요", "삭제되었거나 아직 배포되지 않은 사이트예요.")
    if datetime.fromisoformat(meta["expires_at"]) <= datetime.now(timezone.utc):
        return _page(410, "보관 기간이 끝난 사이트예요", "임시 배포 기간이 지나 더 이상 볼 수 없어요. 선생님께 문의하세요.")
    ver = base / f"v{int(meta['version'])}"
    path = posixpath.normpath("/" + request.url.path).lstrip("/")
    candidates = [path, posixpath.join(path, "index.html")] if path else ["index.html"]
    if not posixpath.splitext(path)[1]:
        candidates.append("index.html")  # 화면 주소를 직접 연 SPA(React Router 등)
    for c in candidates:
        f = (ver / c).resolve()
        if ver.resolve() in f.parents and f.is_file():
            headers = dict(HEADERS)
            headers["Cache-Control"] = "no-cache" if f.suffix in (".html", ".htm") else "public, max-age=300"
            return FileResponse(f, media_type=content_type(f.name), headers=headers)
    nf = ver / "404.html"
    if nf.is_file():
        return FileResponse(nf, status_code=404, media_type="text/html; charset=utf-8", headers=HEADERS)
    return _page(404, "페이지를 찾을 수 없어요", "이 사이트에 해당 주소의 파일이 없어요.")


app = Starlette(routes=[Route("/{path:path}", serve, methods=["GET", "HEAD"])])
