"""
Экспорт украинской академической работы в Markdown / DOCX / PDF.

Модель документа (dict)::

    {
      "meta": {...},
      "title_page": "текст титульного листа",
      "intro": "текст Вступу",
      "sections": [
        {"number": "1", "title": "...", "body": "...",
         "subsections": [{"number": "1.1", "title": "...", "body": "..."}]},
      ],
      "conclusions": "текст Висновків",
      "references": ["джерело 1", "джерело 2"],
    }
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

_CYRILLIC_FONT_CANDIDATES = [
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/Library/Fonts/Arial.ttf",
]


def _paras(text: str) -> List[str]:
    return [p.strip() for p in (text or "").split("\n\n") if p.strip()]


def _toc_entries(doc: Dict[str, Any]) -> List[tuple]:
    """(уровень, подпись) для Змісту."""
    entries = [(0, "ВСТУП")]
    for s in doc.get("sections", []):
        entries.append((0, f"{s['number']} {s['title']}"))
        for sub in s.get("subsections") or []:
            entries.append((1, f"{sub['number']} {sub['title']}"))
    entries.append((0, "ВИСНОВКИ"))
    entries.append((0, "СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ"))
    return entries


# --------------------------------------------------------------------------- #
def to_markdown(doc: Dict[str, Any]) -> str:
    out: List[str] = []
    out.append(doc.get("title_page", "").replace("\n", "  \n"))
    out.append("\n---\n")
    out.append("## Зміст\n")
    for level, label in _toc_entries(doc):
        out.append(("    " * level) + f"- {label}")
    out.append("\n## ВСТУП\n")
    out.append(doc.get("intro", ""))
    for s in doc.get("sections", []):
        out.append(f"\n## {s['number']} {s['title']}\n")
        if s.get("body"):
            out.append(s["body"])
        for sub in s.get("subsections") or []:
            out.append(f"\n### {sub['number']} {sub['title']}\n")
            out.append(sub["body"])
    out.append("\n## ВИСНОВКИ\n")
    out.append(doc.get("conclusions", ""))
    out.append("\n## СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ\n")
    for i, r in enumerate(doc.get("references") or [], 1):
        out.append(f"{i}. {r}")
    return "\n".join(out) + "\n"


def to_markdown_file(doc: Dict[str, Any], out_path: str) -> str:
    Path(out_path).write_text(to_markdown(doc), encoding="utf-8")
    return out_path


# --------------------------------------------------------------------------- #
def _fmt(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Правила оформления: из doc['formatting'] (из методички) поверх дефолта."""
    from .methodology import DEFAULT_FORMATTING
    return {**DEFAULT_FORMATTING, **(doc.get("formatting") or {})}


def to_docx(doc: Dict[str, Any], out_path: str) -> str:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    fmt = _fmt(doc)
    font_name = fmt.get("font", "Times New Roman")
    size = int(fmt.get("size_pt", 14))
    spacing = float(fmt.get("line_spacing", 1.5))
    margins = fmt.get("margins_cm") or {}

    d = Document()

    def _apply_font(rpr_owner):
        rpr = rpr_owner.get_or_add_rPr()
        rfonts = rpr.get_or_add_rFonts()
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rfonts.set(qn(attr), font_name)

    # Базовый стиль: Times New Roman 14, інтервал 1.5 (в т.ч. для кириллицы).
    normal = d.styles["Normal"]
    normal.font.name = font_name
    normal.font.size = Pt(size)
    _apply_font(normal.element)
    normal.paragraph_format.line_spacing = spacing
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE

    # Поля страницы.
    for section in d.sections:
        for edge in ("top", "bottom", "left", "right"):
            if margins.get(edge) is not None:
                setattr(section, f"{edge}_margin", Cm(float(margins[edge])))

    def heading(text: str, level: int = 1):
        p = d.add_paragraph()
        label = text.upper() if (level == 1 and fmt.get("heading_upper", True)) else text
        run = p.add_run(label)
        run.bold = bool(fmt.get("heading_bold", True))
        run.font.name = font_name
        run.font.size = Pt(size)
        _apply_font(run._element)
        p.alignment = (
            WD_ALIGN_PARAGRAPH.CENTER
            if level == 1 and fmt.get("heading_center", True)
            else WD_ALIGN_PARAGRAPH.LEFT
        )
        return p

    def body(text: str):
        for para in _paras(text):
            d.add_paragraph(para)

    # Титульний аркуш (по центру).
    for line in doc.get("title_page", "").split("\n"):
        p = d.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # Зміст
    heading("ЗМІСТ", 1)
    for level, label in _toc_entries(doc):
        p = d.add_paragraph(label)
        if level:
            p.paragraph_format.left_indent = Pt(24)
    d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    heading("ВСТУП", 1)
    body(doc.get("intro", ""))

    for s in doc.get("sections", []):
        heading(f"{s['number']} {s['title']}", 1)
        body(s.get("body", ""))
        for sub in s.get("subsections") or []:
            heading(f"{sub['number']} {sub['title']}", 2)
            body(sub["body"])

    heading("ВИСНОВКИ", 1)
    body(doc.get("conclusions", ""))

    heading("СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ", 1)
    for i, r in enumerate(doc.get("references") or [], 1):
        d.add_paragraph(f"{i}. {r}")

    d.save(out_path)
    return out_path


