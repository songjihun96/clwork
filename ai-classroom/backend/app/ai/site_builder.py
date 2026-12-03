"""채팅으로 사이트 만들기: 학생이 말로 부탁하면 AI 가 정적 웹사이트 파일(HTML·CSS·JS)을 쓰고, 서버가 프로젝트에 저장한다.

- AI 는 바꾼 파일만 <file path="…">전체 내용</file> 로 쓴다. 지울 파일은 <delete path="…"/>.
- 요청마다 지금 파일 전체를 마지막 학생 메시지 앞에 붙여 보낸다(대화 기록에는 파일 내용을 남기지 않음 → 입력 토큰 절약).
- 대화 기록(ai_messages)에는 파일 본문 대신 '파일 저장: index.html' 같은 짧은 표시만 남긴다.
- 학생 PC 나 서버에서 아무것도 실행하지 않는다. 미리보기는 학생 브라우저의 sandbox iframe, 공개는 기존 임시 배포를 쓴다.
"""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field

from .safety import SYSTEM_PROMPT

SITE_MAX_FILES = 20
SITE_MAX_FILE_CHARS = 200_000
SITE_MAX_TOTAL_CHARS = 600_000
SITE_EXTS = {".html", ".htm", ".css", ".js", ".mjs", ".json", ".svg", ".txt", ".md"}
_PATH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*(/[A-Za-z0-9][A-Za-z0-9_\-]*)*\.[A-Za-z0-9]+$")

FILE_RE = re.compile(r'<file\s+path="([^"\n]{1,120})"\s*>\n?(.*?)</file>', re.S)
DELETE_RE = re.compile(r'<delete\s+path="([^"\n]{1,120})"\s*/?>')
OPEN_RE = re.compile(r'<file\s+path="([^"\n]{1,120})"\s*>')
FENCE_RE = re.compile(r"^\s*```[A-Za-z0-9_+-]*\n(.*?)\n?```\s*$", re.S)

# 기본 지침 중 '통째로 대신 써 주지 말라'는 줄은 사이트 만들기와 맞지 않아 뺀다(나머지 안전 규칙은 그대로).
_BASE = "\n".join(line for line in SYSTEM_PROMPT.split("\n") if "통째로" not in line)

SITE_RULES = """
[사이트 만들기 모드]
이 대화에서는 학생과 함께 웹사이트를 실제로 만듭니다. 학생이 만들거나 바꿔 달라고 하면 파일을 직접 써 주세요.

파일 쓰는 방법(반드시 지키기):
- 파일을 만들거나 바꿀 때는 그 파일의 '전체 내용'을 아래 형식으로 씁니다. 일부만 쓰거나 "…생략…" 하지 않습니다.
  <file path="index.html">
  (파일 전체 내용)
  </file>
- 바뀌지 않은 파일은 다시 쓰지 않습니다. 지울 파일은 <delete path="파일이름"/> 한 줄로 씁니다.
- 파일 내용을 ``` 코드 블록으로 감싸지 않습니다. 파일이 아닌 설명에 넣는 짧은 코드 예시만 코드 블록을 씁니다.
- 첫 화면은 index.html 입니다. 파일 이름은 영어 소문자·숫자·-·_ 와 .html .css .js .json .svg .txt 만 씁니다(예: style.css, script.js, pages/about.html).
- 파일은 20개 이하로, 작고 읽기 쉽게 만듭니다. HTML 에서 CSS·JS 는 상대 경로로 연결합니다(<link rel="stylesheet" href="style.css">, <script src="script.js"></script>).

만들 수 있는 것:
- 순수 HTML·CSS·JavaScript 정적 사이트만. npm·React 빌드·서버·데이터베이스·로그인 기능은 만들 수 없습니다. 필요하면 브라우저 localStorage 로 대신하고 그 한계를 알려 주세요.
- 이미지 파일은 만들 수 없습니다. 이모지·CSS 도형·SVG 파일로 꾸밉니다. 외부 사이트의 이미지·글꼴·라이브러리는 쓰지 않습니다.
- API 키·비밀번호·실제 개인정보(이름·전화·주소)는 넣지 않습니다. 예시가 필요하면 가짜 값임을 알 수 있게 씁니다.
- 휴대폰에서도 보기 좋게(반응형) 만들고, 글은 한국어로 씁니다.

답하는 방식:
- 파일 앞에 무엇을 만들거나 바꿀지 한두 문장으로 말합니다.
- 파일 뒤에 무엇이 바뀌었는지와, 학생이 다음에 해 볼 만한 것 한두 가지를 짧게 제안합니다.
- 학생이 코드를 궁금해하면 그 부분을 쉽게 설명합니다. 질문만 하면 파일을 쓰지 않고 답만 합니다.
- 요청이 애매하면 먼저 간단히 되묻습니다. 사이트에 넣으면 안 되는 내용(위 안전 규칙)은 정중히 거절합니다.
"""


