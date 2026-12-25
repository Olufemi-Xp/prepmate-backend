"""Export Service for PrepMate.

Generates beautifully formatted DOCX and PDF documents from lesson plan modules.
"""

from __future__ import annotations

import html
import io
import re
from datetime import datetime
from typing import List

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from app.schemas.export import ExportPlanRequest

GRADE_MAP = {
    "primary_1_3": "Primary School (Grades 1-3 / Ages 6-8)",
    "primary_4_6": "Primary School (Grades 4-6 / Ages 9-11)",
    "secondary_1_3": "Junior Secondary (JSS 1-3 / Ages 12-14)",
    "secondary_4_6": "Senior Secondary (SSS 1-3 / Ages 15-18)",
}


# ==========================================
# DOCX Export Implementation
# ==========================================

def _add_docx_markdown_paragraph(doc: Document, text: str, style: str | None = None):
    """Add paragraph to docx document handling bold **text** markers."""
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    
    parts = text.split("**")
    for idx, part in enumerate(parts):
        if not part:
            continue
        run = p.add_run(part)
        if idx % 2 == 1:
            run.bold = True
    return p


def _strip_svg_fences(content: str) -> str:
    """Replace inline ```svg blocks with a clean note for Word/PDF text exports."""
    return re.sub(
        r"```svg\s*\n[\s\S]*?```",
        "[Visual Diagram — view in PrepMate Lesson Planner]",
        content or "",
        flags=re.IGNORECASE,
    )


def _render_docx_section(doc: Document, title: str, content: str):
    """Render a module section into DOCX with headings and list formatting."""
    # Module heading
    heading = doc.add_heading(title, level=1)
    heading.paragraph_format.space_before = Pt(14)
    heading.paragraph_format.space_after = Pt(6)
    
    # Custom heading color (PrepMate Indigo)
    for run in heading.runs:
        run.font.color.rgb = RGBColor(79, 70, 229)  # #4F46E5

    for line in _strip_svg_fences(content).splitlines():
        trimmed = line.strip()
        if not trimmed:
            continue
            
        if trimmed.startswith("### "):
            h = doc.add_heading(trimmed[4:].strip(), level=3)
            h.paragraph_format.space_before = Pt(8)
            h.paragraph_format.space_after = Pt(2)
        elif trimmed.startswith("## "):
            h = doc.add_heading(trimmed[3:].strip(), level=2)
            h.paragraph_format.space_before = Pt(10)
            h.paragraph_format.space_after = Pt(4)
            for run in h.runs:
                run.font.color.rgb = RGBColor(55, 48, 163)  # #3730A3
        elif trimmed.startswith("# "):
            h = doc.add_heading(trimmed[2:].strip(), level=2)
            h.paragraph_format.space_before = Pt(10)
            h.paragraph_format.space_after = Pt(4)
        elif trimmed.startswith(("- ", "* ")):
            _add_docx_markdown_paragraph(doc, trimmed[2:].strip(), style="List Bullet")
        elif len(trimmed) > 2 and trimmed[0].isdigit() and trimmed[1] in (".", ")"):
            _add_docx_markdown_paragraph(doc, trimmed[2:].strip(), style="List Number")
        else:
            _add_docx_markdown_paragraph(doc, trimmed)


def generate_docx(request: ExportPlanRequest) -> io.BytesIO:
    """Compile lesson plan modules into a professional DOCX byte buffer."""
    doc = Document()

    # Set 1-inch margins
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)

    # Document Title
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_after = Pt(2)
    title_run = title_p.add_run(request.title)
    title_run.font.size = Pt(22)
    title_run.font.bold = True
    title_run.font.color.rgb = RGBColor(31, 41, 55)  # #1F2937

    # Subtitle / Metadata
    grade_name = GRADE_MAP.get(request.grade_level, request.grade_level)
    date_str = datetime.now().strftime("%B %d, %Y")
    
    meta_p = doc.add_paragraph()
    meta_p.paragraph_format.space_after = Pt(12)
    meta_run = meta_p.add_run(f"Target Level: {grade_name}   |   Generated: {date_str}   |   PrepMate")
    meta_run.font.size = Pt(10)
    meta_run.font.color.rgb = RGBColor(107, 114, 128)  # #6B7280

    # Add divider line
    hr_p = doc.add_paragraph()
    hr_p.paragraph_format.space_after = Pt(16)
    hr_run = hr_p.add_run("―" * 55)
    hr_run.font.color.rgb = RGBColor(229, 231, 235)

    # Render the 4 structured modules
    _render_docx_section(doc, "Module 1: Lesson Note", request.lesson_note)
    _render_docx_section(doc, "Module 2: Summary", request.summary)
    _render_docx_section(doc, "Module 3: Class Exercise", request.class_exercise)
    _render_docx_section(doc, "Module 4: Assignment", request.assignment)

    # Document Footer Note
    footer_p = doc.add_paragraph()
    footer_p.paragraph_format.space_before = Pt(24)
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_run = footer_p.add_run("Created with PrepMate — AI-Powered Lesson Planning for Teachers")
    footer_run.font.size = Pt(9)
    footer_run.font.italic = True
    footer_run.font.color.rgb = RGBColor(156, 163, 175)

    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer


