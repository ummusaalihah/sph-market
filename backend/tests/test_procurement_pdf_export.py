from app.modules.reporting.exports import procurement_pdf_bytes


def test_procurement_pdf_is_paginated_and_contains_supplier_rows():
    headers = ["Batch", "Shipping", "Status", "Product", "Variant", "SKU", "Campaign", "Qualification mode", "Ordered units", "Payment-qualified units", "Pending/unqualified units", "Final units", "Received units"]
    rows = [["B-2026-A", "air", "closed", "A product with a long descriptive name " * 2, f"Variant {index}", f"SKU-{index}", "Pooled campaign", "pooled", 4, 3, 1, 3, 2] for index in range(90)]
    data = procurement_pdf_bytes("Procurement summary", "As of 18 Dec 2026 10:00 WAT", headers, rows)
    assert data.startswith(b"%PDF-")
    assert len(data) > 5000
    assert data.count(b"/Type /Page\n") > 1
