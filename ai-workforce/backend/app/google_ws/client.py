"""Google Docs/Drive 커넥터.

- OAuth 2.0(설치형 앱 흐름). 사용자가 브라우저에서 직접 승인한다.
- 토큰·클라이언트 비밀은 data/secrets 아래 파일에만 두고 로그에 쓰지 않는다.
- 쓰기 전에는 항상 문서를 다시 읽고(revision), 대상 범위의 글이 기대한 요청 문장과 같은지 확인한다.
- 댓글은 Drive API comments.create. Docs 편집기에서 특정 문장에 고정(anchor)되는 댓글은
  API 로 만들 수 없으므로(만들어도 편집기에 고정 표시되지 않음) 문서 전체 댓글로 남기고
  anchored=False 로 기록한다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .. import config


class GoogleAuthError(RuntimeError):
    pass


class RevisionConflict(RuntimeError):
    pass


def auth_status() -> dict:
    st = {"client_secret": config.GOOGLE_CLIENT_SECRET_FILE.exists(),
          "token": config.GOOGLE_TOKEN_FILE.exists(), "valid": False, "scopes": [], "detail": ""}
    if not st["client_secret"]:
        st["detail"] = f"OAuth 클라이언트 파일이 없습니다: {config.GOOGLE_CLIENT_SECRET_FILE.name} (docs/GOOGLE_OAUTH_SETUP.md)"
        return st
    if not st["token"]:
        st["detail"] = "아직 승인하지 않았습니다. `python -m app.cli auth-google` 을 실행하세요."
        return st
    try:
        creds = _load_creds(refresh=True)
        st["valid"] = bool(creds and creds.valid)
        st["scopes"] = list(creds.scopes or []) if creds else []
        missing = [s for s in config.GOOGLE_SCOPES if s not in st["scopes"]]
        st["detail"] = "정상" if st["valid"] and not missing else f"권한 부족: {missing}"
        st["valid"] = st["valid"] and not missing
    except Exception as e:  # noqa: BLE001
        st["detail"] = f"토큰 확인 실패: {type(e).__name__}"
    return st


def _load_creds(refresh: bool = True):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    if not config.GOOGLE_TOKEN_FILE.exists():
        return None
    creds = Credentials.from_authorized_user_file(str(config.GOOGLE_TOKEN_FILE), config.GOOGLE_SCOPES)
    if refresh and creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        _save_creds(creds)
    return creds


def _save_creds(creds) -> None:
    p = config.GOOGLE_TOKEN_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(creds.to_json(), encoding="utf-8")


def run_oauth_flow(port: int = 0) -> dict:
    """로컬 브라우저로 동의 화면을 연다. 사용자가 직접 승인해야 한다."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    if not config.GOOGLE_CLIENT_SECRET_FILE.exists():
        raise GoogleAuthError(f"{config.GOOGLE_CLIENT_SECRET_FILE} 가 없습니다")
    flow = InstalledAppFlow.from_client_secrets_file(str(config.GOOGLE_CLIENT_SECRET_FILE), config.GOOGLE_SCOPES)
    creds = flow.run_local_server(port=port, prompt="consent", access_type="offline")
    _save_creds(creds)
    return auth_status()


@dataclass
class GoogleClient:
    creds: object

    @classmethod
    def from_saved(cls) -> "GoogleClient":
        creds = _load_creds()
        if not creds or not creds.valid:
            raise GoogleAuthError("Google 인증이 없거나 만료되었습니다(auth-google 실행 필요)")
        return cls(creds)

    def _docs(self):
        from googleapiclient.discovery import build
        return build("docs", "v1", credentials=self.creds, cache_discovery=False)

    def _drive(self):
        from googleapiclient.discovery import build
        return build("drive", "v3", credentials=self.creds, cache_discovery=False)

    # ---------------- 읽기
    def get_document(self, doc_id: str) -> dict:
        return self._docs().documents().get(documentId=doc_id, includeTabsContent=True).execute()

    # ---------------- 취소선
    def strike(self, doc_id: str, tab_id: str, start: int, end: int, revision_id: str) -> dict:
        """requiredRevisionId 로 그 사이 누가 고쳤으면 실패하게 한다(RevisionConflict)."""
        from googleapiclient.errors import HttpError
        body = {
            "requests": [{"updateTextStyle": {
                "range": {"startIndex": start, "endIndex": end, "tabId": tab_id},
                "textStyle": {"strikethrough": True}, "fields": "strikethrough"}}],
            "writeControl": {"requiredRevisionId": revision_id},
        }
        try:
            return self._docs().documents().batchUpdate(documentId=doc_id, body=body).execute()
        except HttpError as e:
            if e.resp.status == 400 and "revision" in str(e).lower():
                raise RevisionConflict(str(e)) from e
            raise

    # ---------------- 댓글
    def create_comment(self, doc_id: str, content: str) -> dict:
        return self._drive().comments().create(
            fileId=doc_id, body={"content": content},
            fields="id,content,createdTime,anchor,quotedFileContent").execute()

    def reply_comment(self, doc_id: str, comment_id: str, content: str) -> dict:
        return self._drive().replies().create(
            fileId=doc_id, commentId=comment_id, body={"content": content},
            fields="id,content,createdTime").execute()

    def list_comments(self, doc_id: str) -> list[dict]:
        out, token = [], None
        while True:
            r = self._drive().comments().list(fileId=doc_id, pageToken=token, pageSize=100,
                                              fields="nextPageToken,comments(id,content,resolved,deleted)").execute()
            out += r.get("comments", [])
            token = r.get("nextPageToken")
            if not token:
                return out


def load_document_json(path: Path) -> dict:
    """documents.get 결과를 저장한 JSON 파일(또는 {content:{...}} 로 감싼 것)을 읽는다. dry-run·시험용."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return d.get("content", d)
