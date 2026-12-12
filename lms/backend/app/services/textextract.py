"""강의 자료에서 글자만 뽑는다(AI 검색·요약용).

지원: PDF, DOCX, PPTX, XLSX, HWPX, TXT/CSV/MD.
HWP(옛 한글 바이너리)는 형식이 복잡해 글자를 뽑지 않는다 — 검색에서 빠질 뿐 업로드·다운로드는 된다.
"""

import io
import re
import zipfile
from typing import Optional

from .storage import ext_of

MAX_CHARS = 200_000


def _xml_text(xml: bytes, para_tags=("</w:p>", "</a:p>", "</hp:p>")) -> str:
    s = xml.decode("utf-8", errors="ignore")
    for t in para_tags:
        s = s.replace(t, t + "\n")
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"[ \t]+", " ", s)


def extract(filename: str, data: bytes) -> Optional[str]:
    ext = ext_of(filename)
    try:
        if ext == "pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            pages = [(p.extract_text() or "") for p in reader.pages[:300]]
            return "\f".join(pages)[:MAX_CHARS]
        if ext in ("docx", "pptx", "hwpx"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()
                if ext == "docx":
                    targets = [n for n in names if n == "word/document.xml"]
                elif ext == "pptx":
                    targets = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                                     key=lambda n: int(re.findall(r"\d+", n)[-1]))
                else:
                    targets = sorted(n for n in names if re.match(r"Contents/section\d+\.xml$", n))
                parts = [_xml_text(z.read(n)) for n in targets]
                sep = "\n\n" if ext == "pptx" else "\n"
                return sep.join(parts)[:MAX_CHARS]
        if ext == "xlsx":
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            lines = []
            for ws in wb.worksheets[:20]:
                lines.append(f"[{ws.title}]")
                for row in ws.iter_rows(max_row=2000, values_only=True):
                    vals = [str(v) for v in row if v is not None]
                    if vals:
                        lines.append(" | ".join(vals))
            return "\n".join(lines)[:MAX_CHARS]
        if ext in ("txt", "csv", "md"):
            for enc in ("utf-8-sig", "cp949"):
                try:
                    return data.decode(enc)[:MAX_CHARS]
                except UnicodeDecodeError:
                    continue
    except Exception:  # 손상된 파일이어도 업로드 자체는 막지 않는다
        return None
    return None
