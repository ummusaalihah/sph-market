from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import pytest

from app.modules.reporting.exports import csv_bytes, safe_csv_cell, xlsx_bytes
from app.modules.reporting.service import lagos_date_bounds


def test_csv_export_escapes_spreadsheet_formulas_and_preserves_unicode():
    assert safe_csv_cell("=SUM(1,1)") == "'=SUM(1,1)"
    assert safe_csv_cell("  +123") == "'  +123"
    assert safe_csv_cell("\t@cmd") == "'\t@cmd"
    assert safe_csv_cell("Ọjà market") == "Ọjà market"


def test_csv_and_xlsx_exports_preserve_money_and_neutralize_formulas():
    rows = [["=HYPERLINK(\"bad\")", Decimal("123.45")]]
    csv_output = csv_bytes(["Name", "Amount"], rows).decode("utf-8-sig")
    assert "'=HYPERLINK" in csv_output
    assert "123.45" in csv_output
    with ZipFile(BytesIO(xlsx_bytes(["Name", "Amount"], rows))) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
        assert "'=HYPERLINK" in sheet
        assert "<v>123.45</v>" in sheet
        assert "<f>" not in sheet


def test_lagos_calendar_filter_is_inclusive_with_utc_half_open_bounds():
    start, end = lagos_date_bounds(date(2026, 12, 14), date(2026, 12, 14))
    assert start == datetime(2026, 12, 13, 23, tzinfo=UTC)
    assert end == datetime(2026, 12, 14, 23, tzinfo=UTC)
    with pytest.raises(ValueError):
        lagos_date_bounds(date(2026, 1, 1), date(2027, 1, 2))
