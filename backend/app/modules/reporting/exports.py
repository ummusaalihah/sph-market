"""Small, synchronous report export helpers."""

import csv
import io
from decimal import Decimal
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


def safe_csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def csv_bytes(headers: list[str], rows: list[list[object]]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows([[str(value) if isinstance(value, (int, Decimal)) and not isinstance(value, bool) else safe_csv_cell(value) for value in row] for row in rows])
    return ("\ufeff" + output.getvalue()).encode("utf-8")


def _xml_text(value: object) -> str:
    safe = safe_csv_cell(value)
    safe = "".join(char for char in safe if ord(char) >= 32 or char in "\t\n\r")
    return escape(safe, {'"': "&quot;"})


def _sheet(headers: list[str], rows: list[list[object]], context: list[str] | None = None) -> str:
    """Write a filtered, frozen-header XLSX with numeric cells and safe text."""
    def column_name(index: int) -> str:
        result = ""
        while index:
            index, remainder = divmod(index - 1, 26)
            result = chr(65 + remainder) + result
        return result

    context = context or []
    header_row = len(context) + 1
    all_rows: list[list[object]] = [[line] for line in context] + [headers] + rows
    widths = [min(48, max(12, max((len(str(row[index])) for row in [headers, *rows] if index < len(row)), default=0) + 2)) for index in range(len(headers))]
    sheet = ['<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    sheet.append(f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{header_row}" topLeftCell="A{header_row + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>')
    sheet.append("<cols>" + "".join(f'<col min="{index}" max="{index}" width="{width}" customWidth="1"/>' for index, width in enumerate(widths, 1)) + "</cols><sheetData>")
    for position, row in enumerate(all_rows, 1):
        height = ' ht="63" customHeight="1"' if position > header_row and headers[-1:] == ["Explanation"] else ""
        sheet.append(f'<row r="{position}"{height}>')
        for index, value in enumerate(row, 1):
            cell_ref = f"{column_name(index)}{position}"
            if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
                style = ' s="2"' if isinstance(value, Decimal) else ""
                sheet.append(f'<c r="{cell_ref}"{style}><v>{value}</v></c>')
            else:
                style = 1 if position == header_row else 3 if position > header_row and headers[index-1]=="Explanation" else 0
                sheet.append(f'<c r="{cell_ref}" s="{style}" t="inlineStr"><is><t>{_xml_text(value)}</t></is></c>')
        sheet.append("</row>")
    sheet.append(f'</sheetData><autoFilter ref="A{header_row}:{column_name(len(headers))}{len(all_rows)}"/></worksheet>')
    return "".join(sheet)


def xlsx_bytes(headers, rows, context=None, extra_sheets=None, title="Report") -> bytes:
    sheets = [(title,headers,rows,context), *(extra_sheets or [])]
    ns = "http://schemas.openxmlformats.org"
    rel = f"{ns}/officeDocument/2006/relationships"
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    types = [f'<Override PartName="/xl/styles.xml" ContentType="{mime}.styles+xml"/>']
    links = [f'<Relationship Id="styles" Type="{rel}/styles" Target="styles.xml"/>']
    names = []
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("xl/styles.xml", f"""<styleSheet xmlns="{ns}/spreadsheetml/2006/main">
          <fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>
          <fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF155875"/><bgColor indexed="64"/></patternFill></fill></fills>
          <borders count="1"><border/></borders>
          <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
          <cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
          <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
          <xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
          <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf></cellXfs>
          <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>""")
        for i,(name,columns,data,notes) in enumerate(sheets,1):
            path = f"worksheets/sheet{i}.xml"
            types.append(f'<Override PartName="/xl/{path}" ContentType="{mime}.worksheet+xml"/>')
            links.append(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="{path}"/>')
            names.append(f'<sheet name="{_xml_text(name)}" sheetId="{i}" r:id="rId{i}"/>')
            archive.writestr("xl/"+path, _sheet(columns,data,notes))
        archive.writestr("[Content_Types].xml", f'<Types xmlns="{ns}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{mime}.sheet.main+xml"/>{"".join(types)}</Types>')
        archive.writestr("_rels/.rels", f'<Relationships xmlns="{ns}/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}/spreadsheetml/2006/main" xmlns:r="{rel}"><sheets>{"".join(names)}</sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{ns}/package/2006/relationships">{"".join(links)}</Relationships>')
    return buffer.getvalue()


def procurement_pdf_bytes(title: str, context: str, headers: list[str], rows: list[list[object]]) -> bytes:
    """Generate a bounded, paginated landscape supplier report."""
    from xml.sax.saxutils import escape as xml_escape

    buffer = io.BytesIO()
    width, height = landscape(A4)
    doc = BaseDocTemplate(buffer, pagesize=(width, height), leftMargin=32, rightMargin=32, topMargin=42, bottomMargin=42)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    def page(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#CBD5D1"))
        canvas.line(32, 32, width - 32, 32)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#445A54"))
        canvas.drawString(32, 22, "SPH Market  |  Procurement summary")
        canvas.drawRightString(width - 32, 22, f"Page {document.page}")
        canvas.restoreState()

    doc.addPageTemplates(PageTemplate(id="supplier", frames=[frame], onPage=page))
    styles = getSampleStyleSheet()
    heading = ParagraphStyle("Supplier title", parent=styles["Heading1"], textColor=colors.HexColor("#173E38"), fontSize=18, leading=22, spaceAfter=5)
    detail = ParagraphStyle("Supplier context", parent=styles["Normal"], textColor=colors.HexColor("#445A54"), fontSize=8.5, leading=12)
    cell = ParagraphStyle("Supplier cell", parent=styles["Normal"], fontSize=7.2, leading=9.5, wordWrap="CJK")
    right = ParagraphStyle("Supplier number", parent=cell, alignment=TA_RIGHT)
    story = [Paragraph(xml_escape(title), heading), Paragraph(xml_escape(context), detail), Spacer(1, 13)]
    widths = [70, 40, 44, 100, 82, 60, 68, 62, 42, 52, 52, 42, 42]
    table_rows = [[Paragraph(xml_escape(label), cell) for label in headers]]
    for row in rows:
        table_rows.append([Paragraph(xml_escape("" if value is None else str(value)), right if index >= 8 else cell) for index, value in enumerate(row)])
    table = Table(table_rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E7EFEB")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#173E38")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7FAF8")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), .7, colors.HexColor("#A4BDB1")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)
    doc.build(story)
    return buffer.getvalue()
