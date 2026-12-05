"""시험 환경: 임시 데이터 폴더·DB. 실제 Claude 호출 대신 runner.proc_factory 만 가짜로 바꾼다
(stream-json 줄을 돌려주는 가짜 프로세스). 파싱·DB·이벤트·git·QA 명령은 진짜로 돈다."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="aiw-test-"))
os.environ["AIW_DATA_DIR"] = str(_TMP / "data")
os.environ["AIW_DB_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["AIW_PROJECTS_FILE"] = str(_TMP / "projects.yaml")

from app import config, db, models as M, registry, runner  # noqa: E402
from app.core import put_setting, DEFAULT_SETTINGS  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    db.Base.metadata.drop_all(db.engine)
    db.Base.metadata.create_all(db.engine)
    registry.sync_agents()
    monkeypatch.setattr(runner, "cli_status", lambda force=False: {"ready": True, "installed": True, "detail": "test"})
    monkeypatch.setattr(runner, "claude_bin", lambda: "claude")
    (config.DATA / "pipeline.lock").unlink(missing_ok=True)
    yield


def stream(text_result: str, *, is_error: bool = False, tools: list[dict] | None = None, cost: float = 0.001) -> list[str]:
    lines = [json.dumps({"type": "system", "subtype": "init", "session_id": "sess-test", "model": "test-model"})]
    for t in tools or []:
        lines.append(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": t["name"], "input": t.get("input", {})}]}}))
    lines.append(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text_result}]}}))
    lines.append(json.dumps({"type": "result", "subtype": "success", "is_error": is_error, "result": text_result,
                             "total_cost_usd": cost, "usage": {"input_tokens": 10, "output_tokens": 5}}))
    return lines


def block(d: dict) -> str:
    return "결과입니다.\n```json\n" + json.dumps(d, ensure_ascii=False) + "\n```"


class FakeProc:
    """script(agent_id, prompt, cwd, cmd) -> list[str] stream 줄. 부작용(파일 쓰기)도 script 안에서."""
    calls: list[dict] = []

    def __init__(self, script):
        self.script = script

    def __call__(self, cmd, cwd, stdin_text):
        agent = cmd[cmd.index("--agent") + 1]
        FakeProc.calls.append({"agent": agent, "prompt": stdin_text, "cwd": cwd, "cmd": cmd})
        self._lines = self.script(agent, stdin_text, cwd, cmd)
        self.pid = 4242
        return self

    def lines(self):
        yield from self._lines

    def alive(self):
        return False

    def kill(self):
        pass

    def wait(self):
        return 0, ""


@pytest.fixture
def fake(monkeypatch):
    FakeProc.calls = []

    def install(script):
        monkeypatch.setattr(runner, "proc_factory", FakeProc(script))
        return FakeProc.calls
    return install


@pytest.fixture
def toggles_on():
    t = dict(DEFAULT_SETTINGS["toggles"])
    for k in t:
        t[k] = k != "auto_deploy"
    put_setting("toggles", t)
    return t


@pytest.fixture
def git_project(tmp_path):
    """임시 git 저장소 + 등록된 프로젝트(출근해 별칭)."""
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "t")
    run("add", "-A")
    run("commit", "-m", "init")
    config.PROJECTS_FILE.write_text(f"""projects:
  - id: chulgeun
    name: 출근해
    aliases: [출근해]
    path: {repo.as_posix()}
    default_branch: main
    commands:
      test: python -c "import pathlib,sys; sys.exit(0 if pathlib.Path('app/feature.py').exists() else 1)"
    allowed_paths: ["app/*"]
    forbidden_paths: [".env"]