def build_site_system_prompt(teacher_instructions: str | None) -> str:
    out = _BASE + "\n" + SITE_RULES
    if teacher_instructions and teacher_instructions.strip():
        out += "\n[담당 선생님의 수업 지침]\n" + teacher_instructions.strip()[:2000]
    return out


def safe_site_path(path: str) -> str | None:
    p = (path or "").strip()
    if p.startswith("./"):
        p = p[2:]
    if len(p) > 120 or not _PATH_RE.match(p) or ".." in p:
        return None
    if posixpath.splitext(p)[1].lower() not in SITE_EXTS:
        return None
    return p


def files_block(files: dict[str, str]) -> str:
    if not files:
        return "[지금 사이트 파일]\n아직 파일이 없습니다(새로 만드는 중).\n"
    parts = ["[지금 사이트 파일] (이 내용이 최신입니다. 바꿀 파일만 전체 내용으로 다시 쓰세요)"]
    for path in sorted(files):
        parts.append(f'<file path="{path}">\n{files[path]}\n</file>')
    return "\n".join(parts) + "\n"


def request_text(files: dict[str, str], student_text: str) -> str:
    """AI 에게 보내는 마지막 학생 메시지(지금 파일 + 학생 요청). 대화 기록에는 학생 요청만 저장한다."""
    return files_block(files) + "\n[학생 요청]\n" + student_text


def _clean_content(body: str) -> str:
    m = FENCE_RE.match(body)
    if m:  # 지침을 어기고 코드 블록으로 감싼 경우 벗긴다
        body = m.group(1)
    return body.rstrip("\n") + "\n"


@dataclass
class SiteChanges:
    written: dict[str, str] = field(default_factory=dict)
    deleted: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unfinished: list[str] = field(default_factory=list)  # 답이 끊겨 끝나지 않은 파일

    @property
    def any(self) -> bool:
        return bool(self.written or self.deleted)


def parse_answer(answer: str) -> SiteChanges:
    ch = SiteChanges()
    for m in FILE_RE.finditer(answer):
        path = safe_site_path(m.group(1))
        if not path:
            ch.errors.append(f"'{m.group(1)[:60]}' 은(는) 쓸 수 없는 파일 이름이라 저장하지 않았어요.")
            continue
        ch.written[path] = _clean_content(m.group(2))
    for m in DELETE_RE.finditer(answer):
        path = safe_site_path(m.group(1))
        if path and path not in ch.written:
            ch.deleted.append(path)
    # 닫히지 않은 마지막 파일(답이 끊김)
    tail_start = 0
    for m in FILE_RE.finditer(answer):
        tail_start = m.end()
    tail = OPEN_RE.search(answer, tail_start)
    if tail:
        ch.unfinished.append(tail.group(1)[:60])
    return ch


def compact_answer(answer: str) -> str:
    """대화 기록·화면용: 파일 본문을 '파일 저장: x' 표시로 바꾼다."""
    out = FILE_RE.sub(lambda m: f"\n\n> 파일 저장: `{m.group(1)}`\n\n", answer)
    out = DELETE_RE.sub(lambda m: f"\n\n> 파일 삭제: `{m.group(1)}`\n\n", out)
    tail = OPEN_RE.search(out)
    if tail:
        out = out[: tail.start()] + f"\n\n> 답이 끊겨 `{tail.group(1)}` 은(는) 저장하지 못했어요.\n"
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def apply_changes(files: dict[str, str] | None, ch: SiteChanges) -> tuple[dict[str, str], list[str]]:
    """현재 파일에 바뀐 내용을 합친다. 한도를 넘는 파일은 저장하지 않고 이유를 돌려준다."""
    out = dict(files or {})
    errors = list(ch.errors)
    for path in ch.deleted:
        out.pop(path, None)
    for path, body in ch.written.items():
        if len(body) > SITE_MAX_FILE_CHARS:
            errors.append(f"{path} 이(가) 너무 길어 저장하지 않았어요.")
            continue
        if path not in out and len(out) >= SITE_MAX_FILES:
            errors.append(f"파일은 {SITE_MAX_FILES}개까지라 {path} 은(는) 저장하지 않았어요.")
            continue
        prev = out.get(path)
        out[path] = body
        if sum(len(v) for v in out.values()) > SITE_MAX_TOTAL_CHARS:
            if prev is None:
                out.pop(path)
            else:
                out[path] = prev
            errors.append(f"사이트 전체가 너무 커져 {path} 은(는) 저장하지 않았어요.")
    return out, errors
