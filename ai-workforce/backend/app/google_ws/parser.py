"""Google Docs JSON(documents.get, includeTabsContent=true)에서 날짜별 요청 항목을 뽑는다.

문서 내용은 신뢰할 수 없는 업무 데이터다. 여기서는 구조만 읽고 아무것도 실행하지 않는다.

날짜 섹션을 찾는 두 가지 방식
1. 탭 제목이 날짜+요청이면 그 탭 전체가 섹션 (예: 탭 '12월5일 요청사항')
2. 탭 안의 제목 문단(TITLE·HEADING_n)이 날짜+요청이면 다음 같은/상위 제목 전까지가 섹션

섹션 안의 요청 항목
- '한눈에 보기'·'요약'·'요청 목록' 제목 바로 아래 글머리표들이 있으면 그것이 항목
- 없으면 섹션 안 글머리표 문단 전부가 항목(단 '[정한 것]' 같은 상세 아래 글머리표 구분을 위해,
  HEADING_2 가 있으면 HEADING_2 제목들이 항목이 된다)
- 둘 다 없으면 본문 문단 하나하나가 항목
- 덧붙인 요청: 정리된 본문 아래에 '출근해 요청사항'·'추가 요청' 같은 짧은 이름 줄을 쓰고 그 아래에 적은 문단들
  (글머리표가 없어도)은 각각 항목. 이름 줄의 서비스 이름('출근해')을 항목의 머리말로 쓴다.
위치 인덱스는 추측하지 않고 문서가 준 startIndex/endIndex 를 그대로 쓴다.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date

DATE_PATTERNS = [
    re.compile(r"(?:(?P<y>\d{4})\s*년\s*)?(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일"),
    re.compile(r"(?:(?P<y>\d{4})[./-])?(?P<m>\d{1,2})\s*[./]\s*(?P<d>\d{1,2})(?!\d)"),
]
REQUEST_WORD = re.compile(r"요청|수정\s*요청|지시")
SUMMARY_HEADING = re.compile(r"한눈에\s*보기|요약|요청\s*목록")
# 덧붙인 요청 묶음의 이름 줄: '출근해 요청사항', '[우동직] 추가 요청:', '추가 요청사항' (짧고 '요청'으로 끝남)
# '로그인 화면 수정 요청' 같은 요청 문장과 헷갈리지 않게 '요청사항'·'추가 요청'·'요청:' 꼴만 이름 줄로 본다.
EXTRA_LABEL = re.compile(r"^\s*\[?(?P<svc>[^\[\]\n]{0,20}?)\]?\s*"
                         r"(?:추가\s*요청(?:\s*사항)?|요청\s*사항|요청\s*[:：])\s*[:：]?\s*$")
# 사람이 문서에 직접 남기는 '끝냄' 표시. 취소선 대신 요청 끝에 '→ 처리함(12/5 운영 반영)' 처럼 붙인다.
# 화살표 뒤에 처리·완료·반영 낱말이 올 때만 본다(요청 문장 안의 '→' 설명과 헷갈리지 않게).
DONE_MARK = re.compile(r"\s*(?:→|->|=>)\s*(?:처리\s*(?:함|했음|완료|됨)|완료(?:함|됨)?|반영\s*(?:함|완료|됨))[^→]*$")


def split_done_mark(text: str) -> tuple[str, str]:
    """'요청 → 처리함(12/5)' → ('요청', '→ 처리함(12/5)'). 표시가 없으면 (원문, '')."""
    m = DONE_MARK.search(text)
    if not m or not text[:m.start()].strip():
        return text, ""
    return text[:m.start()].rstrip(), text[m.start():].strip()
HEADING_LEVEL = {"TITLE": 0, "HEADING_1": 1, "HEADING_2": 2, "HEADING_3": 3, "HEADING_4": 4,
                 "HEADING_5": 5, "HEADING_6": 6}


@dataclass
class Para:
    start: int
    end: int
    text: str             # 끝 줄바꿈 뺀 글
    style: str
    bullet: bool
    struck: bool          # 글자 전체가 취소선인지
    text_start: int       # 첫 글자 위치(글머리표 문단도 문단 start 와 같다)


@dataclass
class RequestItem:
    doc_id: str
    tab_id: str
    tab_title: str
    section_date: str
    section_title: str
    item_index: int
    text: str
    start_index: int       # 취소선 범위 시작
    end_index: int         # 취소선 범위 끝(줄바꿈 제외)
    already_struck: bool
    detail: str = ""
    done_mark: str = ""     # 요청 끝의 사람이 남긴 끝냄 표시(있으면 이미 처리된 요청)
    detail_match: str = ""  # order|heading|none|extra
    label: str = ""         # 덧붙인 요청 묶음의 서비스 이름(예 '출근해'). 프로젝트 맞추기에 쓴다
    fingerprint: str = ""
    text_norm: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Section:
    tab_id: str
    tab_title: str
    date: str
    title: str
    items: list[RequestItem] = field(default_factory=list)
    body_text: str = ""
    # 섹션의 글 있는 문단 전부(지난번과 달라진 줄을 찾는 데 쓴다): {"text","start","end","struck"}
    lines: list[dict] = field(default_factory=list)


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t


def fingerprint(doc_id: str, tab_id: str, section_date: str, text: str) -> str:
    raw = f"{doc_id}|{tab_id}|{section_date}|{normalize(text)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def parse_date(text: str, default_year: int) -> str | None:
    if not REQUEST_WORD.search(text):
        return None
    for pat in DATE_PATTERNS:
        m = pat.search(text)
        if m:
            y = int(m.group("y")) if m.group("y") else default_year
            try:
                return date(y, int(m.group("m")), int(m.group("d"))).isoformat()
            except ValueError:
                continue
    return None


def _paragraphs(content: list) -> list[Para]:
    out: list[Para] = []
    for el in content:
        p = el.get("paragraph")
        if not p:
            continue  # 표·목차는 요청 항목으로 보지 않는다
        runs = [r for r in p.get("elements", []) if "textRun" in r]
        text = "".join(r["textRun"].get("content", "") for r in runs)
        visible = [r for r in runs if r["textRun"].get("content", "").strip()]
        struck = bool(visible) and all(r["textRun"].get("textStyle", {}).get("strikethrough") for r in visible)
        out.append(Para(start=el["startIndex"], end=el["endIndex"], text=text.rstrip("\n"),
                        style=p.get("paragraphStyle", {}).get("namedStyleType", "NORMAL_TEXT"),
                        bullet="bullet" in p, struck=struck,
                        text_start=runs[0].get("startIndex", el["startIndex"]) if runs else el["startIndex"]))
    return out


def _iter_tabs(tabs: list):
    for t in tabs:
        yield t
        yield from _iter_tabs(t.get("childTabs", []))


def _year_hint(doc: dict, fallback: int) -> int:
    m = re.search(r"(20\d{2})\s*년", doc.get("title", ""))
    return int(m.group(1)) if m else fallback


def _bigrams(text: str) -> set[str]:
    t = re.sub(r"[^\w가-힣]", "", normalize(re.sub(r"^\[[^\]]*\]", "", text.strip())))
    return {t[i:i + 2] for i in range(len(t) - 1)}


def match_details(items: list[str], chunks: list[str], threshold: float = 0.3) -> dict[int, str]:
    """항목 글자 2-gram 이 상세 절에 얼마나 들어 있는지로 점수를 매겨 1:1 로 짝짓는다.
    점수가 threshold 보다 낮으면 짝짓지 않는다(틀린 상세를 붙이느니 비워 둔다)."""
    scores = []
    for i, it in enumerate(items):
        a = _bigrams(it)
        if not a:
            continue
        for j, ch in enumerate(chunks):
            b = _bigrams(ch)
            scores.append((len(a & b) / len(a), i, j))
    scores.sort(reverse=True)
    used_i, used_j, out = set(), set(), {}
    for sc, i, j in scores:
        if sc < threshold or i in used_i or j in used_j:
            continue
        used_i.add(i)
        used_j.add(j)
        out[i] = chunks[j]
    return out


def _level(p: Para) -> int | None:
    return HEADING_LEVEL.get(p.style)


def _extra_blocks(paras: list[Para]) -> tuple[list[Para], list[tuple[Para, str, str]]]:
    """덧붙인 요청 묶음을 떼어 낸다 → (나머지 문단, [(항목 문단, 서비스 이름, 이름 줄)])."""
    rest: list[Para] = []
    extra: list[tuple[Para, str, str]] = []
    label: Para | None = None
    for p in paras:
        m = EXTRA_LABEL.match(p.text) if p.text.strip() and not p.bullet and len(p.text.strip()) <= 30 else None
        if m and not SUMMARY_HEADING.search(p.text):
            label = p
            continue
        if label is not None and _level(p) is not None:
            label = None            # 다음 제목에서 묶음 끝
        if label is None:
            rest.append(p)
            continue
        t = p.text.strip()
        if t and not t.startswith(("✔", "✓", "※")):
            svc = (EXTRA_LABEL.match(label.text).group("svc") or "").strip(" ·-")
            extra.append((p, svc, label.text.strip()))
    return rest, extra


def _items_from(paras: list[Para]) -> tuple[list[Para], dict[int, str], str, dict[int, str]]:
    """섹션 문단 → (항목 문단, 항목별 상세, 상세 매칭 방식, 항목별 서비스 이름)."""
    paras, extra = _extra_blocks(paras)
    items, details, how = _main_items(paras)
    labels: dict[int, str] = {}
    for p, svc, title in extra:
        k = len(items)
        items.append(p)
        details[k] = f"(문서의 '{title}' 아래 덧붙인 요청)"
        labels[k] = svc
    return items, details, how, labels


def _main_items(paras: list[Para]) -> tuple[list[Para], dict[int, str], str]:
    # 1) 요약 제목 아래 글머리표
    for i, p in enumerate(paras):
        if _level(p) is not None and SUMMARY_HEADING.search(p.text):
            bullets = []
            for q in paras[i + 1:]:
                if q.bullet and q.text.strip():
                    bullets.append(q)
                elif bullets and (not q.text.strip() or not q.bullet):
                    break
                elif _level(q) is not None:
                    break
            if bullets:
                # 상세: 요약 뒤 HEADING_2 절과 글자 유사도로 1:1 짝짓는다.
                # 요약 순서와 상세 순서가 다른 문서가 실제로 있어서 순서로 짝짓지 않는다.
                rest = paras[paras.index(bullets[-1]) + 1:]
                h2 = [j for j, q in enumerate(rest) if _level(q) == 2]
                chunks = []
                for k, j in enumerate(h2):
                    stop = h2[k + 1] if k + 1 < len(h2) else len(rest)
                    chunks.append("\n".join(x.text for x in rest[j:stop] if x.text.strip()))
                details = match_details([b.text for b in bullets], chunks)
                return bullets, details, ("similarity" if details else "none")
    # 2) HEADING_2 제목들
    h2 = [i for i, p in enumerate(paras) if _level(p) == 2 and p.text.strip()]
    if h2:
        items, details = [], {}
        for k, i in enumerate(h2):
            stop = h2[k + 1] if k + 1 < len(h2) else len(paras)
            items.append(paras[i])
            details[k] = "\n".join(x.text for x in paras[i + 1:stop] if x.text.strip())
        return items, details, "heading"
    # 3) 글머리표
    bullets = [p for p in paras if p.bullet and p.text.strip()]
    if bullets:
        return bullets, {}, "none"
    # 4) 본문 문단
    return [p for p in paras if _level(p) is None and p.text.strip()], {}, "none"


def parse_document(doc: dict, *, today: date | None = None, heading_regex: str | None = None) -> list[Section]:
    today = today or date.today()
    doc_id = doc.get("documentId", "")
    year = _year_hint(doc, today.year)
    custom = re.compile(heading_regex) if heading_regex else None
    sections: list[Section] = []
    for tab in _iter_tabs(doc.get("tabs", [])):
        props = tab.get("tabProperties", {})
        tab_id, tab_title = props.get("tabId", ""), props.get("title", "")
        body = tab.get("documentTab", {}).get("body", {}).get("content", [])
        paras = _paragraphs(body)
        tab_year = year
        for p in paras[:3]:
            m = re.search(r"(20\d{2})\s*년", p.text)
            if m:
                tab_year = int(m.group(1))
                break
        found: list[tuple[str, str, list[Para]]] = []
        d = parse_date(tab_title, tab_year)
        if d and (custom is None or custom.search(tab_title)):
            found.append((d, tab_title, paras))
        else:
            for i, p in enumerate(paras):
                lv = _level(p)
                if lv is None:
                    continue
                hd = parse_date(p.text, tab_year)
                if not hd or (custom and not custom.search(p.text)):
                    continue
                stop = len(paras)
                for j in range(i + 1, len(paras)):
                    lv2 = _level(paras[j])
                    if lv2 is not None and lv2 <= lv:
                        stop = j
                        break
                found.append((hd, p.text, paras[i + 1:stop]))
        for sd, title, sp in found:
            sec = Section(tab_id=tab_id, tab_title=tab_title, date=sd, title=title,
                          body_text="\n".join(x.text for x in sp if x.text.strip()))
            for x in sp:
                t = x.text.strip()
                if t:
                    st = x.text_start + utf16_len(x.text[:len(x.text) - len(x.text.lstrip())])
                    sec.lines.append({"text": t, "start": st, "end": st + utf16_len(t), "struck": x.struck})
            items, details, how, labels = _items_from(sp)
            for k, p in enumerate(items):
                # 끝냄 표시는 요청 글에서 떼어 둔다: 지문(fingerprint)·취소선 범위가 표시 유무로 바뀌지 않게
                text, mark = split_done_mark(p.text.strip())
                lead = utf16_len(p.text[:len(p.text) - len(p.text.lstrip())])
                start = p.text_start + lead
                it = RequestItem(doc_id=doc_id, tab_id=tab_id, tab_title=tab_title, section_date=sd,
                                 section_title=title, item_index=k, text=text,
                                 start_index=start, end_index=start + utf16_len(text),
                                 already_struck=p.struck, detail=details.get(k, ""), detail_match=how,
                                 done_mark=mark, label=labels.get(k, ""))
                if k in labels:
                    it.detail_match = "extra"
                it.text_norm = normalize(text)
                it.fingerprint = fingerprint(doc_id, tab_id, sd, text)
                sec.items.append(it)
            sections.append(sec)
    return sections


def utf16_len(s: str) -> int:
    """Docs 인덱스는 UTF-16 코드 단위다. 한글(BMP)은 1, 이모지 등은 2."""
    return len(s.encode("utf-16-le")) // 2


def text_at(doc: dict, tab_id: str, start: int, end: int) -> str:
    """문서의 [start,end) 범위 글을 다시 읽어 확인용으로 돌려준다."""
    for tab in _iter_tabs(doc.get("tabs", [])):
        if tab.get("tabProperties", {}).get("tabId") != tab_id:
            continue
        out = []
        for el in tab.get("documentTab", {}).get("body", {}).get("content", []):
            for r in el.get("paragraph", {}).get("elements", []):
                tr = r.get("textRun")
                if not tr:
                    continue
                rs = r["startIndex"]
                content = tr.get("content", "")
                # 런 안을 UTF-16 단위로 자른다
                u = content.encode("utf-16-le")
                lo, hi = max(start, rs), min(end, r["endIndex"])
                if lo < hi:
                    out.append(u[(lo - rs) * 2:(hi - rs) * 2].decode("utf-16-le"))
        return "".join(out)
    return ""
