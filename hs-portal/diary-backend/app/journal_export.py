"""일지 한 편을 PDF·Word 파일로 만든다(일지 활용 내려받기, 2026-11-12).

자기소개서 내려받기(resume_export)는 칸 크기를 고정한 양식이라 짧은 칸(날짜·과목)도 큰 칸을
차지한다. 일지는 칸 수가 많고 길이가 들쭉날쭉해서, 제목 → 날짜·과목 한 줄 → 칸마다
'소제목 + 본문'을 위에서 아래로 흘려 쓴다. 긴 본문도 쪽을 넘어 자연스럽게 이어진다.
한글 글꼴은 자기소개서 PDF 와 같은 것(resume_export.find_font)을 쓴다.
"""
from __future__ import annotations

import io
from typing import List, Tuple
from xml.sax.saxutils import escape

from .resume_export import clean, find_font

NAVY = "1F2937"
MUTED = "6B7280"


def build_pdf(heading: str, meta: str, items: List[Tuple[str, str]], author: str = "") -> bytes:
    """heading: '수업일지', meta: '동의-12 · 2026-03-05 · 국어', items: [(칸 이름, 본문)]."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

    font_path = find_font()
    if not font_path:
        raise RuntimeError("서버에 한글 글꼴이 없어 PDF 를 만들 수 없습니다(fonts-nanum 설치 필요).")
    if "KR" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("KR", font_path))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=heading, author=author)
    st_h = ParagraphStyle("h", fontName="KR", fontSize=17, leading=24, textColor=colors.HexColor("#" + NAVY))
    st_meta = ParagraphStyle("m", fontName="KR", fontSize=10, leading=15, textColor=colors.HexColor("#" + MUTED))
    st_label = ParagraphStyle("l", fontName="KR", fontSize=11, leading=16, spaceBefore=10, spaceAfter=3,
                              textColor=colors.HexColor("#" + NAVY))
    st_body = ParagraphStyle("b", fontName="KR", fontSize=10.5, leading=17.5)

    def para(text, style):
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    story = [para(heading, st_h), para(meta, st_meta), Spacer(1, 4),
             HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#D1D5DB"), spaceBefore=4, spaceAfter=2)]
    for label, body in items:
        text = clean(body)
        if not text:
            continue
        # 소제목이 쪽 끝에 홀로 남지 않게 본문 첫 부분과 묶는다(본문이 길면 그 뒤는 다음 쪽으로 흐른다)
        story.append(KeepTogether([para(label, st_label), para(text, st_body)]) if len(text) < 600
                     else para(label, st_label))
        if len(text) >= 600:
            story.append(para(text, st_body))
    doc.build(story)
    return buf.getvalue()


Entry = Tuple[str, str, List[Tuple[str, str]]]     # (머리말, 한 줄 정보, [(칸, 본문)])


def build_pdf_many(title: str, entries: List[Entry], author: str = "") -> bytes:
    """학생 본인 '내 기록 내려받기'(2026-11-22): 여러 편을 한 파일로, 한 편마다 새 쪽."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (HRFlowable, KeepTogether, PageBreak, Paragraph,
                                    SimpleDocTemplate, Spacer)

    font_path = find_font()
    if not font_path:
        raise RuntimeError("서버에 한글 글꼴이 없어 PDF 를 만들 수 없습니다. Word 로 받아 주세요.")
    if "KR" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("KR", font_path))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=title, author=author)
    st_t = ParagraphStyle("t", fontName="KR", fontSize=22, leading=30, textColor=colors.HexColor("#" + NAVY))
    st_h = ParagraphStyle("h", fontName="KR", fontSize=17, leading=24, textColor=colors.HexColor("#" + NAVY))
    st_meta = ParagraphStyle("m", fontName="KR", fontSize=10, leading=15, textColor=colors.HexColor("#" + MUTED))
    st_label = ParagraphStyle("l", fontName="KR", fontSize=11, leading=16, spaceBefore=10, spaceAfter=3,
                              textColor=colors.HexColor("#" + NAVY))
    st_body = ParagraphStyle("b", fontName="KR", fontSize=10.5, leading=17.5)

    def para(text, style):
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    story = [para(title, st_t), para(f"{author} · {len(entries)}편" if author else f"{len(entries)}편", st_meta)]
    for heading, meta, items in entries:
        story += [PageBreak(), para(heading, st_h), para(meta, st_meta), Spacer(1, 4),
                  HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#D1D5DB"),
                             spaceBefore=4, spaceAfter=2)]
        for label, body in items:
            text = clean(body)
            if not text:
                continue
            if len(text) < 600:
                story.append(KeepTogether([para(label, st_label), para(text, st_body)]))
            else:
                story += [para(label, st_label), para(text, st_body)]
    doc.build(story)
    return buf.getvalue()


def build_docx_many(title: str, entries: List[Entry], author: str = "") -> bytes:
    from docx import Document
    from docx.enum.text import WD_BREAK
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    font = "맑은 고딕"
    d = Document()
    st = d.styles["Normal"]
    st.font.name = font
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    d.core_properties.title = title
    d.core_properties.author = author

    def run(p, text, size=None, bold=False, color=None):
        r = p.add_run(text)
        r.font.name = font
        r._element.rPr.rFonts.set(qn("w:eastAsia"), font)
        if size:
            r.font.size = Pt(size)
        r.bold = bold
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
        return r

    run(d.add_paragraph(), title, 22, True, NAVY)
    run(d.add_paragraph(), f"{author} · {len(entries)}편" if author else f"{len(entries)}편", 10, False, MUTED)
    for heading, meta, items in entries:
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        run(d.add_paragraph(), heading, 17, True, NAVY)
        run(d.add_paragraph(), meta, 10, False, MUTED)
        for label, body in items:
            text = clean(body)
            if not text:
                continue
            p = d.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = True
            run(p, label, 11, True, NAVY)
            body_p = d.add_paragraph()
            lines = text.split("\n")
            for i, line in enumerate(lines):
                r = run(body_p, line)
                if i < len(lines) - 1:
                    r.add_break()
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def build_docx(heading: str, meta: str, items: List[Tuple[str, str]], author: str = "") -> bytes:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    font = "맑은 고딕"
    d = Document()
    st = d.styles["Normal"]
    st.font.name = font
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    d.core_properties.title = heading
    d.core_properties.author = author

    def run(p, text, size=None, bold=False, color=None):
        r = p.add_run(text)
        r.font.name = font
        r._element.rPr.rFonts.set(qn("w:eastAsia"), font)
        if size:
            r.font.size = Pt(size)
        r.bold = bold
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
        return r

    run(d.add_paragraph(), heading, 17, True, NAVY)
    run(d.add_paragraph(), meta, 10, False, MUTED)
    for label, body in items:
        text = clean(body)
        if not text:
            continue
        p = d.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        run(p, label, 11, True, NAVY)
        body_p = d.add_paragraph()
        lines = text.split("\n")
        for i, line in enumerate(lines):
            r = run(body_p, line)
            if i < len(lines) - 1:
                r.add_break()
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
