"""Files the assistant sends to the chat: Excel (.xlsx), Word (.docx), CSV and plain text."""
import csv
import io
import re
from dataclasses import dataclass

FORMATS = ("xlsx", "docx", "csv", "txt")
MAX_ROWS = 2000


@dataclass
class OutFile:
    filename: str
    data: bytes


def safe_name(name: str, ext: str) -> str:
    base = re.sub(r"[^\w\-. ]+", "", (name or "").strip(), flags=re.UNICODE).strip(" .")[:60] or "report"
    base = re.sub(r"\.(xlsx|docx|csv|txt|md)$", "", base, flags=re.I)
    return f"{base}.{ext}"


def _cells(rows, columns):
    out = []
    for r in (rows or [])[:MAX_ROWS]:
        if isinstance(r, dict):
            r = [r.get(c, "") for c in columns]
        out.append(["" if v is None else v for v in (r if isinstance(r, list) else [r])])
    return out


def build(fmt: str, filename: str, title: str = "", columns: list | None = None, rows: list | None = None,
          text: str = "") -> OutFile:
    fmt = fmt.lower().strip(".")
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {FORMATS}")
    columns = [str(c) for c in (columns or [])]
    rows = _cells(rows, columns)
    name = safe_name(filename or title, fmt)
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font
        wb = Workbook()
        ws = wb.active
        ws.title = (title or "Отчёт")[:31].replace("/", "-")
        if columns:
            ws.append(columns)
            for c in ws[1]:
                c.font = Font(bold=True)
        for r in rows:
            ws.append([v if isinstance(v, (int, float)) else str(v) for v in r])
        for i, col in enumerate(ws.columns, 1):
            width = max((len(str(c.value or "")) for c in col), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
            for c in col:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        if columns:
            ws.freeze_panes = "A2"
        buf = io.BytesIO()
        wb.save(buf)
        return OutFile(name, buf.getvalue())
    if fmt == "docx":
        from docx import Document
        doc = Document()
        if title:
            doc.add_heading(title, level=1)
        for block in (text or "").split("\n"):
            line = block.rstrip()
            if line.startswith("## "):
                doc.add_heading(line[3:], level=2)
            elif line.startswith("# "):
                doc.add_heading(line[2:], level=1)
            elif line.lstrip().startswith(("- ", "• ", "* ")):
                doc.add_paragraph(line.lstrip()[2:], style="List Bullet")
            elif line:
                doc.add_paragraph(line)
        if columns and rows:
            t = doc.add_table(rows=1, cols=len(columns))
            t.style = "Table Grid"
            for i, c in enumerate(columns):
                t.rows[0].cells[i].text = c
            for r in rows:
                cells = t.add_row().cells
                for i in range(len(columns)):
                    cells[i].text = str(r[i]) if i < len(r) else ""
        buf = io.BytesIO()
        doc.save(buf)
        return OutFile(name, buf.getvalue())
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        if columns:
            w.writerow(columns)
        w.writerows(rows)
        return OutFile(name, ("\ufeff" + buf.getvalue()).encode("utf-8"))  # BOM: Excel opens Cyrillic correctly
    body = (f"{title}\n\n" if title else "") + (text or "")
    if columns:
        body += "\n\n" + " | ".join(columns) + "\n" + "\n".join(" | ".join(map(str, r)) for r in rows)
    return OutFile(name, body.encode("utf-8"))
