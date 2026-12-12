"""배포 제공자 어댑터(Deployment Provider Adapter).

공통 구조: 사이트마다 무작위 site_id 를 주소의 첫 칸으로 쓰고(<site_id>.<미리보기 도메인>), 파일은 site_id/v<판>/ 아래에 둔다.
새 판을 다 올린 뒤 site_id/_meta.json(현재 판·만료 시각)을 바꾸고 옛 판을 지운다 → 다시 배포하는 동안에도 사이트가 깨지지 않고,
다른 학생의 사이트와 저장 위치가 겹치지 않는다. 만료 시각이 지나면 미리보기 서버·Worker 가 410(만료) 화면을 낸다(삭제 작업 전에도).

- LocalProvider: 이 서버의 storage/previews 에 둔다. app.preview_server 가 별도 포트·도메인으로 내보낸다(개발·시험).
- CloudflareR2Provider: Cloudflare R2(S3 호환 API, boto3)에 올리고, deploy/preview-worker 의 Worker 가 와일드카드 주소로 내보낸다.
새 제공자는 DeployProvider 를 상속해 PROVIDERS 에 넣는다.
"""
from __future__ import annotations

import json
import mimetypes
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from ..config import get_settings

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("font/woff2", ".woff2")


def content_type(name: str) -> str:
    t = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if t.startswith("text/") or t in ("application/javascript", "application/json", "image/svg+xml", "application/manifest+json"):
        t += "; charset=utf-8"
    return t


class DeployError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.message = message
        self.retryable = retryable


class DeployProvider:
    id = ""
    label = ""

    def available(self) -> bool:
        raise NotImplementedError

    def url_for(self, site_id: str) -> str:
        return get_settings().preview_url_template.format(site=site_id)

    def deploy(self, site_id: str, version: int, staging: Path, expires_at: datetime) -> str:
        """동기 함수(백그라운드 스레드에서 실행). 공개 주소를 돌려준다."""
        raise NotImplementedError

    def set_expiry(self, site_id: str, version: int, expires_at: datetime) -> None:
        raise NotImplementedError

    def delete(self, site_id: str) -> None:
        raise NotImplementedError


def _meta(version: int, expires_at: datetime) -> bytes:
    return json.dumps({"version": version, "expires_at": expires_at.isoformat()}).encode()


class LocalProvider(DeployProvider):
    id = "local"
    label = "로컬 미리보기 서버(개발·시험용)"

    @property
    def root(self) -> Path:
        p = Path(get_settings().storage_dir) / "previews"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def available(self) -> bool:
        return True

    def deploy(self, site_id: str, version: int, staging: Path, expires_at: datetime) -> str:
        site = self.root / site_id
        target = site / f"v{version}"
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(staging, target)
        tmp = site / "_meta.json.tmp"
        tmp.write_bytes(_meta(version, expires_at))
        tmp.replace(site / "_meta.json")  # 판 바꾸기(원자적)
        for old in site.glob("v*"):
            if old.is_dir() and old.name != f"v{version}":
                shutil.rmtree(old, ignore_errors=True)
        return self.url_for(site_id)

    def set_expiry(self, site_id: str, version: int, expires_at: datetime) -> None:
        site = self.root / site_id
        if site.exists():
            (site / "_meta.json").write_bytes(_meta(version, expires_at))

    def delete(self, site_id: str) -> None:
        site = self.root / site_id
        if site.exists():
            shutil.rmtree(site)


class CloudflareR2Provider(DeployProvider):
    id = "cloudflare_r2"
    label = "Cloudflare R2 + Workers"

    def __init__(self) -> None:
        self._client = None

    def available(self) -> bool:
        s = get_settings()
        return bool(s.r2_account_id and s.r2_access_key_id and s.r2_secret_access_key and s.r2_bucket)

    def client(self):  # noqa: ANN201
        if self._client is None:
            import boto3

            s = get_settings()
            self._client = boto3.client(
                "s3",
                endpoint_url=f"https://{s.r2_account_id}.r2.cloudflarestorage.com",
                aws_access_key_id=s.r2_access_key_id,
                aws_secret_access_key=s.r2_secret_access_key,
                region_name="auto",
            )
        return self._client

    def _wrap(self, fn, *a, **kw):  # noqa: ANN001, ANN002, ANN003, ANN202
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return fn(*a, **kw)
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            raise DeployError(f"클라우드 저장소 오류({code})", retryable=code not in ("AccessDenied", "InvalidAccessKeyId", "NoSuchBucket")) from e
        except BotoCoreError as e:
            raise DeployError(f"클라우드 저장소에 연결하지 못했습니다({type(e).__name__})") from e

    def deploy(self, site_id: str, version: int, staging: Path, expires_at: datetime) -> str:
        bucket = get_settings().r2_bucket
        c = self.client()
        files = [p for p in staging.rglob("*") if p.is_file()]

        def put(p: Path) -> None:
            key = f"{site_id}/v{version}/{p.relative_to(staging).as_posix()}"
            cache = "no-cache" if p.suffix in (".html", ".htm") else "public, max-age=300"
            with open(p, "rb") as fh:
                self._wrap(c.put_object, Bucket=bucket, Key=key, Body=fh, ContentType=content_type(p.name), CacheControl=cache)

        with ThreadPoolExecutor(max_workers=8) as pool:
            for f in [pool.submit(put, p) for p in files]:
                f.result()
        self._wrap(c.put_object, Bucket=bucket, Key=f"{site_id}/_meta.json", Body=_meta(version, expires_at), ContentType="application/json")
        self._delete_prefix(f"{site_id}/", keep_prefix=f"{site_id}/v{version}/")
        return self.url_for(site_id)

    def set_expiry(self, site_id: str, version: int, expires_at: datetime) -> None:
        self._wrap(self.client().put_object, Bucket=get_settings().r2_bucket, Key=f"{site_id}/_meta.json", Body=_meta(version, expires_at), ContentType="application/json")

    def _delete_prefix(self, prefix: str, keep_prefix: str | None = None) -> None:
        bucket = get_settings().r2_bucket
        c = self.client()
        token = None
        while True:
            kw = {"Bucket": bucket, "Prefix": prefix, "MaxKeys": 1000}
            if token:
                kw["ContinuationToken"] = token
            page = self._wrap(c.list_objects_v2, **kw)
            keys = [o["Key"] for o in page.get("Contents", []) if not (keep_prefix and o["Key"].startswith(keep_prefix)) and not (keep_prefix and o["Key"].endswith("/_meta.json"))]
            if keys:
                self._wrap(c.delete_objects, Bucket=bucket, Delete={"Objects": [{"Key": k} for k in keys], "Quiet": True})
            if not page.get("IsTruncated"):
                break
            token = page.get("NextContinuationToken")

    def delete(self, site_id: str) -> None:
        self._delete_prefix(f"{site_id}/")


PROVIDERS: dict[str, DeployProvider] = {"local": LocalProvider(), "cloudflare_r2": CloudflareR2Provider()}


def current_provider() -> DeployProvider:
    return PROVIDERS.get(get_settings().deploy_provider) or PROVIDERS["local"]
