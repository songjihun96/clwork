"""모듈 5 — PDF 포트폴리오. 화면 캡처가 아니라 PDF 전용 레이아웃을 reportlab 으로 그린다.

구성: 표지 → 프로필·자기소개 → 주요 역량 → 활동 목록 → 활동 상세(사진 포함)
      → 사진 모음 → 주요 성과 → 마무리.

**사진이 잘리지 않게** — 사진과 설명은 KeepTogether 로 묶어 한 쪽에 같이 놓는다.
들어갈 자리가 모자라면 통째로 다음 쪽으로 넘어간다. 사진은 원래 비율을 지킨 채
틀 너비·최대 높이 안으로만 줄인다(늘리지 않는다).
**글자가 겹치지 않게** — 모든 글은 Paragraph(자동 줄바꿈·쪽 넘김)로만 그린다.
**한글** — 자소서 PDF 와 같은 글꼴 탐색(resume_export.find_font)을 쓰고, 그래도
없으면 시스템의 TTC 한글 글꼴을 찾는다. 둘 다 없으면 RuntimeError(503).
"""

from __future__ import annotations

import io
import os
import re
from datetime import date, datetime
from typing import List, Optional
from xml.sax.saxutils import escape

from PIL import Image as PILImage

from .. import resume_export
from . import storage

_FONTS = None


def _register_fonts():
    global _FONTS
    if _FONTS is not None:
        return _FONTS
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    regular = resume_export.find_font()
    sub = 0
    if not regular:
        for cand in ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
                     "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
            if os.path.exists(cand):
                regular = cand
                break
    if not regular:
        raise RuntimeError("PDF 에 쓸 한글 글꼴이 서버에 없습니다. 관리자에게 알려주세요(fonts-nanum).")
    bold = ""
    base, ext = os.path.splitext(regular)
    for cand in (base + "Bold" + ext, base + "-Bold" + ext, base.replace("Regular", "Bold") + ext):
        if cand != regular and os.path.exists(cand):
            bold = cand
            break
    kw = {"subfontIndex": sub} if regular.endswith(".ttc") else {}
    pdfmetrics.registerFont(TTFont("PfKor", regular, **kw))
    pdfmetrics.registerFont(TTFont("PfKorB", bold or regular, **kw))
    from reportlab.lib.fonts import addMapping
    addMapping("PfKor", 0, 0, "PfKor")
    addMapping("PfKor", 1, 0, "PfKorB")
    addMapping("PfKor", 0, 1, "PfKor")
    addMapping("PfKor", 1, 1, "PfKorB")
    _FONTS = ("PfKor", "PfKorB")
    return _FONTS


def _t(text) -> str:
    """Paragraph 에 넣을 안전한 글. 사용자 글의 <, & 는 모두 이스케이프한다(주입 방지)."""
    s = escape(str(text or "")).replace("\r\n", "\n")
    return s.replace("\n", "<br/>")


def _period(a: dict) -> str:
    s, e = a.get("start_date"), a.get("end_date")
    fmt = lambda d: d.strftime("%Y.%m.%d") if isinstance(d, date) else str(d or "")
    if s and e:
        return f"{fmt(s)} ~ {fmt(e)}" if s != e else fmt(s)
    if s:
        return f"{fmt(s)} ~ 진행 중"
    return ""


def _img_flowable(key: str, max_w: float, max_h: float):
    """사진을 JPEG 로 바꿔(WebP 를 바로 못 읽는 뷰어 대비) 비율을 지켜 넣는다."""
    from reportlab.platypus import Image
    data = storage.read(key)
    if not data:
        return None
    try:
        im = PILImage.open(io.BytesIO(data))
        im.load()
        if im.mode != "RGB":
            bg = PILImage.new("RGB", im.size, (255, 255, 255))
            if im.mode in ("RGBA", "LA"):
                bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[-1])
            else:
                bg.paste(im.convert("RGB"))
            im = bg
        w, h = im.size
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        buf.seek(0)
    except Exception:
        return None
    scale = min(max_w / w, max_h / h, 1.0)   # 비율 유지, 확대하지 않음
    return Image(buf, width=w * scale, height=h * scale)