""", encoding="utf-8")
    registry.load_projects()
    yield repo
    config.PROJECTS_FILE.unlink(missing_ok=True)
    shutil.rmtree(config.WORKTREES, ignore_errors=True)


def make_doc(items: list[str], *, details: list[tuple[str, list[str]]] | None = None, tab_title="12월5일 요청사항",
             struck: set[int] | None = None, revision="rev1", doc_id="DOC1",
             extra: list[tuple[str, list[str]]] | None = None, tail: list[str] | None = None) -> dict:
    """실제 문서와 같은 모양: 탭 제목이 날짜, '한눈에 보기' 아래 글머리표, 그 뒤 H2 상세."""
    content, idx = [], 1

    def para(text, style="NORMAL_TEXT", bullet=False, strike=False):
        nonlocal idx
        t = text + "\n"
        n = len(t.encode("utf-16-le")) // 2
        p = {"elements": [{"startIndex": idx, "endIndex": idx + n,
                           "textRun": {"content": t, "textStyle": {"strikethrough": True} if strike else {}}}],
             "paragraphStyle": {"namedStyleType": style}}
        if bullet:
            p["bullet"] = {"listId": "l1"}
        content.append({"startIndex": idx, "endIndex": idx + n, "paragraph": p})
        idx += n

    para("12/5 수정 요청 정리", "HEADING_1")
    para("2026년 12월 5일 · 보내는 사람 테스트")
    para("한눈에 보기", "HEADING_3")
    for i, it in enumerate(items):
        para(it, bullet=True, strike=i in (struck or set()))
    para("")
    for h, body in details or []:
        para(h, "HEADING_2")
        for b in body:
            para(b)
    for ln in tail or []:              # 이름 줄 없이 아무렇게나 덧붙인 문단
        para(ln)
    for label, lines in extra or []:   # 정리된 본문 아래 사람이 덧붙인 요청(글머리표 없음)
        para("")
        para(label)
        for ln in lines:
            para(ln)
    return {"documentId": doc_id, "title": "업무 문서", "revisionId": revision,
            "tabs": [{"tabProperties": {"tabId": "t.main", "title": "업무처리 확인탭"},
                      "documentTab": {"body": {"content": [{"startIndex": 1, "endIndex": 10, "paragraph": {
                          "elements": [{"startIndex": 1, "endIndex": 10, "textRun": {"content": "11월 작업 요청 정리\n"}}],
                          "paragraphStyle": {"namedStyleType": "HEADING_1"}}}]}}},
                     {"tabProperties": {"tabId": "t.req", "title": tab_title},
                      "documentTab": {"body": {"content": content}}}]}


class FakeGoogle:
    """Docs/Drive 가짜. 취소선 범위·revision 을 진짜처럼 검사한다."""

    def __init__(self, doc: dict, conflict_once: bool = False):
        self.doc = doc
        self.comments: list[dict] = []
        self.replies: list[dict] = []
        self.strikes: list[tuple] = []
        self.conflict_once = conflict_once
        self.gets = 0

    def get_document(self, doc_id):
        self.gets += 1
        return json.loads(json.dumps(self.doc))

    def strike(self, doc_id, tab_id, start, end, revision_id):
        from app.google_ws.client import RevisionConflict
        if self.conflict_once:
            self.conflict_once = False
            # 그 사이 다른 사람이 앞에 글을 넣은 것처럼: 모든 인덱스가 3 밀림, revision 바뀜
            self._shift(3)
            self.doc["revisionId"] = "rev-after-other-edit"
            raise RevisionConflict("required revision mismatch")
        assert revision_id == self.doc["revisionId"]
        self.strikes.append((tab_id, start, end))
        for tab in self.doc["tabs"]:
            if tab["tabProperties"]["tabId"] != tab_id:
                continue
            for el in tab["documentTab"]["body"]["content"]:
                for r in el.get("paragraph", {}).get("elements", []):
                    if r["startIndex"] >= start and r["endIndex"] <= end + 1:
                        r["textRun"].setdefault("textStyle", {})["strikethrough"] = True
        self.doc["revisionId"] = self.doc["revisionId"] + "+"
        return {"writeControl": {"requiredRevisionId": self.doc["revisionId"]}}

    def _shift(self, n):
        for tab in self.doc["tabs"]:
            for el in tab["documentTab"]["body"]["content"]:
                el["startIndex"] += n
                el["endIndex"] += n
                for r in el.get("paragraph", {}).get("elements", []):
                    r["startIndex"] += n
                    r["endIndex"] += n

    def create_comment(self, doc_id, content):
        c = {"id": f"c{len(self.comments) + 1}", "content": content}
        self.comments.append(c)
        return c

    def reply_comment(self, doc_id, comment_id, content):
        self.replies.append({"comment_id": comment_id, "content": content})
        return {"id": f"r{len(self.replies)}"}
