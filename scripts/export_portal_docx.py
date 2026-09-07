"""Export docs/UNIFIED_WEB_PORTAL.md to docs/UNIFIED_WEB_PORTAL.docx."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
MD_PATH = ROOT / "docs" / "UNIFIED_WEB_PORTAL.md"
OUT_PATH = ROOT / "docs" / "UNIFIED_WEB_PORTAL.docx"
DOCS_DIR = ROOT / "docs"


def strip_md_bold(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Return plain text and (start, end) spans that were bold."""
    spans: list[tuple[int, int]] = []
    out: list[str] = []
    i = 0
    plain_pos = 0
    while i < len(text):
        if text.startswith("**", i):
            end = text.find("**", i + 2)
            if end != -1:
                chunk = text[i + 2 : end]
                start = plain_pos
                out.append(chunk)
                plain_pos += len(chunk)
                spans.append((start, plain_pos))
                i = end + 2
                continue
        out.append(text[i])
        plain_pos += 1
        i += 1
    return "".join(out), spans


def add_rich_paragraph(doc: Document, text: str, style: str | None = None) -> None:
    plain, bold_spans = strip_md_bold(text)
    plain = plain.replace("`", "")
    p = doc.add_paragraph(style=style)
    if not bold_spans:
        p.add_run(plain)
        return
    cursor = 0
    for start, end in bold_spans:
        if cursor < start:
            p.add_run(plain[cursor:start])
        run = p.add_run(plain[start:end])
        run.bold = True
        cursor = end
    if cursor < len(plain):
        p.add_run(plain[cursor:])


def parse_table_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [cell.strip() for cell in line.split("|")]


def is_table_sep(line: str) -> bool:
    return bool(re.match(r"^\|?[\s\-:|]+\|?$", line.strip()))


def add_image(doc: Document, alt: str, rel_path: str) -> None:
    image_path = (DOCS_DIR / rel_path).resolve()
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if image_path.is_file():
        run = cap.add_run()
        run.add_picture(str(image_path), width=Inches(6.0))
        label = doc.add_paragraph(alt)
        label.alignment = WD_ALIGN_PARAGRAPH.CENTER
        label.runs[0].italic = True
        label.runs[0].font.size = Pt(9)
        label.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    else:
        box = doc.add_paragraph()
        box.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = box.add_run(f"[Screenshot placeholder: {rel_path}]")
        run.italic = True
        run.font.color.rgb = RGBColor(0x88, 0x44, 0x00)
        label = doc.add_paragraph(alt)
        label.alignment = WD_ALIGN_PARAGRAPH.CENTER
        label.runs[0].italic = True
        label.runs[0].font.size = Pt(9)


def convert(md_text: str) -> Document:
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)

    lines = md_text.splitlines()
    i = 0
    in_code = False
    code_lines: list[str] = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            if in_code:
                p = doc.add_paragraph("\n".join(code_lines))
                p.style = "No Spacing"
                for run in p.runs:
                    run.font.name = "Consolas"
                    run.font.size = Pt(8.5)
                code_lines = []
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_lines.append(line)
            i += 1
            continue

        if not stripped:
            i += 1
            continue

        if stripped == "---":
            i += 1
            continue

        img = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", stripped)
        if img:
            add_image(doc, img.group(1), img.group(2))
            i += 1
            continue

        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            title = stripped[level:].strip()
            style = {1: "Title", 2: "Heading 1", 3: "Heading 2", 4: "Heading 3"}.get(
                level, "Heading 3"
            )
            doc.add_paragraph(title, style=style)
            i += 1
            continue

        if stripped.startswith("|") and i + 1 < len(lines) and is_table_sep(lines[i + 1]):
            headers = parse_table_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(parse_table_row(lines[i]))
                i += 1
            table = doc.add_table(rows=1 + len(rows), cols=len(headers))
            table.style = "Table Grid"
            for col, header in enumerate(headers):
                cell = table.rows[0].cells[col]
                cell.text = strip_md_bold(header.replace("`", ""))[0]
                for run in cell.paragraphs[0].runs:
                    run.bold = True
            for r, row in enumerate(rows):
                for col, value in enumerate(row):
                    if col < len(table.rows[r + 1].cells):
                        table.rows[r + 1].cells[col].text = strip_md_bold(
                            value.replace("`", "")
                        )[0]
            doc.add_paragraph()
            continue

        if re.match(r"^\d+\.\s", stripped):
            text = re.sub(r"^\d+\.\s+", "", stripped)
            add_rich_paragraph(doc, text, style="List Number")
            i += 1
            continue

        if stripped.startswith("- "):
            add_rich_paragraph(doc, stripped[2:], style="List Bullet")
            i += 1
            continue

        if stripped.startswith("*") and stripped.endswith("*") and not stripped.startswith("**"):
            p = doc.add_paragraph(stripped.strip("*"))
            p.runs[0].italic = True
            i += 1
            continue

        add_rich_paragraph(doc, stripped)
        i += 1

    return doc


def main() -> int:
    if not MD_PATH.is_file():
        print(f"Missing markdown: {MD_PATH}", file=sys.stderr)
        return 1
    md_text = MD_PATH.read_text(encoding="utf-8")
    doc = convert(md_text)
    doc.save(OUT_PATH)
    print(f"Wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