# ==========================================
# PDF Export Implementation (ReportLab)
# ==========================================

class NumberedCanvas(canvas.Canvas):
    """Two-pass ReportLab canvas to compute total page count for running footers."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[dict] = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count: int):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#6B7280"))
        
        # Subtle horizontal divider line above footer
        self.setStrokeColor(colors.HexColor("#E5E7EB"))
        self.setLineWidth(0.5)
        self.line(54, 42, self._pagesize[0] - 54, 42)

        # Footer Left and Right
        self.drawString(54, 30, "PrepMate — AI-Powered Lesson Planning & Differentiation")
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(self._pagesize[0] - 54, 30, page_str)
        self.restoreState()


def _format_pdf_text(text: str) -> str:
    """Escape HTML entities while converting markdown bold (**text**) to <b>text</b>."""
    parts = text.split("**")
    formatted: List[str] = []
    for idx, part in enumerate(parts):
        escaped = html.escape(part)
        if idx % 2 == 1:
            formatted.append(f"<b>{escaped}</b>")
        else:
            formatted.append(escaped)
    return "".join(formatted)


def generate_pdf(request: ExportPlanRequest) -> io.BytesIO:
    """Compile lesson plan modules into a print-ready PDF byte buffer."""
    buffer = io.BytesIO()
    
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54,
    )

    base_styles = getSampleStyleSheet()

    # Custom styles
    title_style = ParagraphStyle(
        "DocTitle",
        parent=base_styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=24,
        textColor=colors.HexColor("#111827"),
        spaceAfter=4,
    )

    meta_style = ParagraphStyle(
        "DocMeta",
        parent=base_styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#6B7280"),
        spaceAfter=12,
    )

    module_header_style = ParagraphStyle(
        "ModuleHeader",
        parent=base_styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=17,
        textColor=colors.HexColor("#4F46E5"),  # Indigo
        spaceBefore=14,
        spaceAfter=6,
        keepWithNext=True,
    )

    h2_style = ParagraphStyle(
        "SubSectionH2",
        parent=base_styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=15,
        textColor=colors.HexColor("#3730A3"),
        spaceBefore=10,
        spaceAfter=4,
        keepWithNext=True,
    )

    body_style = ParagraphStyle(
        "BodyParagraph",
        parent=base_styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=14,
        textColor=colors.HexColor("#1F2937"),
        spaceAfter=5,
    )

    bullet_style = ParagraphStyle(
        "BulletParagraph",
        parent=body_style,
        leftIndent=15,
        firstLineIndent=-10,
        spaceAfter=3,
    )

    story = []

    # Title & Metadata
    story.append(Paragraph(_format_pdf_text(request.title), title_style))
    grade_name = GRADE_MAP.get(request.grade_level, request.grade_level)
    date_str = datetime.now().strftime("%B %d, %Y")
    meta_text = f"<b>Grade Level:</b> {html.escape(grade_name)} &nbsp;&bull;&nbsp; <b>Date:</b> {date_str} &nbsp;&bull;&nbsp; <b>Platform:</b> PrepMate"
    story.append(Paragraph(meta_text, meta_style))
    
    # Divider
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#E5E7EB"), spaceBefore=2, spaceAfter=10))

    # Modules definition
    modules = [
        ("Module 1: Lesson Note", request.lesson_note),
        ("Module 2: Summary", request.summary),
        ("Module 3: Class Exercise", request.class_exercise),
        ("Module 4: Assignment", request.assignment),
    ]

    for mod_title, mod_content in modules:
        story.append(Paragraph(mod_title, module_header_style))
        for line in _strip_svg_fences(mod_content).splitlines():
            trimmed = line.strip()
            if not trimmed:
                continue
            if trimmed.startswith("### "):
                story.append(Paragraph(_format_pdf_text(trimmed[4:].strip()), h2_style))
            elif trimmed.startswith("## "):
                story.append(Paragraph(_format_pdf_text(trimmed[3:].strip()), h2_style))
            elif trimmed.startswith("# "):
                story.append(Paragraph(_format_pdf_text(trimmed[2:].strip()), h2_style))
            elif trimmed.startswith(("- ", "* ")):
                bullet_content = f"&bull; {_format_pdf_text(trimmed[2:].strip())}"
                story.append(Paragraph(bullet_content, bullet_style))
            elif len(trimmed) > 2 and trimmed[0].isdigit() and trimmed[1] in (".", ")"):
                num_content = f"{trimmed[0]}. {_format_pdf_text(trimmed[2:].strip())}"
                story.append(Paragraph(num_content, bullet_style))
            else:
                story.append(Paragraph(_format_pdf_text(trimmed), body_style))
        story.append(Spacer(1, 8))

    doc.build(story, canvasmaker=NumberedCanvas)
    buffer.seek(0)
    return buffer

