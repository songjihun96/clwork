"""예상 면접 질문을 PDF·워드 파일로 만든다(2026-11).

(출근해, 2026-12-06) 기록해 hs-portal/diary-backend/app/interview_export.py 를 그대로 옮겼다.

자소서 내보내기(resume_export)는 칸 높이가 고정된 제출 양식이라 질문
30개를 넣으면 넘친다. 면접 질문은 갈래 제목 아래 번호를 매겨 흘러가는
연습용 문서로 만든다. 한글 글꼴 찾기는 resume_export 것을 그대로 쓴다.

questions: [{"id", "category", "question", "intent", "source"}]
categories: {키: 이름} — 갈래 순서도 이 순서를 따른다.
"""

import io
from datetime import datetime
from typing import Dict, List
from xml.sax.saxutils import escape

from .resume_export import find_font

FORMATS = {
    "pdf": ("application/pdf", "pdf"),
    "docx": ("application/vnd.openxmlformats-officedocument."
             "wordprocessingml.document", "docx"),
}


def _grouped(questions: List[dict], categories: Dict[str, str]):
    """[(갈래 이름, [질문...])] — 질문이 없는 갈래는 뺀다."""
    out = []
    for key, label in categories.items():
        qs = [q for q in questions if q.get("category") == key]
        if qs:
            out.append((label, qs))
    return out


def _meta_line(name: str, letter_title: str, made_at: datetime) -> str:
    parts = []
    if name:
        parts.append(f"이름: {name}")
    if letter_title:
        parts.append(f"자기소개서: {letter_title}")
    parts.append(f"만든 날: {(made_at or datetime.now()).strftime('%Y-%m-%d')}")
    return "   ·   ".join(parts)


def build_pdf(name: str, letter_title: str, made_at: datetime,
              questions: List[dict], categories: Dict[str, str]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

    font_path = find_font()
    if not font_path:
        raise RuntimeError(
            "서버에 한글 글꼴이 없어 PDF 를 만들 수 없습니다. 워드 형식을 이용해 주세요. "
            "(서버에 fonts-nanum 설치가 필요합니다)")
    if "KR" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("KR", font_path))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title="예상 면접 질문", author=name or "")
    st_title = ParagraphStyle("t", fontName="KR", fontSize=17, leading=24,
                              alignment=1, spaceAfter=6)
    st_meta = ParagraphStyle("m", fontName="KR", fontSize=9.5, leading=14,
                             alignment=1, textColor=colors.HexColor("#555555"), spaceAfter=12)
    st_cat = ParagraphStyle("c", fontName="KR", fontSize=13, leading=19,
                            textColor=colors.HexColor("#2E5E1E"), spaceBefore=10, spaceAfter=6)
    st_q = ParagraphStyle("q", fontName="KR", fontSize=10.5, leading=16, leftIndent=16,
                          firstLineIndent=-16)
    st_sub = ParagraphStyle("s", fontName="KR", fontSize=8.8, leading=13, leftIndent=16,
                            textColor=colors.HexColor("#666666"))

    story = [Paragraph("예상 면접 질문", st_title),
             Paragraph(escape(_meta_line(name, letter_title, made_at)), st_meta)]
    for label, qs in _grouped(questions, categories):
        story.append(Paragraph(escape(f"{label} ({len(qs)})"), st_cat))
        for q in qs:
            block = [Paragraph(escape(f"{q.get('id')}. {q.get('question', '')}"), st_q)]
            if q.get("intent"):
                block.append(Paragraph(escape(f"질문 의도: {q['intent']}"), st_sub))
            if q.get("source"):
                block.append(Paragraph(escape(f"관련 항목: {q['source']}"), st_sub))
            block.append(Spacer(1, 7))
            story.append(KeepTogether(block))
    doc.build(story)
    return buf.getvalue()


def build_docx(name: str, letter_title: str, made_at: datetime,
               questions: List[dict], categories: Dict[str, str]) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    for sec in doc.sections:
        sec.left_margin = sec.right_margin = Cm(2.2)
        sec.top_margin = sec.bottom_margin = Cm(1.8)
    style = doc.styles["Normal"]
    style.font.name = "맑은 고딕"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "맑은 고딕")

    def para(text, size=10.5, bold=False, color=None, align=None, indent=0.0, after=2):
        p = doc.add_paragraph()
        if align is not None:
            p.alignment = align
        p.paragraph_format.space_after = Pt(after)
        if indent:
            p.paragraph_format.left_indent = Cm(indent)
        run = p.add_run(text)
        run.font.size = Pt(size)
        run.bold = bold
        run.font.name = "맑은 고딕"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "맑은 고딕")
        if color:
            run.font.color.rgb = RGBColor.from_string(color)
        return p

    para("예상 면접 질문", size=17, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, after=4)
    para(_meta_line(name, letter_title, made_at), size=9.5, color="555555",
         align=WD_ALIGN_PARAGRAPH.CENTER, after=12)
    for label, qs in _grouped(questions, categories):
        para(f"{label} ({len(qs)})", size=13, bold=True, color="2E5E1E", after=6)
        for q in qs:
            para(f"{q.get('id')}. {q.get('question', '')}", after=1)
            if q.get("intent"):
                para(f"질문 의도: {q['intent']}", size=9, color="666666", indent=0.6, after=1)
            if q.get("source"):
                para(f"관련 항목: {q['source']}", size=9, color="666666", indent=0.6, after=1)
            doc.paragraphs[-1].paragraph_format.space_after = Pt(8)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


BUILDERS = {"pdf": build_pdf, "docx": build_docx}