# --------------------------------------------------------------------------- #
def _register_cyrillic_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for path in _CYRILLIC_FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont("DocFont", path))
                return "DocFont"
            except Exception:  # noqa: BLE001
                continue
    return "Helvetica"


def to_pdf(doc: Dict[str, Any], out_path: str) -> str:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

    fmt = _fmt(doc)
    size = int(fmt.get("size_pt", 14))
    spacing = float(fmt.get("line_spacing", 1.5))
    margins = fmt.get("margins_cm") or {}

    font = _register_cyrillic_font()
    styles = getSampleStyleSheet()
    for name in ("Normal", "Title", "Heading1", "Heading2"):
        styles[name].fontName = font
    styles["Normal"].fontSize = size
    styles["Normal"].leading = size * spacing
    for name in ("Heading1", "Heading2"):
        styles[name].fontSize = size
    if fmt.get("heading_center", True):
        styles["Heading1"].alignment = 1  # center

    story: List[Any] = []

    # Титульний аркуш
    story.append(Spacer(1, 3 * cm))
    for line in doc.get("title_page", "").split("\n"):
        para = Paragraph(line or "&nbsp;", styles["Title"] if line.strip().startswith("МІНІСТЕР") else styles["Normal"])
        para.style.alignment = 1  # center
        story.append(para)
    story.append(PageBreak())

    # Зміст
    story.append(Paragraph("ЗМІСТ", styles["Heading1"]))
    for level, label in _toc_entries(doc):
        story.append(Paragraph(("&nbsp;&nbsp;&nbsp;&nbsp;" * level) + label, styles["Normal"]))
    story.append(PageBreak())

    def add_block(title: str, text: str, level: str = "Heading1"):
        if level == "Heading1" and fmt.get("heading_upper", True):
            title = title.upper()
        story.append(Paragraph(title, styles[level]))
        for para in _paras(text):
            story.append(Paragraph(para.replace("\n", "<br/>"), styles["Normal"]))
            story.append(Spacer(1, 0.15 * cm))

    add_block("ВСТУП", doc.get("intro", ""))
    for s in doc.get("sections", []):
        add_block(f"{s['number']} {s['title']}", s.get("body", ""))
        for sub in s.get("subsections") or []:
            add_block(f"{sub['number']} {sub['title']}", sub["body"], level="Heading2")
    add_block("ВИСНОВКИ", doc.get("conclusions", ""))

    story.append(Paragraph("СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ", styles["Heading1"]))
    for i, r in enumerate(doc.get("references") or [], 1):
        story.append(Paragraph(f"{i}. {r}", styles["Normal"]))

    SimpleDocTemplate(
        out_path, pagesize=A4,
        topMargin=(margins.get("top", 1.5)) * cm,
        bottomMargin=(margins.get("bottom", 1.5)) * cm,
        leftMargin=(margins.get("left", 1.0)) * cm,
        rightMargin=(margins.get("right", 2.5)) * cm,
    ).build(story)
    return out_path


EXPORTERS = {"md": to_markdown_file, "docx": to_docx, "pdf": to_pdf}


def export_work(doc: Dict[str, Any], out_dir: str, stem: str, formats=("md", "docx")) -> List[str]:
    """Экспортировать работу в указанные форматы. Вернуть пути."""
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    produced: List[str] = []
    for fmt in formats:
        exporter = EXPORTERS.get(fmt)
        if not exporter:
            continue
        out_path = str(Path(out_dir) / f"{stem}.{fmt}")
        try:
            produced.append(exporter(doc, out_path))
        except Exception as exc:  # noqa: BLE001
            print(f"[export] {fmt} пропущен: {exc}")
    return produced
