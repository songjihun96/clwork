"""Cloudflare R2 + 미리보기 Worker 실제 점검(운영 전 1회).

backend/.env.dev(또는 .env)에 아래 값이 있어야 한다. 값은 화면에 출력하지 않는다.
    DEPLOY_PROVIDER=cloudflare_r2
    PREVIEW_URL_TEMPLATE=https://{site}.<미리보기 도메인>
    R2_ACCOUNT_ID / R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY / R2_BUCKET

    .venv/Scripts/python tools/cf_check.py            # 점검만
    .venv/Scripts/python tools/cf_check.py --sites 2  # 시험 사이트 2개를 동시에 올리고 하나를 지워 보기(기본)

하는 일: ① R2 버킷 접근(목록·쓰기·지우기) ② 없는 주소에 Worker 가 '사이트를 찾을 수 없어요'(404)를 내는지(와일드카드 DNS·인증서·라우트)
③ 시험 사이트 N개를 동시에 배포해 각 주소가 자기 내용을 보여 주는지 ④ 하나를 다시 배포해도 다른 사이트가 그대로인지
⑤ 만료 시각을 과거로 바꾸면 410 이 나오는지 ⑥ 하나를 지우면 그 주소만 404 가 되는지. 끝나면 시험 사이트를 모두 지운다.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import secrets
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.deploy.providers import CloudflareR2Provider, DeployError  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    print(("  PASS " if ok else "  FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)
    return ok


def get(url: str, tries: int = 6) -> httpx.Response | None:
    last = None
    for _ in range(tries):
        try:
            last = httpx.get(url, timeout=15, follow_redirects=False)
            return last
        except httpx.HTTPError as e:  # DNS 전파·인증서 발급 대기
            last = e
            time.sleep(5)
    print(f"    요청 실패: {type(last).__name__}: {last}", flush=True)
    return None


def main(n: int) -> int:
    s = get_settings()
    print(f"제공자={s.deploy_provider}  주소 형식={s.preview_url_template}  버킷={s.r2_bucket or '(없음)'}", flush=True)
    prov = CloudflareR2Provider()
    if not check("R2 설정값 있음", prov.available(), "R2_ACCOUNT_ID·R2_ACCESS_KEY_ID·R2_SECRET_ACCESS_KEY·R2_BUCKET"):
        return 1
    check("주소 형식이 https", s.preview_url_template.startswith("https://") and "{site}" in s.preview_url_template)
    c = prov.client()
    key = f"_healthcheck/{secrets.token_hex(6)}.txt"
    try:
        c.list_objects_v2(Bucket=s.r2_bucket, MaxKeys=1)
        c.put_object(Bucket=s.r2_bucket, Key=key, Body=b"ok")
        c.delete_object(Bucket=s.r2_bucket, Key=key)
        check("R2 버킷 목록·쓰기·지우기", True)
    except Exception as e:  # noqa: BLE001
        check("R2 버킷 목록·쓰기·지우기", False, f"{type(e).__name__}: {str(e)[:200]}")
        return 1

    probe = s.preview_url_template.format(site=secrets.token_hex(8)) + "/"
    r = get(probe)
    check("없는 주소 → Worker 의 404 화면(와일드카드 DNS·HTTPS·라우트)", bool(r and r.status_code == 404 and "사이트를 찾을 수 없어요" in r.text), f"{r.status_code if r else '연결 실패'} {probe}")

    sites = [secrets.token_hex(8) for _ in range(n)]
    tmp = Path(tempfile.mkdtemp(prefix="cfcheck-"))
    exp = datetime.now(timezone.utc) + timedelta(hours=1)

    def make(i: int, text: str) -> Path:
        d = tmp / f"s{i}-{secrets.token_hex(3)}"
        (d / "assets").mkdir(parents=True)
        (d / "index.html").write_text(f"<!doctype html><meta charset=utf-8><link rel=stylesheet href=assets/a.css><h1>{text}</h1>", encoding="utf-8")
        (d / "assets" / "a.css").write_text("h1{color:teal}")
        return d

    try:
        t0 = time.monotonic()
        with cf.ThreadPoolExecutor(max_workers=n) as pool:
            urls = list(pool.map(lambda i: prov.deploy(sites[i], 1, make(i, f"시험 사이트 {i}"), exp), range(n)))
        check(f"시험 사이트 {n}개 동시 배포", True, f"{time.monotonic() - t0:.1f}s")
        ok = 0
        for i, u in enumerate(urls):
            r = get(u + "/")
            ok += bool(r and r.status_code == 200 and f"시험 사이트 {i}" in r.text)
        check("각 주소가 자기 내용을 보여 줌", ok == n, f"{ok}/{n}")
        r = get(urls[0] + "/assets/a.css")
        check("정적 파일·형식(Content-Type)", bool(r and r.status_code == 200 and "text/css" in r.headers.get("content-type", "")), r.headers.get("content-type", "") if r else "")
        r = get(urls[0] + "/some/page")
        check("SPA 주소 → index.html", bool(r and r.status_code == 200 and "시험 사이트 0" in r.text))
        prov.deploy(sites[0], 2, make(0, "두 번째 판"), exp)
        r0, r1 = get(urls[0] + "/"), get(urls[-1] + "/") if n > 1 else None
        check("다시 배포는 그 사이트만 바꿈", bool(r0 and "두 번째 판" in r0.text and (n == 1 or (r1 and f"시험 사이트 {n - 1}" in r1.text))))
        keys = [o["Key"] for o in c.list_objects_v2(Bucket=s.r2_bucket, Prefix=f"{sites[0]}/").get("Contents", [])]
        check("옛 판 파일 정리", not any("/v1/" in k for k in keys), f"{len(keys)}개 남음")
        prov.set_expiry(sites[0], 2, datetime.now(timezone.utc) - timedelta(minutes=1))
        r = get(urls[0] + "/")
        check("만료 시각이 지나면 410", bool(r and r.status_code == 410), str(r.status_code if r else ""))
        prov.delete(sites[0])
        r0 = get(urls[0] + "/")
        r1 = get(urls[-1] + "/") if n > 1 else None
        check("지운 사이트만 404", bool(r0 and r0.status_code == 404 and (n == 1 or (r1 and r1.status_code == 200))))
    except DeployError as e:
        check("배포", False, e.message)
    finally:
        for sid in sites:
            try:
                prov.delete(sid)
            except Exception:  # noqa: BLE001
                pass
    failed = [x for x in results if not x[1]]
    print(f"\n결과: {len(results) - len(failed)}/{len(results)} 통과 (시험 사이트는 지웠습니다)", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sites", type=int, default=2)
    sys.exit(main(ap.parse_args().sites))