def build(owner_name: str, profile: dict, activities: List[dict], options: dict) -> tuple:
    """PDF 바이트와 쪽 수를 돌려준다.

    activities: service.activity_out(full=True) 모양 + 내부용 `_media`(PfMedia 목록).
    """
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (CondPageBreak, KeepTogether, PageBreak, Paragraph,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)

    reg, bold = _register_fonts()
    pagesize = landscape(A4) if options.get("orientation") == "landscape" else A4
    W, H = pagesize
    margin = 18 * mm
    frame_w = W - 2 * margin
    frame_h = H - 2 * margin - 10 * mm

    ink, sub, accent = colors.HexColor("#191c1d"), colors.HexColor("#5b413a"), colors.HexColor("#b52701")
    line = colors.HexColor("#e3beb6")
    st = {
        "cover_title": ParagraphStyle("ct", fontName=bold, fontSize=30, leading=38, textColor=ink, alignment=TA_CENTER),
        "cover_sub": ParagraphStyle("cs", fontName=reg, fontSize=13, leading=20, textColor=sub, alignment=TA_CENTER),
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=18, leading=24, textColor=ink, spaceBefore=4, spaceAfter=8),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=14, leading=19, textColor=ink, spaceBefore=6, spaceAfter=4),
        "label": ParagraphStyle("lb", fontName=bold, fontSize=9.5, leading=13, textColor=accent, spaceBefore=6),
        "body": ParagraphStyle("bd", fontName=reg, fontSize=10.5, leading=16.5, textColor=ink, wordWrap="CJK"),
        "meta": ParagraphStyle("mt", fontName=reg, fontSize=9, leading=13, textColor=sub, wordWrap="CJK"),
        "caption": ParagraphStyle("cp", fontName=reg, fontSize=8.5, leading=12, textColor=sub, alignment=TA_CENTER, wordWrap="CJK"),
        "cell": ParagraphStyle("cl", fontName=reg, fontSize=9, leading=13, textColor=ink, wordWrap="CJK"),
        "cellb": ParagraphStyle("cb", fontName=bold, fontSize=9, leading=13, textColor=ink, wordWrap="CJK"),
    }
    include_photos = options.get("include_photos", True)
    include_details = options.get("include_details", True)
    gen_date = datetime.now().strftime("%Y.%m.%d")
    story = []

    # 1. 표지
    story.append(Spacer(1, frame_h * 0.18))
    story.append(Paragraph("PORTFOLIO", ParagraphStyle("en", fontName=bold, fontSize=11,
                                                       textColor=accent, alignment=TA_CENTER, leading=16)))
    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(_t(options.get("title") or f"{owner_name}의 포트폴리오"), st["cover_title"]))
    if profile.get("headline"):
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(_t(profile["headline"]), st["cover_sub"]))
    cover_key = options.get("_cover_key")
    if cover_key:
        img = _img_flowable(cover_key, frame_w * 0.8, frame_h * 0.4)
        if img is not None:
            story.append(Spacer(1, 10 * mm))
            img.hAlign = "CENTER"
            story.append(img)
    story.append(Spacer(1, 12 * mm))
    meta = [owner_name]
    if options.get("include_school") and profile.get("school_name"):
        meta.append(profile["school_name"])
    if options.get("show_date", True):
        meta.append(gen_date)
    story.append(Paragraph(_t("  ·  ".join(m for m in meta if m)), st["cover_sub"]))
    story.append(PageBreak())

    # 2. 프로필·자기소개 / 3. 주요 역량
    if options.get("include_profile", True):
        story.append(Paragraph("프로필", st["h1"]))
        rows = [["이름", owner_name]]
        if options.get("include_school") and profile.get("school_name"):
            rows.append(["소속", profile["school_name"]])
        if options.get("include_contact"):
            if profile.get("contact_email"):
                rows.append(["이메일", profile["contact_email"]])
            if profile.get("contact_phone"):
                rows.append(["연락처", profile["contact_phone"]])
        for l in profile.get("links") or []:
            rows.append([l.get("label") or "링크", l.get("url")])
        tbl = Table([[Paragraph(_t(k), st["cellb"]), Paragraph(_t(v), st["cell"])] for k, v in rows],
                    colWidths=[30 * mm, frame_w - 30 * mm])
        tbl.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
                                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("TOPPADDING", (0, 0), (-1, -1), 4),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.append(tbl)
        if profile.get("bio"):
            story.append(Paragraph("자기소개", st["h2"]))
            story.append(Paragraph(_t(profile["bio"]), st["body"]))
        skills = list(profile.get("skills") or [])
        for a in activities:
            for s in a.get("skills") or []:
                if s not in skills:
                    skills.append(s)
        if skills:
            story.append(Paragraph("주요 역량", st["h2"]))
            story.append(Paragraph(_t("  ·  ".join(skills[:40])), st["body"]))
        story.append(PageBreak())

    # 4. 활동 목록
    story.append(Paragraph("활동 및 프로젝트 목록", st["h1"]))
    head = [Paragraph(x, st["cellb"]) for x in ("번호", "활동", "분류", "기간")]
    data = [head] + [[Paragraph(str(i + 1), st["cell"]), Paragraph(_t(a["title"]), st["cell"]),
                      Paragraph(_t(a.get("category_label")), st["cell"]),
                      Paragraph(_t(_period(a)), st["cell"])] for i, a in enumerate(activities)]
    tbl = Table(data, colWidths=[12 * mm, frame_w - 12 * mm - 32 * mm - 48 * mm, 32 * mm, 48 * mm],
                repeatRows=1)
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f3f4f5")),
                             ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(tbl)

    # 5·6. 활동 상세 + 사진
    photo_pool = []
    for i, a in enumerate(activities):
        story.append(PageBreak() if include_details else CondPageBreak(60 * mm))
        head_block = [Paragraph(f"{i + 1:02d}", ParagraphStyle("no", fontName=bold, fontSize=10,
                                                               textColor=accent, leading=14)),
                      Paragraph(_t(a["title"]), st["h1"])]
        meta_bits = [a.get("category_label"), _period(a)]
        if a.get("grade"):
            meta_bits.append(f"{a['grade']}학년" + (f" {a['semester']}학기" if a.get("semester") else ""))
        if a.get("tags"):
            meta_bits.append(" ".join("#" + t for t in a["tags"]))
        head_block.append(Paragraph(_t("  ·  ".join(b for b in meta_bits if b)), st["meta"]))
        story.append(KeepTogether(head_block))
        sections = [("활동 소개", a.get("summary"))]
        if include_details:
            sections += [("상세 설명", a.get("description")), ("담당 역할", a.get("role")),
                         ("활동 과정", a.get("process")),
                         ("사용 기술 및 역량", ", ".join(a.get("skills") or [])),
                         ("활동 결과", a.get("outcome")), ("성과", a.get("achievements"))]
        else:
            sections += [("담당 역할", a.get("role")), ("성과", a.get("achievements"))]
        for label, body in sections:
            if (body or "").strip():
                story.append(KeepTogether([Paragraph(label, st["label"]),
                                           Paragraph(_t(body), st["body"])]))
        if include_photos:
            imgs = [m for m in a.get("_media") or [] if m.kind == "image" and not m.admin_hidden]
            limit = int(options.get("photos_per_activity") or 4)
            for m in imgs[:limit]:
                fl = _img_flowable(m.web_key or m.storage_key, frame_w, frame_h * 0.45)
                if fl is None:
                    continue
                parts = [Spacer(1, 3 * mm), fl]
                if m.caption:
                    parts.append(Paragraph(_t(m.caption), st["caption"]))
                story.append(KeepTogether(parts))
            photo_pool += [(a["title"], m) for m in imgs[limit:]]

    # 사진 모음(상세에 못 넣은 나머지)
    if include_photos and options.get("include_gallery", True) and photo_pool:
        story.append(PageBreak())
        story.append(Paragraph("사진 모음", st["h1"]))
        cell_w = (frame_w - 6 * mm) / 2
        cells = []
        for title, m in photo_pool[:24]:
            fl = _img_flowable(m.web_key or m.storage_key, cell_w, 70 * mm)
            if fl is None:
                continue
            cells.append([fl, Paragraph(_t(m.caption or title), st["caption"])])
        rows = [cells[i:i + 2] for i in range(0, len(cells), 2)]
        for r in rows:
            if len(r) == 1:
                r.append("")
            t = Table([r], colWidths=[cell_w + 3 * mm] * 2)
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
            story.append(KeepTogether([t, Spacer(1, 4 * mm)]))

    # 7. 주요 성과
    ach = [a for a in activities if (a.get("achievements") or "").strip()]
    if ach:
        story.append(PageBreak())
        story.append(Paragraph("주요 성과", st["h1"]))
        for a in ach:
            story.append(KeepTogether([Paragraph(_t(a["title"]), st["h2"]),
                                       Paragraph(_t(a["achievements"]), st["body"])]))

    # 8. 마무리
    story.append(PageBreak())
    story.append(Spacer(1, frame_h * 0.32))
    story.append(Paragraph(_t(options.get("closing") or "끝까지 읽어주셔서 감사합니다."), st["cover_title"]))
    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(_t(owner_name), st["cover_sub"]))

    page_numbers = options.get("page_numbers", True)
    show_date = options.get("show_date", True)

    def deco(canvas, doc):
        canvas.saveState()
        canvas.setFont(reg, 8)
        canvas.setFillColor(sub)
        if page_numbers and doc.page > 1:
            canvas.drawRightString(W - margin, 10 * mm, f"{doc.page}")
        if show_date and doc.page > 1:
            canvas.drawString(margin, 10 * mm, f"{owner_name} 포트폴리오 · {gen_date}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=margin + 6 * mm,
                            title=f"{owner_name} 포트폴리오", author=owner_name,
                            creator="기록해 포트폴리오")
    doc.build(story, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue(), doc.page


def filename(owner_name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t ]', "", owner_name or "") or "student"
    return f"portfolio_{name[:30]}_{date.today().year}.pdf"
