"""표를 CSV·Excel·PDF 로 내보내기.

PDF 는 한글 글꼴이 있어야 만든다(나눔고딕·맑은고딕 등을 찾아 쓴다). 없으면 오류로 알려 준다.
'교육 이수 증빙 보고서'는 통계 보고서다 — 수료증·인증서처럼 보이는 꾸밈(인장·일련번호·서명란)을 넣지 않는다.
"""

import csv
import io
import os
from datetime import datetime
from typing import List, Optional
from urllib.parse import quote

from fastapi.responses import Response

FONT_CANDIDATES = [
    os.getenv("PDF_FONT_PATH", ""),
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/truetype/nanum/NanumBarunGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/malgun.ttf",
]


def find_font() -> Optional[str]:
    for p in FONT_CANDIDATES:
        if p and os.path.exists(p) and not p.endswith(".ttc"):
            return p
    return None


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.astimezone().strftime("%Y-%m-%d %H:%M")
    if isinstance(v, bool):
        return "예" if v else "아니오"
    if isinstance(v, float):
        return round(v, 2)
    return v


def _disposition(filename: str) -> dict:
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}", "Cache-Control": "no-store"}


def to_csv(headers: List[str], rows: List[list], filename: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow([_cell(v) for v in r])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers=_disposition(filename + ".csv"))


def to_xlsx(headers: List[str], rows: List[list], filename: str, title: Optional[str] = None) -> Response:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(write_only=False)
    ws = wb.active
    ws.title = (title or "data")[:30]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E8EEFB")
    for r in rows:
        ws.append([_cell(v) for v in r])
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(10, min(40, len(str(h)) * 2 + 4))
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers=_disposition(filename + ".xlsx"))


def to_pdf(headers: List[str], rows: List[list], filename: str, title: str, meta: Optional[List[str]] = None,
           sections: Optional[List[tuple]] = None) -> Response:
    from fpdf import FPDF
    font = find_font()
    if not font:
        from ..core.errors import ApiError
        raise ApiError(503, "no_font", "PDF 에 쓸 한글 글꼴이 서버에 없습니다(PDF_FONT_PATH 로 지정하거나 나눔고딕 설치).")
    pdf = FPDF(orientation="L" if len(headers) > 6 else "P", format="A4")
    pdf.add_font("ko", "", font)
    pdf.set_auto_page_break(True, margin=12)
    pdf.add_page()
    pdf.set_font("ko", size=15)
    pdf.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("ko", size=9)
    for line in meta or []:
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    def table(hs, rs):
        width = (pdf.w - pdf.l_margin - pdf.r_margin) / max(1, len(hs))
        pdf.set_fill_color(232, 238, 251)
        pdf.set_font("ko", size=8)
        for h in hs:
            pdf.cell(width, 7, str(h)[:30], border=1, fill=True)
        pdf.ln()
        for r in rs:
            for v in r:
                pdf.cell(width, 6, str(_cell(v))[:40], border=1)
            pdf.ln()
        pdf.ln(3)

    if headers:
        table(headers, rows)
    for sec_title, hs, rs in sections or []:
        pdf.set_font("ko", size=11)
        pdf.cell(0, 8, sec_title, new_x="LMARGIN", new_y="NEXT")
        if rs:
            table(hs, rs)
        else:
            pdf.set_font("ko", size=8)
            pdf.cell(0, 6, "기록 없음", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("ko", size=7)
    pdf.cell(0, 6, f"생성 {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')} · 학습 기록 통계 보고서(인증서 아님)",
             new_x="LMARGIN", new_y="NEXT")
    return Response(bytes(pdf.output()), media_type="application/pdf", headers=_disposition(filename + ".pdf"))


def export(fmt: str, headers: List[str], rows: List[list], filename: str, title: str = "", meta=None) -> Response:
    if fmt == "xlsx":
        return to_xlsx(headers, rows, filename, title)
    if fmt == "pdf":
        return to_pdf(headers, rows, filename, title or filename, meta)
    return to_csv(headers, rows, filename)
